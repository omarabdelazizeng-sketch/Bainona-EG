# -*- coding: utf-8 -*-
# Sync Link Coordinates
# Author: Omar Abdelaziz

__title__  = 'Sync Link Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.0
Date    = 11.09.2026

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
Notes:

- Synced instances show "<Not Shared>" in the Shared Site property. That
  is expected. Revit has no API to bind an instance to a named site
  without writing to the linked file, and the geometry is positioned
  correctly either way.
- Mirrored AR placements are detected and SKIPPED, not copied. A move
  plus a rotation about Z cannot reproduce a mirror, and placing an
  unmirrored copy of a handed flat type would be silently wrong.

_____________________________________________________________________
TODO:
[FEATURE] - Batch mode for all disciplines in one run
[FEATURE] - Support mirrored flat types (ElementTransformUtils.MirrorElements)

_____________________________________________________________________
Last Updates:
- [11.09.2026] v2.0 -- Removed PublishCoordinates. It is the API form of the
                       Publish Coordinates command: it OVERWRITES the named
                       ProjectLocation inside the linked file with wherever the
                       instance currently sits. Used here in the belief that it
                       "bound" an instance to a site, it rewrote the shared
                       sites of the MEP files it touched -- damage the host's
                       undo stack does not cover and that propagates to every
                       other project linking those files.
                       Mirrored AR placements are now skipped and reported
                       instead of silently copied unmirrored. Every placement
                       is verified against its target, and warnings are logged
                       rather than deleted.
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
    ElementId,
    FilteredElementCollector,
    RevitLinkInstance,
    Transaction,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct, iter_with_progress
from bainona.links import (
    LoggingFailuresPreprocessor,
    apply_transform,
    verify_placement,
)

from slc_window import OA_SyncLinkCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

# =============================================================================
# STEP 2 -- SITE NAME HELPER
# =============================================================================
#
# apply_transform, verify_placement and the failure preprocessor now live in
# lib/bainona/links.py, shared with Link to All Sites.
#
# There is deliberately no PublishCoordinates call here any more. It is the
# API form of the Publish Coordinates command: it OVERWRITES the named
# ProjectLocation inside the linked file with wherever the instance sits. No
# host-side rollback undoes that, and the change reaches every other project
# that links the file. This tool positions instances and nothing else.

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


# =============================================================================
# STEP 3 -- SYNC INSTANCES
# =============================================================================

def _place(inst, target_transform, site_name):
    """Position one instance and prove it landed where it was asked to."""
    apply_transform(doc, inst, target_transform, site_name)
    ok, d_origin, d_angle = verify_placement(inst, target_transform)
    if not ok:
        raise Exception(
            'Placement check failed for site "{0}": off by {1:.6f} ft and '
            '{2:.6f} deg.'.format(site_name, d_origin, d_angle)
        )


def sync_instances(mep_type_id, ar_transforms, ar_site_names, existing_mep,
                   allow_delete=True):
    """
    Syncs MEP link instances to match AR transforms.
    - Moves existing instances into position.
    - Creates new instances where AR count exceeds MEP count.
    - Deletes surplus MEP instances (only if the full run completed AND
      allow_delete is True).

    Every placement is read back and checked against its target; a mismatch
    aborts the run so a bad transform is never committed.

    allow_delete is False when some AR placements were skipped (mirrored ones).
    Surplus deletion assumes the target list is the complete intended set, so
    deleting against a short list would destroy MEP placements that are still
    wanted.

    Returns (created, moved, deleted, completed). completed is False if the user
    cancelled the progress bar mid-run; in that case surplus instances are NOT
    deleted so the caller can roll everything back.
    """
    used_ids = set()
    created  = 0
    moved    = 0
    deleted  = 0
    targets   = list(enumerate(ar_transforms))
    processed = 0

    for i, target_transform in iter_with_progress(
            targets, 'Syncing link coordinates'):
        processed += 1
        site_name = ar_site_names[i] if i < len(ar_site_names) else '(site {0})'.format(i + 1)

        if i < len(existing_mep):
            # [3-A] Move existing instance
            inst = existing_mep[i]
            try:
                if inst.Pinned:
                    inst.Pinned = False
                _place(inst, target_transform, site_name)
                inst.Pinned = True
                used_ids.add(inst.Id)
                moved += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-A] Moved existing instance to position {0} ({1}) -- verified'.format(i + 1, site_name)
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
                _place(new_inst, target_transform, site_name)
                new_inst.Pinned = True
                created += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-B] Created new instance at position {0} ({1}) -- verified'.format(i + 1, site_name)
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
        return created, moved, deleted, completed

    if not allow_delete:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] Surplus deletion skipped: some AR placements '
            'were not synced, so the target list is incomplete and deleting against '
            'it could remove MEP placements that are still wanted.'
        )
        return created, moved, deleted, completed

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

    return created, moved, deleted, completed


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
    mirrored_names = []
    try:
        for val in arch_instance_ids:
            inst_id = ElementId(val)
            inst    = doc.GetElement(inst_id)
            if not inst:
                continue
            transform = inst.GetTotalTransform()
            # Element.Name on a link instance returns the full display name:
            # '<file.rvt> : <ElementId> : location <SiteName>'
            # We extract just the bare site name for reporting.
            full_name = Element.Name.GetValue(inst) or '(unnamed)'
            site_name = _extract_site_name(full_name)

            # A mirrored AR placement cannot be reproduced by a move plus a
            # rotation about Z, and an unmirrored copy of a handed flat type
            # would be silently wrong. Skip it and say so.
            try:
                reflected = transform.HasReflection
            except Exception:
                reflected = transform.Determinant < 0
            if reflected:
                mirrored_names.append(site_name)
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[SKIP] "{0}" is MIRRORED — not synced.'.format(full_name)
                )
                continue

            ar_transforms.append(transform)
            ar_site_names.append(site_name)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[+] "{0}" → site: "{1}"  X={2:.3f}  Y={3:.3f}  Z={4:.3f}'.format(
                    full_name,
                    site_name,
                    transform.Origin.X,
                    transform.Origin.Y,
                    transform.Origin.Z)
            )
    except Exception:
        output.print_md('**[ERROR] Failed to extract transforms:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    if mirrored_names:
        output.print_md(
            '**[4] {0} mirrored AR placement(s) skipped:** {1}'.format(
                len(mirrored_names), ', '.join(mirrored_names))
        )

    if not ar_transforms:
        msg = ('No usable AR placements were selected.'
               if not mirrored_names else
               'Every selected AR placement is mirrored, and mirrored placements '
               'are not supported yet. Nothing was changed.')
        output.print_md('**[SKIP] [4]** ' + msg)
        TaskDialog.Show('Sync Link Coords', msg)
        return

    if not transforms_are_distinct(ar_transforms) and len(ar_transforms) > 1:
        TaskDialog.Show(
            'Transform Warning',
            'Multiple Arch instances resolve to the exact same position and angle.\n\n'
            'Their placements cannot be told apart. Verify the Arch links have real offsets.'
        )
        return

    # [5] Collect existing MEP instances
    output.print_md('**[5] Collecting existing MEP instances...**')
    all_instances = FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
    existing_mep  = [inst for inst in all_instances if inst.GetTypeId() == mep_type_id]
    output.print_md('**[5]** {0} existing MEP instance(s) found'.format(len(existing_mep)))

    # -------------------------------------------------------------------------
    # [6] TRANSACTION -- Move / create / delete instances
    #
    # One transaction, host document only. There is no PublishCoordinates step
    # any more: it overwrote the named ProjectLocation inside the MEP file with
    # wherever the instance sat, which no host-side rollback can undo and which
    # reaches every other project linking that file.
    # -------------------------------------------------------------------------
    output.print_md('**[6] Starting placement transaction...**')
    t = Transaction(doc, 'Sync Link Coordinates: {0}'.format(mep_type_name))
    preprocessor = LoggingFailuresPreprocessor(output)
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(preprocessor)
    t.SetFailureHandlingOptions(fho)
    completed = False
    try:
        t.Start()
        created, moved, deleted, completed = sync_instances(
            mep_type_id, ar_transforms, ar_site_names, existing_mep,
            allow_delete=(not mirrored_names)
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
        output.print_md('**[ERROR] Sync failed and was rolled back. No changes were made:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(
            'Sync Failed',
            'Sync failed and was rolled back.\n\n'
            'No changes were made and no linked file was modified.\n\n'
            'Check the output panel for details.'
        )
        return

    # [7] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Created and verified | {0} |\n'
        '| [OK] Moved and verified   | {1} |\n'
        '| [OK] Deleted              | {2} |\n'
        '| [SKIP] Mirrored, skipped  | {3} |'.format(
            created, moved, deleted, len(mirrored_names))
    )

    extra = ''
    if mirrored_names:
        extra = (
            '\n\n[SKIP] {0} mirrored AR placement(s) were not synced:\n{1}\n\n'
            'Surplus deletion was also skipped this run, so no MEP placement was '
            'removed on the strength of an incomplete target list.'.format(
                len(mirrored_names), ', '.join(mirrored_names))
        )

    TaskDialog.Show(
        'Sync Link Coordinates -- Done',
        'MEP link: {0}\n\n'
        '[OK] Created  : {1}\n'
        '[OK] Moved    : {2}\n'
        '[OK] Deleted  : {3}{4}\n\n'
        'No linked file was modified. Shared Site will read "<Not Shared>" on '
        'these instances -- that is expected; the geometry is correct.'.format(
            mep_type_name, created, moved, deleted, extra)
    )

if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
