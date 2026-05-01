# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Place Link\nAll Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 30.04.2026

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
- Existing instances are reconciled: moved to sites 1..N, extras
  are deleted, and new instances are created where needed.
- Instances are pinned after placement.

_____________________________________________________________________
Last Updates:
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
    ElementId,
    IFailuresPreprocessor,
    FailureHandlingOptions,
    FailureProcessingResult,
    FailureSeverity,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import transforms_are_distinct

from plac_window import OA_PlaceLinkAllCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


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


output.print_md('**[STEP 1-B] Failure preprocessor ready -- OK**')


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

output.print_md('**[STEP 2] Transform applicator ready -- OK**')


# =============================================================================
# STEP 2-B -- SHARED SITE ASSIGNMENT
# =============================================================================

def _get_linked_doc(link_type):
    """
    Find the in-memory Document for a given RevitLinkType, or None if unloaded.
    """
    from Autodesk.Revit.DB import Element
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


def _assign_shared_site(inst, site_name, link_type=None):
    """
    Assigns a link instance to a specific shared coordinate site by:
    1. Setting LinkCoordinateSystemLocation to the ProjectLocation in the linked file
    2. Setting SharedCoordinates = True
    3. Recording the site name via the built-in parameter if available

    link_type should be passed to allow lookup of the linked document.
    All operations may silently fail on workshared linked files when the
    Project Info workset is not editable -- that is caught here so the rest
    of the placement is not aborted.
    """
    # [SC-1] Try to find and assign the specific ProjectLocation
    if link_type is not None:
        try:
            linked_doc = _get_linked_doc(link_type)
            if linked_doc is not None:
                proj_loc = _find_project_location_by_name(linked_doc, site_name)
                if proj_loc is not None:
                    inst.LinkCoordinateSystemLocation = proj_loc
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[OK] [SC-1] Linked to ProjectLocation: "{0}"'.format(site_name)
                    )
                else:
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[WARN] [SC-1] ProjectLocation "{0}" not found in linked file'.format(site_name)
                    )
            else:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] [SC-1] Could not access linked document for site "{0}"'.format(site_name)
                )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC-1] LinkCoordinateSystemLocation assignment failed for site "{0}": {1}'.format(
                    site_name, str(ex))
            )

    # [SC-2] Mark as "by shared coordinates"
    try:
        inst.SharedCoordinates = True
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC-2] SharedCoordinates=True failed for site "{0}": {1}'.format(
                site_name, str(ex))
        )

    # [SC-3] Try to write the specific ProjectLocation name via the string parameter.
    # Parameter name varies by Revit localisation; try the known English name.
    try:
        from Autodesk.Revit.DB import BuiltInParameter
        param = inst.get_Parameter(BuiltInParameter.RVT_LINK_REFERENCE_CALLOUT)
        if param is None:
            # Fall back to iterating instance parameters looking for the site label
            for p in inst.Parameters:
                if p.Definition and 'shared' in (p.Definition.Name or '').lower():
                    if not p.IsReadOnly:
                        p.Set(site_name)
                        break
        elif not param.IsReadOnly:
            param.Set(site_name)
    except Exception:
        pass  # Best-effort; position is already correct

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] [SC] Shared site assignment completed: "{0}"'.format(site_name)
    )


output.print_md('**[STEP 2-B] Shared site assigner ready -- OK**')


# =============================================================================
# STEP 3 -- SYNC INSTANCES  (identical to Sync Link Coords)
# =============================================================================

def sync_instances(link_type_id, site_transforms, site_names, existing_insts):
    """
    Reconciles link instances with the list of target transforms.
    - Moves existing instances into position (reuses them).
    - Creates new instances where site count > existing count.
    - Deletes surplus instances.
    Returns (created, moved, deleted) counts.
    """
    link_type = doc.GetElement(link_type_id)
    used_ids = set()
    created  = 0
    moved    = 0
    deleted  = 0

    for i, target_transform in enumerate(site_transforms):
        site_name = site_names[i] if i < len(site_names) else '(site {0})'.format(i + 1)

        if i < len(existing_insts):
            # [3-A] Move existing instance
            inst = existing_insts[i]
            try:
                was_pinned = inst.Pinned
                if was_pinned:
                    inst.Pinned = False
                apply_transform(inst, target_transform, i + 1)
                _assign_shared_site(inst, site_name, link_type)
                inst.Pinned = True
                used_ids.add(inst.Id)
                moved += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-A] Moved existing instance to site {0} ({1})'.format(
                        i + 1, site_name)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-A] Move failed at site {0}: {1}'.format(i + 1, str(ex))
                )
                raise

        else:
            # [3-B] Create new instance
            try:
                new_inst = RevitLinkInstance.Create(doc, link_type_id)
                apply_transform(new_inst, target_transform, i + 1)
                _assign_shared_site(new_inst, site_name, link_type)
                new_inst.Pinned = True
                created += 1
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-B] Created new instance at site {0} ({1})'.format(
                        i + 1, site_name)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-B] Create failed at site {0}: {1}'.format(i + 1, str(ex))
                )
                raise

    # [3-C] Delete surplus instances
    for inst in existing_insts:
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
        TaskDialog.Show('Place Link All Coords', msg)
        return

    link_name = Element.Name.GetValue(link_type)
    output.print_md('**[3] Target link:** {0}'.format(link_name))
    output.print_md('**[3] Sites selected:** {0}'.format(', '.join(site_names)))

    # [4] Log transforms
    output.print_md('**[4] Target transforms:**')
    for i, t in enumerate(site_transforms):
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[{0}] {1}  --  X={2:.3f}  Y={3:.3f}  Z={4:.3f}'.format(
                i + 1, site_names[i], t.Origin.X, t.Origin.Y, t.Origin.Z)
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

    # [6] Transaction
    output.print_md('**[6] Starting transaction...**')
    t = Transaction(doc, 'Place Link at All Shared Coordinates: {0}'.format(link_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(_LinkCoordFailuresPreprocessor())
    t.SetFailureHandlingOptions(fho)
    try:
        t.Start()
        created, moved, deleted = sync_instances(link_type_id, site_transforms, site_names, existing)
        t.Commit()
        output.print_md('**[6] Transaction committed -- OK**')
    except Exception:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[ERROR] Transaction failed and rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Place Link All Coords', 'Transaction failed. Check the output panel.')
        return

    # [7] Summary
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
        'Place Link All Coords -- Done',
        'Link: {0}\n\n'
        '[OK] Created  : {1}\n'
        '[OK] Moved    : {2}\n'
        '[OK] Deleted  : {3}'.format(link_name, created, moved, deleted)
    )


if __name__ == '__main__':
    main()
