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


def _log_all_parameters(inst, label="Link Instance"):
    """
    Debug helper: Log all writable parameters on the instance to help identify
    which parameter controls the shared coordinate display in the properties panel.
    """
    try:
        output.print_md('&nbsp;&nbsp;&nbsp;**[DEBUG] Parameters on {0}:**'.format(label))
        for p in inst.Parameters:
            if p.Definition:
                try:
                    val = p.AsString() if not p.IsReadOnly else "(read-only)"
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;- {0} = {1}'.format(p.Definition.Name, val)
                    )
                except Exception:
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;- {0} = (unable to read)'.format(p.Definition.Name)
                    )
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [DEBUG] Parameter logging failed: {0}'.format(str(ex))
        )


def _assign_shared_site(inst, site_name, link_type=None, linked_doc_cache=None):
    """
    Assigns a link instance to a specific shared coordinate site by:
    1. Setting LinkCoordinateSystemLocation to the ProjectLocation in the linked file
    2. Setting SharedCoordinates = True
    3. Recording the site name via the built-in parameter if available

    link_type should be passed to allow lookup of the linked document.
    linked_doc_cache can be passed to reuse an already-retrieved document (for performance).
    All operations may silently fail on workshared linked files when the
    Project Info workset is not editable -- that is caught here so the rest
    of the placement is not aborted.
    """
    # [SC-1] Find the linked document (use cache if provided for efficiency)
    linked_doc = linked_doc_cache
    if linked_doc is None and link_type is not None:
        linked_doc = _get_linked_doc(link_type)

    # [SC-2] Mark as "by shared coordinates" FIRST (this must be set before LinkCoordinateSystemLocation)
    try:
        inst.SharedCoordinates = True
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[OK] [SC-2] SharedCoordinates property set to True'
        )
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC-2] SharedCoordinates=True failed: {0}'.format(str(ex))
        )

    # [SC-2B] Try to find and assign the specific ProjectLocation
    if linked_doc is not None:
        try:
            proj_loc = _find_project_location_by_name(linked_doc, site_name)
            if proj_loc is not None:
                # CRITICAL: Set LinkCoordinateSystemLocation to bind to the shared coordinate
                # This MUST be called AFTER setting SharedCoordinates = True
                inst.LinkCoordinateSystemLocation = proj_loc
                
                # Verify it was set correctly
                try:
                    actual_location = inst.LinkCoordinateSystemLocation
                    actual_name = actual_location.Name if actual_location else "None"
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[OK] [SC-2B] LinkCoordinateSystemLocation set to: "{0}" (verified: {1})'.format(
                            site_name, actual_name)
                    )
                except Exception:
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[OK] [SC-2B] LinkCoordinateSystemLocation assigned to: "{0}"'.format(site_name)
                    )
            else:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] [SC-2B] ProjectLocation "{0}" not found in linked file'.format(site_name)
                )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC-2B] LinkCoordinateSystemLocation assignment failed: {0}'.format(str(ex))
            )
    else:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC-2B] Could not access linked document'
        )

    # [SC-3] Update parameters to the correct site name
    # This ensures the properties panel shows the correct shared coordinate
    param_updated = False
    
    try:
        from Autodesk.Revit.DB import BuiltInParameter
        param = inst.get_Parameter(BuiltInParameter.RVT_LINK_REFERENCE_CALLOUT)
        if param is not None and not param.IsReadOnly:
            # Set the parameter value directly
            param.Set(site_name)
            param_updated = True
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [SC-3] Parameter RVT_LINK_REFERENCE_CALLOUT updated to: "{0}"'.format(site_name)
            )
        else:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC-3] RVT_LINK_REFERENCE_CALLOUT is {0}'.format(
                    'read-only' if param and param.IsReadOnly else 'not found')
            )
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC-3] RVT_LINK_REFERENCE_CALLOUT update failed: {0}'.format(str(ex))
        )

    # [SC-4] Fallback: search for shared coordinate parameter by name (more broadly)
    if not param_updated:
        try:
            # Search for parameters that might represent shared coordinates
            search_keywords = ['shared', 'location', 'coordinate', 'reference', 'callout']
            for p in inst.Parameters:
                if p.Definition and not p.IsReadOnly:
                    param_name = (p.Definition.Name or '').lower()
                    if any(keyword in param_name for keyword in search_keywords):
                        try:
                            p.Set(site_name)
                            param_updated = True
                            output.print_md(
                                '&nbsp;&nbsp;&nbsp;[OK] [SC-4] Parameter "{0}" updated to: "{1}"'.format(
                                    p.Definition.Name, site_name)
                            )
                            break
                        except Exception:
                            pass
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC-4] Fallback parameter search failed: {0}'.format(str(ex))
            )

    if not param_updated:
        # Try forcing the Revit displayed name field directly if possible
        try:
            Element.Name.SetValue(inst, site_name)
            param_updated = True
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [SC-5] Instance name updated to: "{0}"'.format(site_name)
            )
        except Exception:
            pass

    if not param_updated:
        # Last attempt: exact known UI label names that display shared coordinates
        try:
            for exact_name in ['Shared Site', 'Site', 'Shared Location', 'Link Reference Callout']:
                param = inst.LookupParameter(exact_name)
                if param is not None and not param.IsReadOnly:
                    try:
                        param.Set(site_name)
                        param_updated = True
                        output.print_md(
                            '&nbsp;&nbsp;&nbsp;[OK] [SC-6] Exact parameter "{0}" updated to: "{1}"'.format(
                                exact_name, site_name)
                        )
                        break
                    except Exception:
                        continue
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] [SC-6] Exact parameter update failed: {0}'.format(str(ex))
            )

    if not param_updated:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] [SC-7] No updatable shared coordinate parameter found'
        )

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] [SC] Shared site assignment completed: "{0}"'.format(site_name)
    )


output.print_md('**[STEP 2-B] Shared site assigner ready -- OK**')


# =============================================================================
# STEP 3 -- SYNC INSTANCES  (identical to Sync Link Coords)
# =============================================================================

def sync_instances(link_type_id, site_transforms, site_names, existing_insts):
    """
    Creates new link instances at each selected shared coordinate site.
    
    ADDITIVE APPROACH:
    - Preserves all existing instances (does NOT move or delete them)
    - Creates NEW instances for EACH selected site
    - This allows the original link to remain while copies are placed at all sites
    
    Example: If you have 1 existing link and select 10 sites:
    - Result: 1 original + 10 new = 11 total instances
    
    Returns (created, moved, deleted) counts.
    """
    link_type = doc.GetElement(link_type_id)
    created  = 0
    moved    = 0
    deleted  = 0

    # Get the linked document once for efficiency
    linked_doc = _get_linked_doc(link_type)

    # Create a NEW instance for EACH selected site
    # Do NOT reuse or move existing instances
    for i, target_transform in enumerate(site_transforms):
        site_name = site_names[i] if i < len(site_names) else '(site {0})'.format(i + 1)

        try:
            # Create a fresh NEW instance for this site
            new_inst = RevitLinkInstance.Create(doc, link_type_id)
            
            # Apply the transform (position and rotation)
            apply_transform(new_inst, target_transform, i + 1)
            
            # Assign it to the shared coordinate site
            _assign_shared_site(new_inst, site_name, link_type, linked_doc)
            
            # Pin the instance to prevent accidental moves
            new_inst.Pinned = True
            
            created += 1
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] [3] Created instance #{0} at site {1} ({2})'.format(
                    created, i + 1, site_name)
            )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[ERROR] [3] Create failed at site {0}: {1}'.format(i + 1, str(ex))
            )
            raise

    # Inform user that existing instances were preserved
    if existing_insts:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[INFO] {0} existing instance(s) were preserved (not modified).'.format(len(existing_insts))
        )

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
