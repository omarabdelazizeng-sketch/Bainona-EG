# -*- coding: utf-8 -*-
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
    Element,
    FilteredElementCollector,
    RevitLinkInstance,
    Transaction,
    ElementTransformUtils,
    Line,
    XYZ,
    ElementId
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct

from slc_window import OA_SyncLinkCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')



# =============================================================================
# STEP 2 -- APPLY TRANSFORM
# =============================================================================

def apply_transform(link_inst, target_transform, position_index):
    """
    Moves and rotates link_inst to match target_transform.
    link_inst must already be unpinned before calling.
    position_index is used only for logging.
    """
    # [2-A] Read current transform
    try:
        current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[2-A] GetTotalTransform failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [2-B] Translation
    try:
        translation = target_transform.Origin - current.Origin
        if translation.GetLength() > 1e-6:
            ElementTransformUtils.MoveElement(doc, link_inst.Id, translation)
            current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[2-B] MoveElement failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [2-C] Rotation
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
        raise Exception('[2-C] RotateElement failed at position {0}: {1}'.format(
            position_index, str(ex)))

output.print_md('**[STEP 2] Transform applicator ready -- OK**')


# =============================================================================
# STEP 3 -- SYNC INSTANCES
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
            # [3-A] Move existing instance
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
                    '&nbsp;&nbsp;&nbsp;[OK] [3-A] Moved existing instance to position {0}'.format(i + 1)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-A] Move failed at position {0}: {1}'.format(i + 1, str(ex))
                )
                raise

        else:
            # [3-B] Create new instance
            try:
                new_inst = RevitLinkInstance.Create(doc, mep_type_id)
                apply_transform(new_inst, target_transform, i + 1)
                new_inst.Pinned = True
                created += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-B] Created new instance at position {0}'.format(i + 1)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-B] Create failed at position {0}: {1}'.format(i + 1, str(ex))
                )
                raise

    # [3-C] Delete surplus MEP instances
    for inst in existing_mep:
        if inst.Id not in used_ids:
            try:
                if inst.Pinned:
                    inst.Pinned = False
                doc.Delete(inst.Id)
                deleted += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-C] Deleted surplus instance {0}'.format(str(inst.Id))
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-C] Delete failed for {0}: {1}'.format(str(inst.Id), str(ex))
                )
                raise

    return created, moved, deleted

output.print_md('**[STEP 3] Instance syncer ready -- OK**')


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Sync Link Coordinates')

    # [1] Launch the UI Dashboard
    output.print_md('**[1] Launching UI Dashboard...**')
    try:
        ui_window = OA_SyncLinkCoordsWindow(doc)
        ui_window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] UI Failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    # [2] Check if user cancelled
    if not ui_window.result_params:
        output.print_md('**[SKIP] User cancelled the operation.**')
        return

    # [3] Extract data from the UI
    mep_type_id = ui_window.result_params['mep_type_id']
    arch_instance_ids = ui_window.result_params['arch_instance_ids']

    mep_type = doc.GetElement(mep_type_id)
    if mep_type is None:
        output.print_md('**[ERROR] [3] MEP link type not found in this document (id={0}).**'.format(mep_type_id))
        output.print_md('&nbsp;&nbsp;&nbsp;The link may be unloaded. Go to Manage \u2192 Manage Links and reload it, then try again.')
        TaskDialog.Show('Sync Link Coords', 'MEP link type not found.\nGo to Manage \u2192 Manage Links and reload the link, then try again.')
        return
    mep_type_name = Element.Name.GetValue(mep_type)
    output.print_md('**[3] Target MEP Link:** {0}'.format(mep_type_name))

    # [4] Extract Transforms from selected Arch Instances
    output.print_md('**[4] Extracting target coordinates from selected Arch links...**')
    ar_transforms = []
    try:
        for val in arch_instance_ids:
            inst_id = ElementId(val)
            inst = doc.GetElement(inst_id)
            if inst:
                t = inst.GetTotalTransform()
                ar_transforms.append(t)
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[+] X={0:.3f}  Y={1:.3f}  Z={2:.3f}'.format(
                        t.Origin.X, t.Origin.Y, t.Origin.Z)
                )
    except Exception as ex:
        output.print_md('**[ERROR] Failed to extract transforms:** {0}'.format(str(ex)))
        return

    # Diagnostic Check (from your original logic)
    if not transforms_are_distinct(ar_transforms) and len(ar_transforms) > 1:
        TaskDialog.Show(
            'Transform Warning',
            'Multiple Arch instances share the exact same origin.\n\n'
            'The API cannot distinguish their positions. Verify the Arch links have real XY offsets.'
        )
        return

    # [5] Collect existing MEP instances to move/delete
    output.print_md('**[5] Collecting existing MEP instances...**')
    all_instances = FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
    existing_mep = [inst for inst in all_instances if inst.GetTypeId() == mep_type_id]
    output.print_md('**[5]** {0} existing MEP instance(s) found'.format(len(existing_mep)))

    # [6] Transaction
    output.print_md('**[6] Starting transaction...**')
    t = Transaction(doc, 'Sync Link Coordinates: {0}'.format(mep_type_name))
    try:
        t.Start()
        created, moved, deleted = sync_instances(mep_type_id, ar_transforms, existing_mep)
        t.Commit()
        output.print_md('**[6] Transaction committed -- OK**')
    except Exception as ex:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[ERROR] Transaction failed and rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sync Failed', 'Transaction failed. Check output panel.')
        return

    # [7] Summary Output
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Created   | {0} |\n'
        '| [OK] Moved     | {1} |\n'
        '| [OK] Deleted   | {2} |'.format(created, moved, deleted)
    )
    TaskDialog.Show(
        'Sync Link Coordinates -- Done',
        'MEP link: {0}\n\n'
        '[OK] Created  : {1}\n'
        '[OK] Moved    : {2}\n'
        '[OK] Deleted  : {3}'.format(mep_type_name, created, moved, deleted)
    )

if __name__ == '__main__':
    main()
