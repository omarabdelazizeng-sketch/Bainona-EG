# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Link to All Sites'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 3.0
Date    = 15.09.2026

_____________________________________________________________________
Description:

Places a loaded Revit link at ALL of its shared coordinate sites
in a single operation.

Revit does the placement itself. The tool sets the linked document's
active site and calls

    RevitLinkInstance.Create(doc, typeId, ImportPlacement.Shared)

which is the same code path as linking by shared coordinates by hand.
Nothing is computed here, so there is no placement maths to get wrong.

_____________________________________________________________________
How-To:

1. Link the model once, by shared coordinates.
2. Click the button and pick that link.
3. Tick the sites you want it repeated at.
4. Click "Place at All Sites".

Sites that already carry a placement are left alone, so re-running does
not create duplicates.

_____________________________________________________________________
Notes:

- The link must be LOADED for site detection to work.
- The site list shows Revit's own stored numbers for each site. They
  are read, never written.
- The linked document's active site is changed while placing and put
  back afterwards. No site DEFINITION is ever modified.

_____________________________________________________________________
Last Updates:
- [15.09.2026] v3.0 -- Let Revit place the link.
                       v2.0 computed each placement from the site's
                       ProjectPosition and moved the instance there by
                       hand. In a real model -- host with acquired
                       coordinates, link placed by shared coordinates --
                       every placement landed far from where it belonged,
                       including for a site that already had a correct
                       manual placement. The move/rotate was verified and
                       matched, so the computed target itself was wrong.
                       All of that maths is gone. RevitLinkInstance.Create
                       has an ImportPlacement overload that places by
                       shared coordinates, so the whole computation was
                       never needed.
                       Also: sites already placed are skipped rather than
                       duplicated, and the grid now shows Revit's raw
                       stored numbers instead of a derived transform.
- [11.09.2026] v2.0 -- Removed PublishCoordinates, which overwrote the
                       named ProjectLocation inside the linked file.
- [01.07.2026] v1.1 -- Safe cancel.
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
from oa_utils import iter_with_progress
from bainona.links import LoggingFailuresPreprocessor, link_doc_for_type

from plac_window import OA_PlaceLinkAllCoordsWindow

# Imported defensively: the overload that does the real work. If this name is
# missing on some Revit version the tool must say so plainly rather than fail
# at load time with an unhelpable stack trace.
try:
    from Autodesk.Revit.DB import ImportPlacement
except ImportError:
    ImportPlacement = None

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

SITE_MARKER = ' : location '


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def extract_site_name(instance_display_name):
    """
    Bare site name out of a link instance's display name.

    Revit formats these as '<file.rvt> : <id> : location <SiteName>'. A link
    that is not placed by shared coordinates has no marker, so the full name
    comes back and simply will not match any site.
    """
    if SITE_MARKER in instance_display_name:
        return instance_display_name.split(SITE_MARKER)[-1].strip()
    return instance_display_name


def sites_already_placed(link_type_id):
    """{site name: instance} for every existing placement of this link."""
    placed = {}
    for inst in FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements():
        if inst.GetTypeId() != link_type_id:
            continue
        try:
            full_name = Element.Name.GetValue(inst) or ''
        except Exception:
            continue
        if SITE_MARKER in full_name:
            placed[extract_site_name(full_name)] = inst
    return placed


def find_location_by_name(linked_doc, site_name):
    for proj_loc in linked_doc.ProjectLocations:
        try:
            if (proj_loc.Name or '') == site_name:
                return proj_loc
        except Exception:
            continue
    return None


# =============================================================================
# STEP 3 -- PLACE
# =============================================================================

def place_at_sites(link_type_id, linked_doc, site_names, already_placed):
    """
    One placement per requested site, made by Revit itself.

    For each site: point the linked document at it, then create an instance
    with ImportPlacement.Shared -- the same path as linking by shared
    coordinates by hand. The linked document's original active site is put
    back in the finally block; no site definition is touched either way.

    Returns (created, skipped, completed).
    """
    created = []
    skipped = []
    processed = 0
    targets = list(site_names)

    original_location = linked_doc.ActiveProjectLocation
    original_name = original_location.Name if original_location else '(none)'
    output.print_md(
        '&nbsp;&nbsp;&nbsp;[INFO] Linked document active site on entry: "{0}"'.format(original_name)
    )

    try:
        for site_name in iter_with_progress(targets, 'Placing link instances'):
            processed += 1

            if site_name in already_placed:
                skipped.append(site_name)
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[SKIP] "{0}" already has a placement -- left alone.'.format(site_name)
                )
                continue

            proj_loc = find_location_by_name(linked_doc, site_name)
            if proj_loc is None:
                raise Exception('Site "{0}" was not found in the linked document.'.format(site_name))

            try:
                linked_doc.ActiveProjectLocation = proj_loc
            except Exception as ex:
                raise Exception(
                    'Could not point the linked document at site "{0}": {1}\n\n'
                    'Revit places a link by shared coordinates using the linked '
                    'document\'s ACTIVE site, so this step is what selects the '
                    'position. Nothing was placed.'.format(site_name, str(ex))
                )

            inst = RevitLinkInstance.Create(doc, link_type_id, ImportPlacement.Shared)
            inst.Pinned = True
            created.append((inst.Id, site_name))

            landed = extract_site_name(Element.Name.GetValue(inst) or '')
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] Placed at "{0}" (Revit reports: "{1}")'.format(
                    site_name, landed)
            )
            if landed != site_name:
                raise Exception(
                    'Placed instance reports site "{0}" but "{1}" was requested. '
                    'Stopping rather than leaving it somewhere unexpected.'.format(
                        landed, site_name)
                )
    finally:
        try:
            if original_location is not None:
                linked_doc.ActiveProjectLocation = original_location
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[INFO] Linked document active site restored to "{0}".'.format(original_name)
                )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not restore the linked document\'s '
                'active site to "{0}": {1}'.format(original_name, str(ex))
            )

    return created, skipped, (processed == len(targets))


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Place Link at All Shared Coordinates')

    if ImportPlacement is None:
        msg = ('This Revit version does not expose ImportPlacement, which is what '
               'lets Revit place a link by shared coordinates. Cannot continue.')
        output.print_md('**[ERROR]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    output.print_md('**[1] Launching UI...**')
    try:
        ui_window = OA_PlaceLinkAllCoordsWindow(doc)
        ui_window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] UI Failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    if not ui_window.result_params:
        output.print_md('**[SKIP] User cancelled.**')
        return

    link_type_id = ui_window.result_params['link_type_id']
    site_names   = ui_window.result_params['site_names']

    link_type = doc.GetElement(link_type_id)
    if link_type is None:
        msg = 'Link type not found (id={0}). It may be unloaded.'.format(link_type_id)
        output.print_md('**[ERROR] [2]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    link_name = Element.Name.GetValue(link_type)
    output.print_md('**[2] Target link:** {0}'.format(link_name))
    output.print_md('**[2] Sites selected:** {0}'.format(', '.join(site_names)))

    linked_doc = link_doc_for_type(doc, link_type_id)
    if linked_doc is None:
        msg = ('Could not reach the linked document. Reload the link via '
               'Manage → Manage Links and try again.')
        output.print_md('**[ERROR] [3]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    already_placed = sites_already_placed(link_type_id)
    output.print_md(
        '**[3]** {0} site(s) already carry a placement: {1}'.format(
            len(already_placed), ', '.join(sorted(already_placed)) or '(none)')
    )

    # -------------------------------------------------------------------------
    # [4] ONE TRANSACTION on the host.
    #
    # Revit computes every placement. Nothing here derives a transform, and
    # nothing writes a site definition into the linked file.
    # -------------------------------------------------------------------------
    output.print_md('**[4] Placing...**')
    t = Transaction(doc, 'Place Link at All Shared Coordinates: {0}'.format(link_name))
    preprocessor = LoggingFailuresPreprocessor(output)
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(preprocessor)
    t.SetFailureHandlingOptions(fho)

    created, skipped = [], []
    try:
        t.Start()
        created, skipped, completed = place_at_sites(
            link_type_id, linked_doc, site_names, already_placed)
        if not completed:
            t.RollBack()
            output.print_md('**[SKIP] Cancelled -- nothing was placed.**')
            TaskDialog.Show('Link to All Sites', 'Cancelled. Nothing was placed.')
            return
        t.Commit()
        output.print_md('**[4] Committed -- {0} placement(s).**'.format(len(created)))
    except Exception:
        if t.HasStarted():
            t.RollBack()
        output.print_md('**[ERROR] Placement failed and was rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(
            'Link to All Sites',
            'Placement failed and was rolled back.\n\n'
            'Nothing was placed and no linked file was modified.\n\n'
            'Check the output panel for the reason.'
        )
        return

    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Placed by Revit | {0} |\n'
        '| [SKIP] Already placed | {1} |'.format(len(created), len(skipped))
    )
    TaskDialog.Show(
        'Link to All Sites -- Done',
        'Link: {0}\n\n'
        '[OK] Placed  : {1}\n'
        '[SKIP] Already placed : {2}\n\n'
        'Revit positioned every placement by shared coordinates.'.format(
            link_name, len(created), len(skipped))
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
