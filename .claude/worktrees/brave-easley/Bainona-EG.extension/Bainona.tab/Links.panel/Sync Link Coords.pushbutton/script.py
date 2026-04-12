# -*- coding: ascii -*-
# Sync Link Coordinates
# Author: Omar Abdelaziz

__title__  = 'Sync Link Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2
Date    = 01.04.2026

_____________________________________________________________________
Description:

Copies all shared-coordinate placements from an Existing link
(Ex: AR) to its counterpart link (Ex: EL).

Example:
  Select  -->  2BT3-EL   (MEP link, placed once)
  Matches -->  2BT3-AR   (AR link, placed 10 times)
  Result  -->  2BT3-EL   placed at all 10 AR positions

_____________________________________________________________________
How-To:

1. Click the button.
2. A dialog asks you to select the FIRST link (MEP/discipline).
3. A dialog asks you to select the SECOND link (AR reference).
4. Review the preview summary and confirm.
5. Done -- check the output panel for the full report.

_____________________________________________________________________
Naming Convention (for auto-matching):

  {FLAT-TYPE}-{DISCIPLINE}
  e.g.  2BT3-EL  /  2BT3-ME  /  2BT3-ST
  AR file must end with  -AR

_____________________________________________________________________
TODO:
[FEATURE] - Batch mode for all disciplines in one run
[FEATURE] - Support mirrored flat types

_____________________________________________________________________
Last Updates:
- [01.04.2026] v1.2 -- Extracted shared helpers to lib/oa_utils.py,
                       dialog logic moved to private helpers
- [01.04.2026] v1.1 -- Added step dialogs, improved error handling
- [01.04.2026] v1.0 -- Initial release

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    FilteredElementCollector,
    RevitLinkInstance,
    Transaction,
    ElementTransformUtils,
    Line,
    XYZ,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from pyrevit import script as pyscript
from oa_utils import (
    get_link_type_name_map,
    get_link_type_name,
    get_link_instances_by_name,
    transforms_are_distinct,
)

output = pyscript.get_output()
logger = pyscript.get_logger()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- SELECTION FILTER
# =============================================================================
# IronPython implements .NET interfaces natively -- no __namespace__ needed.

class LinkInstanceFilter(ISelectionFilter):

    def AllowElement(self, element):
        return isinstance(element, RevitLinkInstance)

    def AllowReference(self, reference, point):
        return True

output.print_md('**[STEP 2] Selection filter ready -- OK**')


# =============================================================================
# STEP 3 -- DISCIPLINE CODES + AR NAME DERIVATION
# =============================================================================

DISCIPLINE_CODES = ['EL', 'ME', 'PL', 'ST', 'FP', 'IT', 'MEC', 'ELEC', 'PLMB', 'HVAC']


def derive_ar_name(link_name):
    """
    Replaces the discipline suffix with -AR.
    e.g.  2BT3-EL  -->  2BT3-AR
    Returns the derived name, or None if no known suffix matched.
    """
    base = link_name.replace('.rvt', '')
    for code in DISCIPLINE_CODES:
        suffix = '-{0}'.format(code)
        if base.upper().endswith(suffix):
            root = base[:len(base) - len(suffix)]
            return root + '-AR'
    return None

output.print_md('**[STEP 3] Discipline codes + AR name deriver ready -- OK**')


# =============================================================================
# STEP 4 -- DIALOG HELPERS
# =============================================================================
# Each helper owns its own try/except and output logging.
# Returns True to continue, False to abort.

def _dlg_step1():
    """Instructs the user to select the MEP link. Returns True if OK."""
    try:
        dlg = TaskDialog('Step 1 of 2 -- Select MEP Link')
        dlg.MainInstruction = 'Step 1 of 2'
        dlg.MainContent = (
            'Select the MEP / discipline link instance in the viewport.\n\n'
            'Example: "xxxxxxxxxx"\n\n'
            'This is the link you want to place at multiple positions.'
        )
        dlg.CommonButtons = TaskDialogCommonButtons.Ok | TaskDialogCommonButtons.Cancel
        if dlg.Show() != TaskDialogResult.Ok:
            output.print_md('**[SKIP] [9-B] User cancelled at Step 1 dialog.**')
            return False
        return True
    except Exception as ex:
        output.print_md('**[ERROR] [9-B] Step 1 dialog failed: {0}**'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return False


def _dlg_step2(ar_hint, mep_name):
    """Instructs the user to select the AR link. Returns True if OK."""
    try:
        dlg = TaskDialog('Step 2 of 2 -- Select AR Link')
        dlg.MainInstruction = 'Step 2 of 2'
        dlg.MainContent = (
            'Select ANY instance of the Architectural (AR) reference link.\n\n'
            'Expected link: "{0}"\n\n'
            'This is the link whose positions will be copied to "{1}".'
        ).format(ar_hint, mep_name)
        dlg.CommonButtons = TaskDialogCommonButtons.Ok | TaskDialogCommonButtons.Cancel
        if dlg.Show() != TaskDialogResult.Ok:
            output.print_md('**[SKIP] [9-D] User cancelled at Step 2 dialog.**')
            return False
        return True
    except Exception as ex:
        output.print_md('**[ERROR] [9-D] Step 2 dialog failed: {0}**'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return False


def _dlg_confirm(mep_name, ar_name, existing_count, ar_count, to_create, to_move, to_delete):
    """Shows the pre-flight summary and asks the user to confirm. Returns True if Yes."""
    try:
        dlg = TaskDialog('Confirm Sync Operation')
        dlg.MainInstruction = 'Review before applying changes'
        dlg.MainContent = (
            'MEP link    :  {0}\n'
            'AR reference:  {1}\n\n'
            'Current MEP instances :  {2}\n'
            'Target AR placements  :  {3}\n\n'
            'Instances to CREATE   :  {4}\n'
            'Instances to MOVE     :  {5}\n'
            'Instances to DELETE   :  {6}\n\n'
            'Save your file before continuing.'
        ).format(mep_name, ar_name, existing_count, ar_count, to_create, to_move, to_delete)
        dlg.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        if dlg.Show() != TaskDialogResult.Yes:
            output.print_md('**[SKIP] [9-I] User chose not to proceed.**')
            return False
        return True
    except Exception as ex:
        output.print_md('**[ERROR] [9-I] Confirmation dialog failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return False

output.print_md('**[STEP 4] Dialog helpers ready -- OK**')


# =============================================================================
# STEP 5 -- APPLY TRANSFORM
# =============================================================================

def apply_transform(link_inst, target_transform, position_index):
    """
    Moves and rotates link_inst to match target_transform.
    link_inst must already be unpinned before calling.
    position_index is used only for logging.
    """
    # [5-A] Read current transform
    try:
        current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[5-A] GetTotalTransform failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [5-B] Translation
    try:
        translation = target_transform.Origin - current.Origin
        if translation.GetLength() > 1e-6:
            ElementTransformUtils.MoveElement(doc, link_inst.Id, translation)
            current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[5-B] MoveElement failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [5-C] Rotation
    try:
        if not current.BasisX.IsAlmostEqualTo(target_transform.BasisX, 1e-6):
            angle = current.BasisX.AngleTo(target_transform.BasisX)
            cross = current.BasisX.CrossProduct(target_transform.BasisX)
            if cross.Z < 0:
                angle = -angle
            if abs(angle) > 1e-6:
                pivot    = link_inst.GetTotalTransform().Origin
                rot_line = Line.CreateBound(pivot, pivot + XYZ.BasisZ)
                ElementTransformUtils.RotateElement(
                    doc, link_inst.Id, rot_line, angle
                )
    except Exception as ex:
        raise Exception('[5-C] RotateElement failed at position {0}: {1}'.format(
            position_index, str(ex)))

output.print_md('**[STEP 5] Transform applicator ready -- OK**')


# =============================================================================
# STEP 6 -- SYNC INSTANCES
# =============================================================================

def sync_instances(mep_type_id, ar_transforms, existing_mep):
    """
    Syncs MEP link instances to match AR transforms.
    - Moves existing instances into position.
    - Creates new instances where AR count exceeds MEP count.
    - Deletes surplus MEP instances.
    Returns (created, moved, deleted) counts.
    """
    used_ids = set()
    created  = 0
    moved    = 0
    deleted  = 0

    for i, target_transform in enumerate(ar_transforms):

        if i < len(existing_mep):
            # [6-A] Move existing instance
            inst = existing_mep[i]
            try:
                was_pinned = inst.Pinned
                if was_pinned:
                    inst.Pinned = False
                apply_transform(inst, target_transform, i + 1)
                inst.Pinned = True
                used_ids.add(inst.Id)
                moved += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [6-A] Moved existing instance to position {0}'.format(i + 1)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [6-A] Move failed at position {0}: {1}'.format(i + 1, str(ex))
                )
                raise

        else:
            # [6-B] Create new instance
            try:
                new_inst = RevitLinkInstance.Create(doc, mep_type_id)
                apply_transform(new_inst, target_transform, i + 1)
                new_inst.Pinned = True
                created += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [6-B] Created new instance at position {0}'.format(i + 1)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [6-B] Create failed at position {0}: {1}'.format(i + 1, str(ex))
                )
                raise

    # [6-C] Delete surplus MEP instances
    for inst in existing_mep:
        if inst.Id not in used_ids:
            try:
                if inst.Pinned:
                    inst.Pinned = False
                doc.Delete(inst.Id)
                deleted += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [6-C] Deleted surplus instance {0}'.format(str(inst.Id))
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [6-C] Delete failed for {0}: {1}'.format(str(inst.Id), str(ex))
                )
                raise

    return created, moved, deleted

output.print_md('**[STEP 6] Instance syncer ready -- OK**')


# =============================================================================
# STEP 7 -- MAIN
# =============================================================================

def main():

    output.print_md('## Sync Link Coordinates')

    # [9-A] Build type-name map
    output.print_md('**[9-A] Building type name map...**')
    try:
        name_map = get_link_type_name_map(doc, output)
    except Exception as ex:
        output.print_md('**[ERROR] [9-A] Failed to build type name map:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-A]', 'Failed to read link types.\n\n{0}'.format(str(ex)))
        return
    output.print_md(
        '**[9-A] Type name map built -- {0} link type(s) found -- OK**'.format(len(name_map))
    )

    # [9-B] Step 1 dialog -- instruct user to select MEP link
    output.print_md('**[9-B] Showing Step 1 dialog...**')
    if not _dlg_step1():
        return

    # [9-C] Pick first link (MEP)
    output.print_md('**[9-C] Waiting for MEP link selection in viewport...**')
    try:
        mep_ref = uidoc.Selection.PickObject(
            ObjectType.Element,
            LinkInstanceFilter(),
            'Step 1 of 2 -- Select the MEP / discipline link instance'
        )
    except Exception:
        output.print_md('**[SKIP] [9-C] User cancelled MEP selection.**')
        return

    try:
        mep_inst      = doc.GetElement(mep_ref.ElementId)
        mep_type_name = get_link_type_name(name_map, mep_inst, output)
        mep_type_id   = mep_inst.GetTypeId()
        if mep_type_name is None:
            output.print_md('**[ERROR] [9-C] Could not resolve name for selected MEP link.**')
            TaskDialog.Show('Error [9-C]', 'Could not read the name of the selected link.\nCheck the output panel for details.')
            return
        output.print_md('**[9-C] MEP link selected:** {0}'.format(mep_type_name))
    except Exception as ex:
        output.print_md('**[ERROR] [9-C] Failed to read MEP link data:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-C]', str(ex))
        return

    # [9-D] Step 2 dialog -- instruct user to select AR link
    output.print_md('**[9-D] Showing Step 2 dialog...**')
    ar_hint = derive_ar_name(mep_type_name) or 'xxxxxxxxxx'
    if not _dlg_step2(ar_hint, mep_type_name):
        return

    # [9-E] Pick second link (AR)
    output.print_md('**[9-E] Waiting for AR link selection in viewport...**')
    try:
        ar_ref = uidoc.Selection.PickObject(
            ObjectType.Element,
            LinkInstanceFilter(),
            'Step 2 of 2 -- Select ANY instance of the AR reference link'
        )
    except Exception:
        output.print_md('**[SKIP] [9-E] User cancelled AR selection.**')
        return

    try:
        ar_sample_inst = doc.GetElement(ar_ref.ElementId)
        ar_type_name   = get_link_type_name(name_map, ar_sample_inst, output)
        if ar_type_name is None:
            output.print_md('**[ERROR] [9-E] Could not resolve name for selected AR link.**')
            TaskDialog.Show('Error [9-E]', 'Could not read the name of the selected AR link.\nCheck the output panel for details.')
            return
        output.print_md('**[9-E] AR link selected:** {0}'.format(ar_type_name))
    except Exception as ex:
        output.print_md('**[ERROR] [9-E] Failed to read AR link data:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-E]', str(ex))
        return

    # [9-F] Collect all AR instances of that type
    output.print_md('**[9-F] Collecting all AR instances...**')
    try:
        ar_instances = get_link_instances_by_name(doc, name_map, ar_type_name, output)
        output.print_md(
            '**[9-F]** {0} AR instance(s) found for type: {1}'.format(len(ar_instances), ar_type_name)
        )
        if not ar_instances:
            TaskDialog.Show('Error [9-F]', 'No instances of "{0}" found.\nCannot proceed.'.format(ar_type_name))
            return
    except Exception as ex:
        output.print_md('**[ERROR] [9-F] Failed to collect AR instances:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-F]', str(ex))
        return

    # [9-G] Extract transforms + run diagnostic
    output.print_md('**[9-G] Extracting transforms from AR instances...**')
    try:
        ar_transforms = []
        for i, inst in enumerate(ar_instances):
            t = inst.GetTotalTransform()
            ar_transforms.append(t)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;AR [{0}] X={1:.3f}  Y={2:.3f}  Z={3:.3f}'.format(
                    i + 1, t.Origin.X, t.Origin.Y, t.Origin.Z)
            )
    except Exception as ex:
        output.print_md('**[ERROR] [9-G] Failed to extract transforms:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-G]', str(ex))
        return

    if not transforms_are_distinct(ar_transforms):
        output.print_md('**[ERROR] [9-G] Diagnostic failed -- all AR origins are identical.**')
        TaskDialog.Show(
            'Transform Warning [9-G]',
            'All AR instances share the same origin.\n\n'
            'This happens when links use TRUE Shared Coordinates (identity transform).\n'
            'The API cannot distinguish their positions.\n\n'
            'Verify AR links have real XY offsets, then try again.'
        )
        return
    output.print_md(
        '**[9-G] {0} distinct transforms extracted -- OK**'.format(len(ar_transforms))
    )

    # [9-H] Collect existing MEP instances
    output.print_md('**[9-H] Collecting existing MEP instances...**')
    try:
        existing_mep = get_link_instances_by_name(doc, name_map, mep_type_name, output)
        output.print_md(
            '**[9-H]** {0} existing MEP instance(s) found'.format(len(existing_mep))
        )
    except Exception as ex:
        output.print_md('**[ERROR] [9-H] Failed to collect MEP instances:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-H]', str(ex))
        return

    # [9-I] Confirmation dialog
    to_create = max(0, len(ar_transforms) - len(existing_mep))
    to_move   = min(len(existing_mep), len(ar_transforms))
    to_delete = max(0, len(existing_mep) - len(ar_transforms))

    output.print_md('**[9-I] Showing confirmation dialog...**')
    if not _dlg_confirm(
        mep_type_name, ar_type_name,
        len(existing_mep), len(ar_transforms),
        to_create, to_move, to_delete
    ):
        return

    # [9-J] Transaction
    output.print_md('**[9-J] Starting transaction...**')
    t = Transaction(doc, 'Sync Link Coordinates: {0}'.format(mep_type_name))
    try:
        t.Start()
        output.print_md('**[9-J] Transaction started -- OK**')
    except Exception as ex:
        output.print_md('**[ERROR] [9-J] Transaction.Start() failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [9-J]', 'Could not start transaction.\n\n{0}'.format(str(ex)))
        return

    try:
        created, moved, deleted = sync_instances(mep_type_id, ar_transforms, existing_mep)
        t.Commit()
        output.print_md('**[9-J] Transaction committed -- OK**')
    except Exception as ex:
        try:
            t.RollBack()
            output.print_md('**[9-J] Transaction rolled back.**')
        except Exception as rb_ex:
            output.print_md('**[WARN] [9-J] RollBack also failed: {0}**'.format(str(rb_ex)))
        output.print_md('**[ERROR] [9-J] Transaction failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(
            'Sync Failed [9-J]',
            'Transaction failed and was rolled back.\n\n'
            'Last known error:\n{0}\n\n'
            'Check the pyRevit output panel for the full trace.'.format(str(ex))
        )
        return

    # [9-K] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| | |\n'
        '|---|---|\n'
        '| MEP link       | {0} |\n'
        '| AR reference   | {1} |\n'
        '| [OK] Created   | {2} |\n'
        '| [OK] Moved     | {3} |\n'
        '| [OK] Deleted   | {4} |'.format(
            mep_type_name, ar_type_name,
            created, moved, deleted,
        )
    )
    TaskDialog.Show(
        'Sync Link Coordinates -- Done',
        'MEP link    : {0}\n'
        'AR reference: {1}\n\n'
        '[OK] Created  : {2}\n'
        '[OK] Moved    : {3}\n'
        '[OK] Deleted  : {4}\n\n'
        'Check the pyRevit output panel for details.'.format(
            mep_type_name, ar_type_name,
            created, moved, deleted,
        )
    )


if __name__ == '__main__':
    main()
