# -*- coding: utf-8 -*-
# Sync Link Coordinates
# Author: Omar Abdelaziz

__title__  = 'Sync Link Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.3
Date    = 01.07.2026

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

1. Save the federated model first.
2. Click the button to open the Sync Link Coords window.
3. Pick the MEP Link (to be copied) in the left combo box.
4. Pick the Arch Link (coordinate source) in the right combo box.
5. Tick the shared-coordinate instances to acquire in the grid.
6. Click "Sync Coordinates".
7. Done -- check the output panel for the full report.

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
- [01.07.2026] v1.3 -- Cancelling the progress bar now rolls back cleanly
                       (no surplus deletion); progress shown for publish step;
                       removed unused imports and load-time log noise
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
    ElementId,
    LinkElementId,
    IFailuresPreprocessor,
    FailureProcessingResult,
    FailureSeverity,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct, iter_with_progress

from slc_window import OA_SyncLinkCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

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


# =============================================================================
# STEP 2-B -- FAILURE PREPROCESSOR
# =============================================================================

class _SyncFailuresPreprocessor(IFailuresPreprocessor):
    """Silently dismisses warnings from workshared link coordinate operations."""
    def PreprocessFailures(self, fa):
        for msg in list(fa.GetFailureMessages()):
            try:
                if msg.GetSeverity() == FailureSeverity.Warning:
                    fa.DeleteWarning(msg)
                else:
                    res_types = list(msg.GetApplicableResolutionTypes())
                    if res_types:
                        fa.ResolveFailure(msg)
            except Exception:
                pass
        return FailureProcessingResult.Continue


# =============================================================================
# STEP 2-C -- SHARED SITE HELPERS
# =============================================================================

def _get_linked_doc(link_type):
    """Returns the in-memory Document for a RevitLinkType, or None."""
    link_name  = Element.Name.GetValue(link_type) or ''
    clean_name = link_name.replace('.rvt', '').lower()
    for d in app.Documents:
        if not d.IsLinked:
            continue
        doc_title = (d.Title or '').lower()
        if clean_name in doc_title or doc_title in clean_name:
            return d
    return None


def _find_project_location_by_name(linked_doc, site_name):
    """Finds a ProjectLocation in the linked document by name, or None."""
    try:
        for proj_loc in linked_doc.ProjectLocations:
            if proj_loc.Name == site_name:
                return proj_loc
    except Exception:
        pass
    return None


def _extract_site_name(full_instance_name):
    """
    Extracts the bare site name from a Revit link instance display name.

    Revit formats link instance names as:
        '<file.rvt> : <ElementId> : location <SiteName>'

    Example:
        Input : '2109-BEC.rvt : 2BT7-7th-292 : location Podium - 1st Floor - a'
        Output: 'Podium - 1st Floor - a'

    If the marker ' : location ' is not present (e.g. the link is not shared),
    the original string is returned unchanged as a fallback.
    """
    marker = ' : location '
    if marker in full_instance_name:
        return full_instance_name.split(marker)[-1].strip()
    return full_instance_name


def publish_shared_sites(synced_pairs, mep_type):
    """
    Calls PublishCoordinates for each synced instance, binding it to its
    named shared coordinate site in the linked file.

    Must be called inside an open host transaction.
    Uses LinkElementId(instId, projLocId) — the only valid API signature.
    """
    linked_doc = _get_linked_doc(mep_type)
    ok_count   = 0
    fail_count = 0

    for inst_id, site_name in iter_with_progress(
            synced_pairs, 'Publishing shared sites', cancellable=False):
        inst = doc.GetElement(inst_id)
        if inst is None:
            fail_count += 1
            continue

        if linked_doc is None:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC] Linked doc not found for site "{0}".'.format(site_name)
            )
            fail_count += 1
            continue

        proj_loc = _find_project_location_by_name(linked_doc, site_name)
        if proj_loc is None:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC] ProjectLocation "{0}" not found '
                'in linked file.'.format(site_name)
            )
            fail_count += 1
            continue

        try:
            doc.PublishCoordinates(LinkElementId(inst_id, proj_loc.Id))
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [SC] Published "{0}"'.format(site_name)
            )
            ok_count += 1
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC] PublishCoordinates failed '
                'for "{0}": {1}'.format(site_name, str(ex))
            )
            fail_count += 1

    output.print_md(
        '**[SC] Shared site assignment: {0} OK, {1} failed.**'.format(ok_count, fail_count)
    )


# =============================================================================
# STEP 3 -- SYNC INSTANCES
# =============================================================================

def sync_instances(mep_type_id, ar_transforms, ar_site_names, existing_mep):
    """
    Syncs MEP link instances to match AR transforms.
    - Moves existing instances into position.
    - Creates new instances where AR count exceeds MEP count.
    - Deletes surplus MEP instances (only if the full run completed).
    Returns (created, moved, deleted, synced_pairs, completed).
    synced_pairs is a list of (ElementId, site_name) for all moved/created instances.
    completed is False if the user cancelled the progress bar mid-run; in that
    case surplus instances are NOT deleted so the caller can roll everything back.
    """
    used_ids    = set()
    created     = 0
    moved       = 0
    deleted     = 0
    synced_pairs = []  # (ElementId, site_name) for PublishCoordinates
    targets      = list(enumerate(ar_transforms))
    processed    = 0

    for i, target_transform in iter_with_progress(
            targets, 'Syncing link coordinates'):
        processed += 1
        site_name = ar_site_names[i] if i < len(ar_site_names) else '(site {0})'.format(i + 1)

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
                synced_pairs.append((inst.Id, site_name))
                moved += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-A] Moved existing instance to position {0} ({1})'.format(i + 1, site_name)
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
                synced_pairs.append((new_inst.Id, site_name))
                created += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-B] Created new instance at position {0} ({1})'.format(i + 1, site_name)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-B] Create failed at position {0}: {1}'.format(i + 1, str(ex))
                )
                raise

    # If the user cancelled the progress bar, bail out BEFORE deleting anything.
    # The caller rolls back the transaction, so no partial state is committed.
    completed = (processed == len(targets))
    if not completed:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] Cancelled after {0}/{1} positions -- '
            'surplus deletion skipped.'.format(processed, len(targets))
        )
        return created, moved, deleted, synced_pairs, completed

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

    return created, moved, deleted, synced_pairs, completed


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
    except Exception:
        output.print_md('**[ERROR] UI Failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    # [2] Check if user cancelled
    if not ui_window.result_params:
        output.print_md('**[SKIP] User cancelled the operation.**')
        return

    # [3] Extract data from the UI
    mep_type_id       = ui_window.result_params['mep_type_id']
    arch_instance_ids = ui_window.result_params['arch_instance_ids']

    mep_type = doc.GetElement(mep_type_id)
    if mep_type is None:
        output.print_md('**[ERROR] [3] MEP link type not found (id={0}).**'.format(mep_type_id))
        TaskDialog.Show('Sync Link Coords', 'MEP link type not found.\nReload the link via Manage → Manage Links.')
        return
    mep_type_name = Element.Name.GetValue(mep_type)
    output.print_md('**[3] Target MEP Link:** {0}'.format(mep_type_name))

    # [4] Extract transforms AND site names from selected Arch instances
    output.print_md('**[4] Extracting target coordinates from selected Arch links...**')
    ar_transforms  = []
    ar_site_names  = []
    try:
        for val in arch_instance_ids:
            inst_id = ElementId(val)
            inst    = doc.GetElement(inst_id)
            if inst:
                ar_transforms.append(inst.GetTotalTransform())
                # Element.Name on a link instance returns the full display name:
                # '<file.rvt> : <ElementId> : location <SiteName>'
                # We extract just the bare site name for ProjectLocation matching.
                full_name = Element.Name.GetValue(inst) or '(unnamed)'
                site_name = _extract_site_name(full_name)
                ar_site_names.append(site_name)
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[+] "{0}" → site: "{1}"  X={2:.3f}  Y={3:.3f}  Z={4:.3f}'.format(
                        full_name,
                        site_name,
                        ar_transforms[-1].Origin.X,
                        ar_transforms[-1].Origin.Y,
                        ar_transforms[-1].Origin.Z)
                )
    except Exception:
        output.print_md('**[ERROR] Failed to extract transforms:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    if not transforms_are_distinct(ar_transforms) and len(ar_transforms) > 1:
        TaskDialog.Show(
            'Transform Warning',
            'Multiple Arch instances share the exact same origin.\n\n'
            'The API cannot distinguish their positions. Verify the Arch links have real XY offsets.'
        )
        return

    # [5] Collect existing MEP instances
    output.print_md('**[5] Collecting existing MEP instances...**')
    all_instances = FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
    existing_mep  = [inst for inst in all_instances if inst.GetTypeId() == mep_type_id]
    output.print_md('**[5]** {0} existing MEP instance(s) found'.format(len(existing_mep)))

    # -------------------------------------------------------------------------
    # [6] TRANSACTION 1 -- Move / create / delete instances
    # -------------------------------------------------------------------------
    output.print_md('**[6] Starting placement transaction...**')
    t = Transaction(doc, 'Sync Link Coordinates: {0}'.format(mep_type_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(_SyncFailuresPreprocessor())
    t.SetFailureHandlingOptions(fho)
    synced_pairs = []
    completed    = False
    try:
        t.Start()
        created, moved, deleted, synced_pairs, completed = sync_instances(
            mep_type_id, ar_transforms, ar_site_names, existing_mep
        )
        if not completed:
            # User cancelled mid-run: discard everything, commit nothing.
            t.RollBack()
            output.print_md('**[SKIP] Cancelled by user -- no changes were made.**')
            TaskDialog.Show('Sync Link Coords', 'Cancelled. No changes were made.')
            return
        t.Commit()
        output.print_md('**[6] Placement transaction committed -- OK**')
    except Exception:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[ERROR] Transaction failed and rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sync Failed', 'Transaction failed. Check output panel.')
        return

    # -------------------------------------------------------------------------
    # [7] TRANSACTION 2 -- Publish shared coordinate sites
    # PublishCoordinates modifies the host doc and must run in its own transaction.
    # -------------------------------------------------------------------------
    output.print_md('**[7] Assigning shared coordinate sites...**')
    t2 = Transaction(doc, 'Publish Shared Sites: {0}'.format(mep_type_name))
    fho2 = t2.GetFailureHandlingOptions()
    fho2.SetFailuresPreprocessor(_SyncFailuresPreprocessor())
    t2.SetFailureHandlingOptions(fho2)
    try:
        t2.Start()
        publish_shared_sites(synced_pairs, mep_type)
        t2.Commit()
        output.print_md('**[7] Shared site transaction committed -- OK**')
    except Exception:
        if t2.HasStarted():
            t2.RollBack()
        output.print_md('**[WARN] Shared site transaction failed (links are still synced correctly):**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    # [8] Summary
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
        '[OK] Deleted  : {3}\n\n'
        'Check the output panel for shared site assignment results.'.format(
            mep_type_name, created, moved, deleted)
    )

if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
