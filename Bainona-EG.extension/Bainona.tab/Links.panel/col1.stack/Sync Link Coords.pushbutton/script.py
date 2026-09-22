# -*- coding: utf-8 -*-
# Sync Link Coordinates
# Author: Omar Abdelaziz

__title__  = 'Sync Link Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.2
Date    = 22.09.2026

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

- Mirrored AR placements ARE copied, mirrored to match. The AR placement
  is the authority: a handed flat type placed left handed gets a left
  handed MEP copy. Each one is read back and its hand verified.
- After placing, the tool OFFERS to publish the shared sites into the MEP
  file so Properties shows the site name instead of "<Not Shared>". That
  is a write to the linked file -- it reaches every project linking it
  and host Undo will not reverse it -- so it always asks first, and it
  only ever overwrites site names that already exist in that file.
  Say No and the geometry is still correct; it just reads "<Not Shared>".
- MIRRORED placements can never be published. A shared site is a rigid
  transform (rotation about Z plus a translation) and has no way to
  express a reflection. Those instances stay "<Not Shared>" by necessity.
- Run Site Audit on the MEP file before and after to diff its sites.

_____________________________________________________________________
TODO:
[FEATURE] - Batch mode for all disciplines in one run

_____________________________________________________________________
Last Updates:
- [22.09.2026] v2.2 -- Shared site publishing RESTORED, with gates. v2.0 removed
                       it after PublishCoordinates corrupted apartment files --
                       but that damage came from Link to All Sites, which
                       DERIVES placements arithmetically and published a
                       position computed by a formula that had a sign error.
                       This tool derives nothing: it copies GetTotalTransform()
                       off an AR instance a human placed, so what it publishes
                       is the architect's own coordinate. What actually made
                       v1.3 unsafe HERE was the mirror drop (fixed in v2.1),
                       document resolution by title substring (now
                       link_doc_for_type), and a preprocessor that deleted
                       Revit's own warning (now logged). Publishing runs after
                       the placement transaction commits, only on verified
                       non-mirrored placements, only onto site names that
                       already exist in the MEP file, and only after an
                       explicit confirmation naming that file.
- [22.09.2026] v2.1 -- Mirrored AR placements are now REPRODUCED rather than
                       skipped. v2.0 skipped them because a move plus a
                       rotation about Z cannot make a mirror; the instance is
                       now mirrored once about a vertical plane through its own
                       origin and then aligned, which reproduces the target
                       exactly. (Proof: with both frames keeping BasisZ = +Z,
                       BasisY is fixed at +/-(BasisZ x BasisX) by handedness
                       alone, so matching handedness plus matching BasisX
                       matches the whole frame.)
                       verify_placement now compares handedness too -- without
                       that a mirrored and an unmirrored placement read as
                       identical whenever their BasisX lines up, which is
                       exactly the pair it has to tell apart.
                       Surplus deletion is no longer suppressed for mirrored
                       placements, since the target list is complete again; it
                       is still suppressed if an AR instance cannot be read.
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
    LinkElementId,
    RevitLinkInstance,
    Transaction,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct, iter_with_progress
from bainona.links import (
    LoggingFailuresPreprocessor,
    apply_transform,
    is_reflected,
    link_doc_for_type,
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
# On PublishCoordinates in THIS tool -- read before changing anything below.
#
# PublishCoordinates is the API form of the Publish Coordinates command. It
# OVERWRITES the named ProjectLocation inside the linked file with wherever the
# instance currently sits. No host-side rollback undoes that, and the change
# reaches every other project linking that file. It is banned outright in Link
# to All Sites, which DERIVES placements arithmetically -- publishing a derived
# position means a formula bug rewrites real apartment files, which is exactly
# what happened there.
#
# This tool derives nothing. It reads GetTotalTransform() off an AR instance a
# human placed through the UI and copies it verbatim, so what gets published is
# the architect's own coordinate, and AR is the authority for it by definition.
# That is why publishing is allowed here and nowhere else.
#
# What made v1.3's publish unsafe was never the arithmetic. It was:
#   1. Mirrored AR placements produced UNMIRRORED instances, whose wrong
#      position was then published as the site's definition. Fixed in v2.1 --
#      mirrors are reproduced, and verify_placement checks handedness.
#   2. _get_linked_doc matched documents by bidirectional title substring, so
#      "...-EL-000002" matched "...-EL-0000021" and PublishCoordinates was
#      handed a ProjectLocation from the WRONG document. Fixed -- resolution
#      now goes through link_doc_for_type (GetLinkDocument, then exact path).
#   3. The failure preprocessor called DeleteWarning on everything, which ate
#      Revit's own "the coordinate system of the linked file will be changed"
#      prompt. Fixed -- LoggingFailuresPreprocessor logs and resolves nothing.
#
# Keep all four gates in publish_shared_sites: verified placements only,
# non-mirrored only, existing site names only, and an explicit confirmation.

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
# STEP 2-B -- SHARED SITE PUBLISHING
# =============================================================================

def publish_shared_sites(synced, mep_type_id, mep_type_name):
    """
    Binds each synced instance to its named shared site in the MEP file, so
    Properties reads the site name instead of "<Not Shared>".

    Runs only AFTER the placement transaction has committed, so nothing is
    published that was not first read back and verified.

    Returns (published, skipped_mirrored, skipped_no_site, cancelled).

    This WRITES to the MEP file. Read the long note at the top of this module
    before changing it. In particular: rolling back the transaction below does
    NOT undo the write, because Revit's undo stack is per-document. The
    transaction is here because the API requires one, not because it protects
    anything. The protection is the four gates applied before it.

    Mirrored placements are excluded and cannot be included later: a
    ProjectLocation is a rigid transform (rotation about Z plus translation)
    and has no way to express a reflection. Those instances keep correct
    geometry and read "<Not Shared>".
    """
    mirrored_skips = [name for _id, name, mirrored in synced if mirrored]
    candidates     = [(inst_id, name) for inst_id, name, mirrored in synced
                      if not mirrored]

    if not candidates:
        output.print_md(
            '**[SKIP] [7] Nothing to publish** -- every synced placement is mirrored, '
            'and a shared site cannot describe a mirror.'
        )
        return 0, len(mirrored_skips), 0, False

    # [7-A] Resolve the MEP document by GetLinkDocument, then by exact path --
    # never by title substring. An ElementId from the wrong document is
    # meaningless in the right one.
    linked_doc = link_doc_for_type(doc, mep_type_id)
    if linked_doc is None:
        output.print_md(
            '**[SKIP] [7] Shared sites not published** -- the MEP document could not '
            'be resolved (link unloaded?). Placements are correct and will read '
            '"<Not Shared>".'
        )
        return 0, len(mirrored_skips), 0, False

    # [7-B] Existing sites only. PublishCoordinates overwrites a site that is
    # already there; it cannot create one, and nothing here should try to.
    sites = {}
    try:
        for proj_loc in linked_doc.ProjectLocations:
            try:
                sites[proj_loc.Name] = proj_loc
            except Exception:
                continue
    except Exception as ex:
        output.print_md(
            '**[SKIP] [7]** Could not read ProjectLocations from the MEP file: {0}'.format(str(ex))
        )
        return 0, len(mirrored_skips), 0, False

    targets   = [(inst_id, name) for inst_id, name in candidates if name in sites]
    no_site   = [name for _inst_id, name in candidates if name not in sites]

    for name in no_site:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] [7] No site named "{0}" exists in the MEP file -- '
            'not published. (This tool overwrites existing sites; it does not create '
            'new ones.)'.format(name)
        )

    if not targets:
        output.print_md(
            '**[SKIP] [7] Nothing to publish** -- no matching site names in the MEP file.'
        )
        return 0, len(mirrored_skips), len(no_site), False

    # [7-C] Confirm. This writes to a file other projects link, so it is never
    # silent -- and Revit's own warning is logged rather than deleted.
    try:
        mep_path = linked_doc.PathName or mep_type_name
    except Exception:
        mep_path = mep_type_name

    confirm = TaskDialog.Show(
        'Publish Shared Sites',
        'Write {0} shared coordinate site(s) into the MEP file?\n\n'
        '{1}\n\n'
        'This updates those named sites inside that file to match the AR '
        'placements just synced. It is a change to the LINKED FILE, so it '
        'reaches every project that links it and Undo in this model will not '
        'reverse it.\n\n'
        'Skip this and the placements stay geometrically correct but read '
        '"<Not Shared>".\n\n'
        'Publish now?'.format(len(targets), mep_path),
        TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    )
    if confirm != TaskDialogResult.Yes:
        output.print_md(
            '**[SKIP] [7] Publishing cancelled at confirm dialog.** Placements are '
            'committed and correct; they will read "<Not Shared>".'
        )
        return 0, len(mirrored_skips), len(no_site), True

    # [7-D] Publish.
    output.print_md('**[7] Publishing {0} shared site(s)...**'.format(len(targets)))
    published = 0
    t = Transaction(doc, 'Publish Shared Sites: {0}'.format(mep_type_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(LoggingFailuresPreprocessor(output))
    t.SetFailureHandlingOptions(fho)
    try:
        t.Start()
        for inst_id, site_name in iter_with_progress(
                targets, 'Publishing shared sites', cancellable=False):
            try:
                doc.PublishCoordinates(LinkElementId(inst_id, sites[site_name].Id))
                published += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [7] Published "{0}"'.format(site_name)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] [7] Publish failed for "{0}": {1}'.format(
                        site_name, str(ex))
                )
        t.Commit()
    except Exception:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[WARN] [7] Publishing failed. Placements are still correct:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    output.print_md(
        '**[7] Published {0} of {1}.** Run Site Audit on the MEP file to diff its '
        'sites before and after.'.format(published, len(targets))
    )
    return published, len(mirrored_skips), len(no_site), False


# =============================================================================
# STEP 3 -- SYNC INSTANCES
# =============================================================================

def _place(inst, target_transform, site_name):
    """
    Position one instance and prove it landed where it was asked to.

    allow_mirror is on because an AR placement is the authority here: whatever
    hand the architect placed, the MEP copy has to match it. verify_placement
    compares handedness too, so a mirror that silently failed to apply is
    caught here rather than shipped.
    """
    apply_transform(doc, inst, target_transform, site_name, allow_mirror=True)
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

    allow_delete is False when any AR placement could not be read. Surplus
    deletion assumes the target list is the complete intended set, so deleting
    against a short list would destroy MEP placements that are still wanted.

    Returns (created, moved, deleted, synced, completed).

    synced is [(ElementId, site_name, is_mirrored), ...] for every instance that
    was placed and verified -- the input to the shared-site step, which runs
    only after this transaction has committed.

    completed is False if the user cancelled the progress bar mid-run; in that
    case surplus instances are NOT deleted so the caller can roll everything
    back.
    """
    used_ids = set()
    created  = 0
    moved    = 0
    deleted  = 0
    synced   = []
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
                synced.append((inst.Id, site_name, is_reflected(target_transform)))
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
                synced.append((new_inst.Id, site_name, is_reflected(target_transform)))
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
        return created, moved, deleted, synced, completed

    if not allow_delete:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] Surplus deletion skipped: some AR placements '
            'were not synced, so the target list is incomplete and deleting against '
            'it could remove MEP placements that are still wanted.'
        )
        return created, moved, deleted, synced, completed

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

    return created, moved, deleted, synced, completed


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
    unreadable     = []
    try:
        for val in arch_instance_ids:
            inst_id = ElementId(val)
            inst    = doc.GetElement(inst_id)
            if not inst:
                # Cannot read it, so cannot sync it -- and the target list is
                # now short, which must suppress surplus deletion below.
                unreadable.append(str(inst_id))
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] AR instance {0} could not be read -- skipped.'.format(str(inst_id))
                )
                continue
            transform = inst.GetTotalTransform()
            # Element.Name on a link instance returns the full display name:
            # '<file.rvt> : <ElementId> : location <SiteName>'
            # We extract just the bare site name for reporting.
            full_name = Element.Name.GetValue(inst) or '(unnamed)'
            site_name = _extract_site_name(full_name)

            # A mirrored AR placement is reproduced as a mirrored MEP placement.
            # The AR placement is the authority: a handed flat type placed left
            # handed must get a left handed MEP copy, and the unmirrored copy
            # this used to place instead was wrong in a way nobody would see on
            # screen. Noted here so the summary can report the count.
            mirrored = is_reflected(transform)
            if mirrored:
                mirrored_names.append(site_name)

            ar_transforms.append(transform)
            ar_site_names.append(site_name)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[+] "{0}" -> site: "{1}"  X={2:.3f}  Y={3:.3f}  Z={4:.3f}{5}'.format(
                    full_name,
                    site_name,
                    transform.Origin.X,
                    transform.Origin.Y,
                    transform.Origin.Z,
                    '  [MIRRORED]' if mirrored else '')
            )
    except Exception:
        output.print_md('**[ERROR] Failed to extract transforms:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    if mirrored_names:
        output.print_md(
            '**[4] {0} mirrored AR placement(s) will be mirrored to match:** {1}'.format(
                len(mirrored_names), ', '.join(mirrored_names))
        )

    if not ar_transforms:
        msg = 'No usable AR placements were selected. Nothing was changed.'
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
    # One transaction, host document only. Nothing here touches the MEP file.
    # Publishing shared sites is a separate, confirmed step that runs only
    # after this one has committed, so nothing is ever published that was not
    # first read back and verified.
    # -------------------------------------------------------------------------
    output.print_md('**[6] Starting placement transaction...**')
    t = Transaction(doc, 'Sync Link Coordinates: {0}'.format(mep_type_name))
    preprocessor = LoggingFailuresPreprocessor(output)
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(preprocessor)
    t.SetFailureHandlingOptions(fho)
    completed = False
    synced    = []
    try:
        t.Start()
        created, moved, deleted, synced, completed = sync_instances(
            mep_type_id, ar_transforms, ar_site_names, existing_mep,
            allow_delete=(not unreadable)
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

    # -------------------------------------------------------------------------
    # [7] Publish shared sites -- separate, confirmed, and only for placements
    # that just passed verification. See the note at the top of this module.
    # -------------------------------------------------------------------------
    # _pub_mirrored repeats len(mirrored_names); the summary reports that instead.
    published, _pub_mirrored, pub_no_site, pub_cancelled = publish_shared_sites(
        synced, mep_type_id, mep_type_name
    )

    # [8] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Created and verified     | {0} |\n'
        '| [OK] Moved and verified       | {1} |\n'
        '| [OK] Deleted                  | {2} |\n'
        '| [OK] Mirrored to match AR     | {3} |\n'
        '| [OK] Shared sites published   | {4} |\n'
        '| [SKIP] No such site in MEP    | {5} |\n'
        '| [WARN] AR instance unreadable | {6} |'.format(
            created, moved, deleted, len(mirrored_names),
            published, pub_no_site, len(unreadable))
    )

    extra = ''
    if mirrored_names:
        extra += (
            '\n\n[OK] {0} placement(s) were mirrored to match the AR hand. A shared '
            'site cannot describe a mirror, so these read "<Not Shared>".'.format(
                len(mirrored_names))
        )
    if published:
        extra += (
            '\n\n[OK] {0} shared site(s) written into the MEP file. Run Site Audit '
            'on it to diff the result.'.format(published)
        )
    elif pub_cancelled:
        extra += '\n\n[SKIP] Shared sites not published (cancelled at confirm).'
    if pub_no_site:
        extra += (
            '\n\n[SKIP] {0} site name(s) do not exist in the MEP file, so nothing '
            'was written for them.'.format(pub_no_site)
        )
    if unreadable:
        extra += (
            '\n\n[WARN] {0} AR instance(s) could not be read, so surplus deletion '
            'was skipped this run -- no MEP placement was removed on the strength '
            'of an incomplete target list.'.format(len(unreadable))
        )

    TaskDialog.Show(
        'Sync Link Coordinates -- Done',
        'MEP link: {0}\n\n'
        '[OK] Created  : {1}\n'
        '[OK] Moved    : {2}\n'
        '[OK] Deleted  : {3}{4}\n\n'
        'Every placement was read back and verified against its AR target, '
        'including its hand.'.format(
            mep_type_name, created, moved, deleted, extra)
    )

if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
