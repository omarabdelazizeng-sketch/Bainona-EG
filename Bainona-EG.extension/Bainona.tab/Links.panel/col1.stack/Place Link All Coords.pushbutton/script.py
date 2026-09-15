# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Link to All Sites'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.0
Date    = 11.09.2026

_____________________________________________________________________
Description:

Places a loaded Revit link at ALL of its shared coordinate sites
in a single operation.

The linked .rvt file must already have multiple ProjectLocations
(shared coordinate sites) baked into it via Acquire / Publish
Coordinates.

This tool only READS those sites. It never writes to the linked file.

Example:
  Link    -->  Building-AR.rvt  (has 10 shared sites: B1, B2, ... B10)
  Result  -->  Building-AR placed once at each of the 10 positions

_____________________________________________________________________
How-To:

1. Click the button.
2. Select the link you want to place from the dropdown.
3. The tool reads all ProjectLocations from the linked file and shows
   each one's position and angle.
4. Check/uncheck individual sites in the grid (all selected by default).
5. Click "Place at All Sites".

_____________________________________________________________________
Notes:

- The link must be LOADED (not unloaded) for site detection to work.
- Placed instances show "<Not Shared>" in the Shared Site property.
  That is expected and harmless. Revit has no API to bind an instance
  to a named site without writing to the linked file, and the geometry
  is positioned correctly either way. Other disciplines link the file
  by its own sites, which this tool leaves untouched.
- This tool only CREATES new instances -- one per selected site.
  Existing instances of the link are PRESERVED (never moved or deleted).
- Because existing instances are preserved, running the tool a second
  time places duplicates. Delete old instances first if re-placing.
- Instances are pinned after placement.
- Every placement is read back and checked against its target. If any
  one is off, the whole run is rolled back.

_____________________________________________________________________
Last Updates:
- [11.09.2026] v2.0 -- Removed PublishCoordinates. It is the API form of
                       the Publish Coordinates command: it OVERWRITES the
                       named ProjectLocation inside the linked file with
                       wherever the instance currently sits. Used here in
                       the belief that it "bound" an instance to a site,
                       it rewrote the shared sites of every linked file
                       the tool touched -- damage that is not covered by
                       the host's undo stack and that propagates to every
                       other project linking that file.
                       Site transforms are now derived by probing
                       GetProjectPosition at four points instead of
                       reconstructing them from ProjectPosition.Angle.
                       The old math used opposite sign conventions for
                       its rotation and its translation, so every rotated
                       site was placed out by twice its own angle -- a 90
                       degree site landed 180 degrees out, which reads as
                       a mirrored placement.
                       Added an Angle column, per-placement verification,
                       a guard against mirrored targets, and a failure
                       preprocessor that logs warnings instead of deleting
                       them.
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
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct, iter_with_progress
from bainona.links import (
    LoggingFailuresPreprocessor,
    apply_transform,
    transform_angle_degrees,
    verify_placement,
)

from plac_window import OA_PlaceLinkAllCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# STEP 2 -- PLACE INSTANCES
# =============================================================================

def place_instances(link_type_id, site_transforms, site_names, existing_insts):
    """
    Creates and positions one new link instance per selected site.

    Existing instances are NOT touched (preserved).

    Every placement is read back with verify_placement and a mismatch aborts
    the run, so a bad transform can never be committed. The bug this replaces
    was a wrong transform that nothing ever checked.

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
            apply_transform(doc, new_inst, target_transform, site_name)

            ok, d_origin, d_angle = verify_placement(new_inst, target_transform)
            if not ok:
                raise Exception(
                    'Placement check failed for site "{0}": off by {1:.6f} ft '
                    'and {2:.6f} deg.'.format(site_name, d_origin, d_angle)
                )

            new_inst.Pinned = True
            created_pairs.append((new_inst.Id, site_name))
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [3] Placed instance at site {0} ({1}) '
                '-- verified'.format(i + 1, site_name)
            )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[ERROR] [3] Failed at site {0}: {1}'.format(i + 1, str(ex))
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


# =============================================================================
# STEP 3 -- MAIN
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
            '&nbsp;&nbsp;&nbsp;[{0}] {1}  --  X={2:.3f}  Y={3:.3f}  Z={4:.3f}  '
            'Angle={5:.3f} deg'.format(
                i + 1, site_names[i], tr.Origin.X, tr.Origin.Y, tr.Origin.Z,
                transform_angle_degrees(tr))
        )

    # [4-B] Sanity check: are all transforms distinct?
    if not transforms_are_distinct(site_transforms) and len(site_transforms) > 1:
        TaskDialog.Show(
            'Transform Warning',
            'Multiple sites resolve to the exact same position and angle.\n\n'
            'This may indicate a problem with the shared coordinate data '
            'in the linked file. Verify the link has real offsets per site.'
        )
        return

    # [5] Collect existing instances of this link type
    output.print_md('**[5] Collecting existing instances...**')
    all_instances = FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
    existing      = [inst for inst in all_instances if inst.GetTypeId() == link_type_id]
    output.print_md('**[5]** {0} existing instance(s) found.'.format(len(existing)))

    # -------------------------------------------------------------------------
    # [6] TRANSACTION -- Place and position the link instances
    #
    # One transaction, host document only. Nothing here writes to the linked
    # file: its shared sites are read in the window and never modified. Do not
    # reintroduce PublishCoordinates -- it overwrites the linked file's own site
    # definitions and no host-side rollback can undo that.
    # -------------------------------------------------------------------------
    output.print_md('**[6] Starting placement transaction...**')
    t = Transaction(doc, 'Place Link at All Shared Coordinates: {0}'.format(link_name))
    preprocessor = LoggingFailuresPreprocessor(output)
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(preprocessor)
    t.SetFailureHandlingOptions(fho)
    created_pairs = []
    completed     = False
    try:
        t.Start()
        created_pairs, completed = place_instances(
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
        output.print_md('**[ERROR] Placement failed and was rolled back. No instances were placed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(
            'Link to All Sites',
            'Placement failed and was rolled back.\n\n'
            'No instances were placed and the linked file was not modified.\n\n'
            'Check the output panel for details.'
        )
        return

    # [7] Summary
    created = len(created_pairs)
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Created and verified | {0} |'.format(created)
    )
    TaskDialog.Show(
        'Link to All Sites -- Done',
        'Link: {0}\n\n'
        '[OK] Placed and verified {1} instance(s).\n\n'
        'The linked file was not modified.\n\n'
        'Shared Site will read "<Not Shared>" on these instances. That is '
        'expected -- the geometry is positioned correctly.'.format(link_name, created)
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
