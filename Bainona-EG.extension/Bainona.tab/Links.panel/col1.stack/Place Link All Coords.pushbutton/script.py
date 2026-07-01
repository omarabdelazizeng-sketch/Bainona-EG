# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Link to All Sites'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.1
Date    = 01.07.2026

_____________________________________________________________________
Description:

Places a loaded Revit link at ALL of its shared coordinate sites
in a single operation.

The linked .rvt file must have multiple ProjectLocations (shared
coordinate sites) baked into it via Acquire / Publish Coordinates.

Example:
  Link    -->  Building-AR.rvt  (has 10 shared sites: B1, B2, ... B10)
  Result  -->  Building-AR placed once at each of the 10 positions

_____________________________________________________________________
How-To:

1. Click the button.
2. Select the link you want to place from the dropdown.
3. The tool reads all ProjectLocations from the linked file.
4. Check/uncheck individual sites in the grid (all selected by default).
5. Click "Place at All Sites".

_____________________________________________________________________
Notes:

- The link must be LOADED (not unloaded) for site detection to work.
- This tool only CREATES new instances -- one per selected site.
  Existing instances of the link are PRESERVED (never moved or deleted).
- Because existing instances are preserved, running the tool a second
  time places duplicates. Delete old instances first if re-placing.
- Instances are pinned after placement.

_____________________________________________________________________
Last Updates:
- [01.07.2026] v1.1 -- Cancelling the progress bar now rolls back cleanly
                       (no partial placement); progress shown for publish
                       step; docs corrected to match create-only behaviour;
                       removed unused imports and load-time log noise
- [30.04.2026] v1.0 -- Initial release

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
    LinkElementId,
    IFailuresPreprocessor,
    FailureProcessingResult,
    FailureSeverity,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct, iter_with_progress

from plac_window import OA_PlaceLinkAllCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821


# =============================================================================
# STEP 1-B -- FAILURE PREPROCESSOR
# =============================================================================

class _LinkCoordFailuresPreprocessor(IFailuresPreprocessor):
    """
    Handles the 'Project Info workset not editable in the Linked File'
    failure that Revit raises when it tries to update shared-coordinate
    data in a workshared link whose Project Info workset is checked out
    by another user (or is read-only).

    Strategy:
      - Warnings  → delete silently (they are informational).
      - Errors    → attempt ResolveFailure with any available resolution.
                    If no resolution exists, leave the failure in place but
                    return Continue so the rest of the transaction survives.
    """

    def PreprocessFailures(self, fa):  # noqa: N802
        for msg in list(fa.GetFailureMessages()):
            try:
                sev = msg.GetSeverity()
                if sev == FailureSeverity.Warning:
                    fa.DeleteWarning(msg)
                elif sev == FailureSeverity.Error:
                    res_types = list(msg.GetApplicableResolutionTypes())
                    if res_types:
                        fa.ResolveFailure(msg)
                    # If no resolution is available Revit will still try to
                    # honour the FailureProcessingResult we return below.
            except Exception:
                pass
        return FailureProcessingResult.Continue


# =============================================================================
# STEP 2 -- APPLY TRANSFORM  (identical to Sync Link Coords)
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
# STEP 2-B -- SHARED SITE ASSIGNMENT
# =============================================================================

def _get_linked_doc(link_type):
    """
    Find the in-memory Document for a given RevitLinkType, or None if unloaded.
    """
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
    """
    Find a ProjectLocation in the linked document by matching its name.
    Returns the ProjectLocation object or None if not found.
    """
    try:
        for proj_loc in linked_doc.ProjectLocations:
            if proj_loc.Name == site_name:
                return proj_loc
    except Exception:
        pass
    return None


def _assign_shared_site(inst, site_name, link_type=None, linked_doc_cache=None):
    """
    Publishes the link instance's position to a specific named ProjectLocation
    in the linked file using the correct two-argument LinkElementId overload:

        doc.PublishCoordinates(LinkElementId(linkInstanceId, projLocationId))

    This binds the instance to the named shared coordinate site so the
    Properties panel shows the correct site name instead of 'Not Shared'.
    Must be called inside an open host transaction.
    """
    linked_doc = linked_doc_cache
    if linked_doc is None and link_type is not None:
        linked_doc = _get_linked_doc(link_type)

    if linked_doc is None:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC] Linked document not found; '
            'Shared Site will show as Not Shared.'
        )
        return

    proj_loc = _find_project_location_by_name(linked_doc, site_name)
    if proj_loc is None:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC] ProjectLocation "{0}" not found '
            'in linked file.'.format(site_name)
        )
        return

    try:
        # LinkElementId(linkInstanceId, linkedElementId) targets a specific
        # ProjectLocation (by its ElementId in the linked doc) for this instance.
        target_id = LinkElementId(inst.Id, proj_loc.Id)
        doc.PublishCoordinates(target_id)
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[OK] [SC] PublishCoordinates succeeded '
            '-- Shared Site: "{0}"'.format(site_name)
        )
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC] PublishCoordinates failed '
            'for "{0}": {1}'.format(site_name, str(ex))
        )


# =============================================================================
# STEP 3 -- SYNC INSTANCES  (identical to Sync Link Coords)
# =============================================================================

def sync_instances(link_type_id, site_transforms, site_names, existing_insts):
    """
    STEP 1 of placement: Creates and positions one new link instance per site.

    - Creates each instance inside the open host transaction, moves/rotates it
      into position, and pins it.
    - Existing instances are NOT touched (preserved).
    - Shared-site binding is done separately by PublishCoordinates AFTER this
      transaction commits (see publish_shared_sites); it cannot be set here
      because RevitLinkInstance has no LinkCoordinateSystemLocation property
      and PublishCoordinates has no effect inside the placement transaction.

    Returns (created_pairs, completed).
    created_pairs is a list of (ElementId, site_name) for the created instances.
    completed is False if the user cancelled the progress bar mid-run, so the
    caller can roll the whole placement back instead of committing a partial set.
    """
    created_pairs = []  # list of (ElementId, site_name)
    targets       = list(enumerate(site_transforms))
    processed     = 0

    for i, target_transform in iter_with_progress(
            targets, 'Placing link instances'):
        processed += 1
        site_name = site_names[i] if i < len(site_names) else '(site {0})'.format(i + 1)
        try:
            new_inst = RevitLinkInstance.Create(doc, link_type_id)
            apply_transform(new_inst, target_transform, i + 1)
            new_inst.Pinned = True
            created_pairs.append((new_inst.Id, site_name))
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [3] Placed instance at site {0} ({1})'.format(i + 1, site_name)
            )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[ERROR] [3] Create failed at site {0}: {1}'.format(i + 1, str(ex))
            )
            raise

    completed = (processed == len(targets))
    if not completed:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] Cancelled after {0}/{1} sites -- '
            'placement will be rolled back.'.format(processed, len(targets))
        )

    if existing_insts:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[INFO] {0} existing instance(s) were preserved (not modified).'.format(len(existing_insts))
        )

    return created_pairs, completed


def publish_shared_sites(created_pairs, link_type):
    """
    STEP 2 of placement: Assigns each newly created link instance to its
    corresponding shared coordinate site.

    Must be called AFTER the placement transaction has been committed.
    PublishCoordinates writes into the linked file (a separate document)
    and will silently fail or have no effect when called inside an open
    host transaction.
    """
    linked_doc = _get_linked_doc(link_type)
    ok_count   = 0
    fail_count = 0

    for inst_id, site_name in iter_with_progress(
            created_pairs, 'Publishing shared sites', cancellable=False):
        inst = doc.GetElement(inst_id)
        if inst is None:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC] Instance for site "{0}" not found after commit.'.format(site_name)
            )
            fail_count += 1
            continue
        try:
            _assign_shared_site(inst, site_name, link_type, linked_doc)
            ok_count += 1
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[ERROR] [SC] Assignment failed for "{0}": {1}'.format(site_name, str(ex))
            )
            fail_count += 1

    output.print_md(
        '**[SC] Shared site assignment: {0} OK, {1} failed.**'.format(ok_count, fail_count)
    )
    return ok_count


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Place Link at All Shared Coordinates')

    # [1] Launch the UI
    output.print_md('**[1] Launching UI...**')
    try:
        ui_window = OA_PlaceLinkAllCoordsWindow(doc)
        ui_window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] UI Failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    # [2] Check for cancellation
    if not ui_window.result_params:
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Extract parameters from UI
    link_type_id    = ui_window.result_params['link_type_id']
    site_transforms = ui_window.result_params['site_transforms']
    site_names      = ui_window.result_params['site_names']

    link_type = doc.GetElement(link_type_id)
    if link_type is None:
        msg = 'Link type not found (id={0}). It may be unloaded.'.format(link_type_id)
        output.print_md('**[ERROR] [3]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    link_name = Element.Name.GetValue(link_type)
    output.print_md('**[3] Target link:** {0}'.format(link_name))
    output.print_md('**[3] Sites selected:** {0}'.format(', '.join(site_names)))

    # [4] Log transforms
    output.print_md('**[4] Target transforms:**')
    for i, tr in enumerate(site_transforms):
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[{0}] {1}  --  X={2:.3f}  Y={3:.3f}  Z={4:.3f}'.format(
                i + 1, site_names[i], tr.Origin.X, tr.Origin.Y, tr.Origin.Z)
        )

    # [4-B] Sanity check: are all transforms distinct?
    if not transforms_are_distinct(site_transforms) and len(site_transforms) > 1:
        TaskDialog.Show(
            'Transform Warning',
            'Multiple sites share the exact same computed origin.\n\n'
            'This may indicate a problem with the shared coordinate data '
            'in the linked file. Verify the link has real XY offsets per site.'
        )
        return

    # [5] Collect existing instances of this link type
    output.print_md('**[5] Collecting existing instances...**')
    all_instances = FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
    existing      = [inst for inst in all_instances if inst.GetTypeId() == link_type_id]
    output.print_md('**[5]** {0} existing instance(s) found.'.format(len(existing)))

    # -------------------------------------------------------------------------
    # [6] TRANSACTION 1 — Place and position the link instances
    # PublishCoordinates must run AFTER this transaction is committed because
    # it writes to the linked file (a separate document) and will silently
    # fail or be overwritten if called inside an open host transaction.
    # -------------------------------------------------------------------------
    output.print_md('**[6] Starting placement transaction...**')
    t = Transaction(doc, 'Place Link at All Shared Coordinates: {0}'.format(link_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(_LinkCoordFailuresPreprocessor())
    t.SetFailureHandlingOptions(fho)
    created_pairs = []
    completed     = False
    try:
        t.Start()
        created_pairs, completed = sync_instances(
            link_type_id, site_transforms, site_names, existing)
        if not completed:
            # User cancelled mid-run: discard the partial placement.
            t.RollBack()
            output.print_md('**[SKIP] Cancelled by user -- no instances were placed.**')
            TaskDialog.Show('Link to All Sites', 'Cancelled. No instances were placed.')
            return
        t.Commit()
        output.print_md('**[6] Placement transaction committed -- OK** ({0} instance(s))'.format(len(created_pairs)))
    except Exception:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[ERROR] Placement transaction failed and rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Link to All Sites', 'Placement failed. Check the output panel.')
        return

    # -------------------------------------------------------------------------
    # [7] TRANSACTION 2 — Publish shared coordinates
    # PublishCoordinates modifies the host document so it MUST run inside
    # an open host transaction (separate from the placement transaction).
    # -------------------------------------------------------------------------
    output.print_md('**[7] Assigning shared coordinate sites...**')
    t2 = Transaction(doc, 'Publish Shared Coordinate Sites')
    fho2 = t2.GetFailureHandlingOptions()
    fho2.SetFailuresPreprocessor(_LinkCoordFailuresPreprocessor())
    t2.SetFailureHandlingOptions(fho2)
    try:
        t2.Start()
        publish_shared_sites(created_pairs, link_type)
        t2.Commit()
        output.print_md('**[7] Shared site transaction committed -- OK**')
    except Exception:
        if t2.HasStarted():
            t2.RollBack()
        output.print_md('**[WARN] Shared site transaction failed (links are still placed correctly):**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    # [8] Summary
    created = len(created_pairs)
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Created | {0} |'.format(created)
    )
    TaskDialog.Show(
        'Link to All Sites -- Done',
        'Link: {0}\n\n'
        '[OK] Placed {1} instance(s).\n\n'
        'Check the output panel for shared site assignment results.'.format(link_name, created)
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
