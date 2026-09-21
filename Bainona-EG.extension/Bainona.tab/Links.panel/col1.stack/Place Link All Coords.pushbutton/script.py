# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Link to All Sites'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 3.3
Date    = 15.09.2026

_____________________________________________________________________
Description:

Places a loaded Revit link at ALL of its shared coordinate sites
in a single operation.

The placement transform is not assumed. Several candidate formulas
are computed, and the one that reproduces a link ALREADY placed
correctly by shared coordinates is the one used for every other site.
If none reproduces it, the tool refuses to place anything.

_____________________________________________________________________
How-To:

1. Link the model once, by shared coordinates, at any of its sites.
   This placement is the reference the tool checks itself against.
2. Click the button and pick that link.
3. Tick the sites you want it repeated at.
4. Click "Place at All Sites".

Sites that already carry a placement are left alone, so re-running
does not create duplicates.

_____________________________________________________________________
Notes:

- The link must be LOADED for site detection to work.
- WITHOUT a reference placement the tool refuses to run. It cannot
  tell a correct placement from a wrong one otherwise, and it will
  not place blind.
- Every placement is read back and checked; a mismatch rolls the
  whole run back.
- The linked file is only ever READ.
- Placed instances read "<Not Shared>" in Properties. Revit's API cannot
  set that association -- see the note in STEP 2. The geometry is correct;
  only the label is missing. Assign it by hand in Properties if the site
  name matters downstream.

_____________________________________________________________________
Last Updates:
- [15.09.2026] v3.3 -- Print, as the first line of every run, which version this is
                       and WHICH FILE Revit loaded it from. Nothing else reports
                       that. pyRevit can be pointed at more than one extension
                       folder -- a local clone, the office server copy -- and the
                       ribbon tooltip is a cached string that survives a Reload
                       and a full restart, so it proves nothing either way. This
                       has now cost real time twice: once when a run believed to
                       be patched was still v1.1 and wrote PublishCoordinates
                       into a live apartment file, and once chasing a tooltip
                       that read 3.1 after a correct pull.
- [15.09.2026] v3.2 -- Re-runs no longer duplicate their own placements, and
                       the shared-site association is probed rather than assumed.
                       Instances placed here get no shared site, so Revit does
                       not add " : location <Site>" to their name -- which is
                       what v3.1 matched on to detect an existing placement.
                       A second run therefore placed every site again. Each
                       placement now also carries "OA_LINK_SITE|<site>" in its
                       Comments, and detection reads both.
                       Adds a read-only probe that prints every "site"/"shared"
                       parameter Revit exposes on a link instance, for the
                       reference placement and for each new one, next to the
                       ProjectLocation ids of both documents. Nothing is
                       written from it -- it exists to settle with evidence
                       whether the association can be set at all.
- [15.09.2026] v3.1 -- Select the placement formula instead of assuming it.
                       v3.0 tried to let Revit place each link by pointing the
                       linked document at the wanted site and calling
                       RevitLinkInstance.Create with ImportPlacement.Shared.
                       Revit refuses: setting ActiveProjectLocation on a LINKED
                       document raises "Attempt to modify the model outside of
                       transaction", and a transaction cannot be opened on a
                       linked document at all. So there is no API route to a
                       NAMED site, and the transform has to be computed.
                       Rather than guess the API's conventions a third time,
                       four candidate formulas are computed and checked against
                       a link already placed correctly by shared coordinates.
                       The one that reproduces it wins; if none does, nothing
                       is placed and every candidate's error is printed.
- [15.09.2026] v3.0 -- Tried ImportPlacement.Shared. See above.
- [11.09.2026] v2.0 -- Removed PublishCoordinates, which overwrote the named
                       ProjectLocation inside the linked file.
- [01.07.2026] v1.1 -- Safe cancel.
- [30.04.2026] v1.0 -- Initial release

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import math
import os
import traceback

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Element,
    FilteredElementCollector,
    RevitLinkInstance,
    StorageType,
    Transaction,
    Transform,
    XYZ,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import iter_with_progress
from bainona.links import (
    LoggingFailuresPreprocessor,
    apply_transform,
    link_doc_for_type,
    project_location_transform,
    transform_angle_degrees,
    verify_placement,
)

from plac_window import OA_PlaceLinkAllCoordsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

SITE_MARKER = ' : location '

# -----------------------------------------------------------------------------
# Which file Revit actually ran
# -----------------------------------------------------------------------------
#
# Nothing else reports this. pyRevit can be pointed at more than one extension
# folder -- a local clone, the office server copy on \\10.10.10.100 -- and the
# ribbon tooltip is a cached string that survives both a Reload and a full
# restart, so it cannot tell you which code is loaded. Getting that wrong is not
# cosmetic: a run believed to be patched was still v1.1 and wrote
# PublishCoordinates into a live apartment file. Two lines of output make it
# impossible to miss again.

# __file__ = .../Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py
# 4 levels up  ->  Bainona-EG.extension/      (same walk as About Bainona)
_VERSION_FILE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'VERSION.md')
)


def _tool_version():
    """The 'Version = X.Y' value out of this module's own __doc__.

    Read from the docstring rather than a separate constant so the banner can
    never disagree with the tooltip -- they are the same string.
    """
    try:
        for line in (__doc__ or '').splitlines():
            if line.strip().startswith('Version'):
                return line.split('=', 1)[1].strip()
    except Exception:
        pass
    return '(unknown)'


def _extension_version():
    try:
        with open(_VERSION_FILE, 'r') as handle:
            return handle.read().strip() or '(unknown)'
    except Exception:
        return '(unknown)'


def print_run_banner():
    """First thing every run prints: what is executing, and from where.

    Never raises -- a diagnostic must not be the reason a tool fails to start.
    """
    try:
        script_path = os.path.abspath(__file__)
    except Exception:
        script_path = '(unknown)'

    output.print_md(
        '**Link to All Sites v{0}**  |  extension {1}'.format(
            _tool_version(), _extension_version())
    )
    output.print_md('`Running from: {0}`'.format(script_path))


# Written into each placement's Comments. Revit only appends SITE_MARKER to an
# instance's name when that instance is associated with a shared site, and the
# API cannot make that association -- so without a marker of our own, this tool
# cannot recognise its own output and a re-run duplicates every placement.
COMMENT_MARKER = 'OA_LINK_SITE|'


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


def instance_comment(inst):
    """The Comments parameter of a link instance, or '' if unreadable."""
    try:
        param = inst.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if param is not None:
            return param.AsString() or ''
    except Exception:
        pass
    return ''


def sites_already_placed(link_type_id):
    """
    {site name: instance} for every existing placement of this link.

    Two sources, because they cover different placements:
      - Revit's own ' : location <Site>' suffix, present only on instances that
        carry a real shared-site association -- i.e. the ones a person placed
        through the UI.
      - our COMMENT_MARKER, on the ones this tool placed. The API cannot make
        the association, so those instances never get the suffix and would
        otherwise be invisible here -- and placed all over again on a re-run.
    """
    placed = {}
    for inst in FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements():
        if inst.GetTypeId() != link_type_id:
            continue
        try:
            full_name = Element.Name.GetValue(inst) or ''
        except Exception:
            full_name = ''
        if SITE_MARKER in full_name:
            placed[extract_site_name(full_name)] = inst
            continue
        comment = instance_comment(inst)
        if comment.startswith(COMMENT_MARKER):
            name = comment[len(COMMENT_MARKER):].strip()
            if name and name not in placed:
                placed[name] = inst
    return placed


def placements_by_origin(link_type_id):
    """
    Site names keyed off an existing placement's own name suffix only.

    Used to tell a UI placement (a valid reference -- Revit positioned it) from
    one of ours (not a reference: checking our own output against itself proves
    nothing).
    """
    refs = {}
    for inst in FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements():
        if inst.GetTypeId() != link_type_id:
            continue
        try:
            full_name = Element.Name.GetValue(inst) or ''
        except Exception:
            continue
        if SITE_MARKER in full_name:
            refs[extract_site_name(full_name)] = inst
    return refs


# -----------------------------------------------------------------------------
# The shared-site association -- why placements read "<Not Shared>"
# -----------------------------------------------------------------------------
#
# Autodesk's own API guide states it plainly: a shared-coordinates relationship
# cannot be established with a link instance through the API, and the shared
# location of a link instance cannot be accessed from it either. The one API
# call that touches that relationship is Document.PublishCoordinates -- and
# that writes the instance's position INTO the linked file, which is the
# corruption this whole tool was rewritten to undo. It is banned here.
#
# So: geometry correct, label missing. The probe below reports what Revit
# actually exposes on this machine's Revit version rather than trusting that
# claim -- if a writable parameter turns up, this is solvable.

def describe_shared_site(inst, label):
    """Read-only. Print every 'site'/'shared' parameter Revit exposes."""
    output.print_md('&nbsp;&nbsp;&nbsp;**{0}**'.format(label))
    try:
        output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;Name: `{0}`'.format(
            Element.Name.GetValue(inst)))
    except Exception:
        pass

    found = 0
    for param in inst.Parameters:
        try:
            pname = param.Definition.Name or ''
        except Exception:
            continue
        low = pname.lower()
        if 'site' not in low and 'shared' not in low and 'location' not in low:
            continue
        found += 1

        try:
            bip = str(param.Definition.BuiltInParameter)
        except Exception:
            bip = '(not built-in)'
        try:
            storage = param.StorageType
        except Exception:
            storage = None

        raw = '?'
        try:
            if storage == StorageType.ElementId:
                raw = 'ElementId {0}'.format(param.AsElementId().IntegerValue)
            elif storage == StorageType.Integer:
                raw = 'Integer {0}'.format(param.AsInteger())
            elif storage == StorageType.String:
                raw = 'String "{0}"'.format(param.AsString())
            elif storage == StorageType.Double:
                raw = 'Double {0}'.format(param.AsDouble())
        except Exception as ex:
            raw = 'unreadable: {0}'.format(str(ex))

        try:
            shown = param.AsValueString()
        except Exception:
            shown = None

        try:
            readonly = param.IsReadOnly
        except Exception:
            readonly = '?'

        output.print_md(
            '&nbsp;&nbsp;&nbsp;&nbsp;`{0}` -- bip={1}, storage={2}, '
            'readonly={3}, value={4}, shown="{5}"'.format(
                pname, bip, storage, readonly, raw, shown)
        )

    if not found:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;&nbsp;(no parameter whose name mentions '
            'site / shared / location)'
        )


def describe_project_locations(target_doc, label):
    """Read-only. Name and ElementId of every ProjectLocation in a document."""
    try:
        rows = []
        for proj_loc in target_doc.ProjectLocations:
            rows.append('"{0}" = id {1}'.format(
                proj_loc.Name or '(unnamed)', proj_loc.Id.IntegerValue))
    except Exception as ex:
        rows = ['unreadable: {0}'.format(str(ex))]
    output.print_md('&nbsp;&nbsp;&nbsp;{0}: {1}'.format(label, ', '.join(rows)))


def find_location_by_name(linked_doc, site_name):
    for proj_loc in linked_doc.ProjectLocations:
        try:
            if (proj_loc.Name or '') == site_name:
                return proj_loc
        except Exception:
            continue
    return None


# =============================================================================
# STEP 3 -- CANDIDATE PLACEMENT FORMULAS
# =============================================================================
#
# A site's placement transform maps link-internal coordinates to host-internal
# coordinates. Deriving it means combining the host's project location with the
# site's, and the API offers more than one plausible way to do that -- which is
# exactly where v2.0 went wrong and put every link far from where it belonged.
#
# So nothing here is assumed. Each formula is computed, and the one that
# reproduces a link ALREADY placed correctly by shared coordinates is the one
# used for every other site. If none reproduces it, the tool refuses.

def _rotate_by_host(p_host, v):
    """R_host . v  --  the host basis applied as a rotation."""
    return (p_host.BasisX.Multiply(v.X)
            + p_host.BasisY.Multiply(v.Y)
            + p_host.BasisZ.Multiply(v.Z))


def _project_onto_host(p_host, v):
    """R_host^T . v  --  v resolved into the host basis."""
    return XYZ(v.DotProduct(p_host.BasisX),
               v.DotProduct(p_host.BasisY),
               v.DotProduct(p_host.BasisZ))


def _explicit(p_host, p_site, rotate):
    """Built from XYZ arithmetic only -- no Multiply, no Inverse, so there is
    no operand-order or inversion convention left to get backwards."""
    t = Transform.Identity
    t.Origin = rotate(p_host, p_site.Origin - p_host.Origin)
    t.BasisX = rotate(p_host, p_site.BasisX)
    t.BasisY = rotate(p_host, p_site.BasisY)
    t.BasisZ = rotate(p_host, p_site.BasisZ)
    return t


FORMULAS = [
    ('explicit R_host^T (no Multiply/Inverse)',
     lambda h, x: _explicit(h, x, _project_onto_host)),
    ('explicit R_host',
     lambda h, x: _explicit(h, x, _rotate_by_host)),
    ('P_host.Inverse.Multiply(P_site)',
     lambda h, x: h.Inverse.Multiply(x)),
    ('P_site.Multiply(P_host.Inverse)',
     lambda h, x: x.Multiply(h.Inverse)),
]


def choose_formula(p_host, ref_site_name, p_ref_site, ref_instance,
                   origin_tol=1e-4, angle_tol_deg=1e-4):
    """
    Returns (label, fn) for the formula that reproduces ref_instance, or raises.

    ref_instance was placed by Revit itself, by shared coordinates, at
    ref_site_name -- so its transform is the correct answer for that site and
    settles which formula is right without any guessing.
    """
    actual = ref_instance.GetTotalTransform()
    output.print_md(
        '&nbsp;&nbsp;&nbsp;[INFO] Reference placement: "{0}" at '
        'X={1:.3f} Y={2:.3f} Z={3:.3f}, angle {4:.3f} deg'.format(
            ref_site_name, actual.Origin.X, actual.Origin.Y, actual.Origin.Z,
            transform_angle_degrees(actual))
    )

    best = None
    for label, fn in FORMULAS:
        try:
            candidate = fn(p_host, p_ref_site)
            d_origin = candidate.Origin.DistanceTo(actual.Origin)
            d_angle = math.degrees(candidate.BasisX.AngleTo(actual.BasisX))
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;&nbsp;[ ] {0} -- failed: {1}'.format(label, str(ex))
            )
            continue

        fits = (d_origin <= origin_tol and d_angle <= angle_tol_deg)
        output.print_md(
            '&nbsp;&nbsp;&nbsp;&nbsp;[{0}] {1} -- off by {2:.4f} ft, {3:.4f} deg'.format(
                'MATCH' if fits else '    ', label, d_origin, d_angle)
        )
        if fits and best is None:
            best = (label, fn)

    if best is None:
        raise Exception(
            'None of the {0} placement formulas reproduces the link already placed '
            'at "{1}". Refusing to place anything rather than guess -- the deltas '
            'above show how far each one is.'.format(len(FORMULAS), ref_site_name)
        )

    output.print_md('&nbsp;&nbsp;&nbsp;[OK] Using: **{0}**'.format(best[0]))
    return best


# =============================================================================
# STEP 4 -- PLACE
# =============================================================================

def place_at_sites(link_type_id, targets):
    """
    One instance per (site_name, transform) in targets.

    Every placement is read back and compared against its target; a mismatch
    aborts the run so a bad placement can never be committed.

    Returns (created, completed).
    """
    created = []
    processed = 0
    target_list = list(targets)

    for site_name, target in iter_with_progress(target_list, 'Placing link instances'):
        processed += 1
        inst = RevitLinkInstance.Create(doc, link_type_id)
        apply_transform(doc, inst, target, site_name)

        ok, d_origin, d_angle = verify_placement(inst, target)
        if not ok:
            raise Exception(
                'Placement check failed for "{0}": off by {1:.6f} ft and '
                '{2:.6f} deg.'.format(site_name, d_origin, d_angle)
            )

        # Stamp the site name on the instance. Revit will not do it -- the
        # API cannot associate an instance with a shared site -- and without
        # it the next run cannot see this placement and duplicates it.
        try:
            param = inst.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if param is not None and not param.IsReadOnly:
                param.Set(COMMENT_MARKER + site_name)
            else:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] Could not stamp Comments on "{0}" -- '
                    'a re-run may place it again.'.format(site_name)
                )
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not stamp Comments on "{0}": {1}'.format(
                    site_name, str(ex))
            )

        inst.Pinned = True
        created.append((inst.Id, site_name))
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[OK] Placed at "{0}" -- verified '
            '(X={1:.3f} Y={2:.3f} Z={3:.3f})'.format(
                site_name, target.Origin.X, target.Origin.Y, target.Origin.Z)
        )

    return created, (processed == len(target_list))


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():
    output.print_md('## Place Link at All Shared Coordinates')
    print_run_banner()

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
               'Manage \u2192 Manage Links and try again.')
        output.print_md('**[ERROR] [3]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    # [3] Read the host and the sites. Pure reads.
    try:
        p_host = project_location_transform(doc.ActiveProjectLocation)
    except Exception as ex:
        msg = 'Could not read this model\'s project location: {0}'.format(str(ex))
        output.print_md('**[ERROR] [3]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    site_positions = {}
    for proj_loc in linked_doc.ProjectLocations:
        try:
            name = proj_loc.Name or '(unnamed)'
            site_positions[name] = project_location_transform(proj_loc)
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Site "{0}" could not be read: {1}'.format(
                    name, str(ex))
            )

    # [4] The link already placed by shared coordinates is the answer key.
    #     Only a UI placement counts -- one of our own would just be this
    #     tool's output checked against itself.
    already_placed = sites_already_placed(link_type_id)
    ui_placed = placements_by_origin(link_type_id)
    reference = None
    for name, inst in ui_placed.items():
        if name in site_positions:
            reference = (name, site_positions[name], inst)
            break

    output.print_md(
        '**[4]** {0} site(s) already carry a placement: {1}'.format(
            len(already_placed), ', '.join(sorted(already_placed)) or '(none)')
    )

    if reference is None:
        msg = ('No reference placement found.\n\n'
               'Link this model once by shared coordinates at any of its sites '
               'first. That placement is what this tool checks itself against; '
               'without it, it cannot tell a correct placement from a wrong one, '
               'and it will not place blind.')
        output.print_md('**[ERROR] [4]** ' + msg.replace('\n', ' '))
        TaskDialog.Show('Link to All Sites', msg)
        return

    output.print_md('**[5] Shared-site probe (read-only)...**')
    describe_project_locations(doc, 'Host ProjectLocations')
    describe_project_locations(linked_doc, 'Linked ProjectLocations')
    describe_shared_site(
        reference[2],
        'Reference instance -- placed through the UI at "{0}", so it DOES '
        'carry a shared site'.format(reference[0])
    )

    output.print_md('**[6] Choosing the placement formula...**')
    try:
        formula_label, formula = choose_formula(p_host, reference[0], reference[1], reference[2])
    except Exception as ex:
        output.print_md('**[ERROR] [6]** {0}'.format(str(ex)))
        TaskDialog.Show(
            'Link to All Sites',
            'Could not work out the correct placement formula.\n\n'
            'Nothing was placed. The output panel lists how far each candidate '
            'was from the link already placed at "{0}".'.format(reference[0])
        )
        return

    # [7] Build the targets, skipping sites that already carry a placement.
    targets, skipped = [], []
    for name in site_names:
        if name in already_placed:
            skipped.append(name)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[SKIP] "{0}" already has a placement -- left alone.'.format(name)
            )
            continue
        if name not in site_positions:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] "{0}" could not be read -- skipped.'.format(name)
            )
            continue
        targets.append((name, formula(p_host, site_positions[name])))

    if not targets:
        msg = 'Nothing to place -- every selected site already has a placement.'
        output.print_md('**[SKIP] [7]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    output.print_md('**[7] Targets:**')
    for name, tr in targets:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;{0} -- X={1:.3f} Y={2:.3f} Z={3:.3f} angle={4:.3f} deg'.format(
                name, tr.Origin.X, tr.Origin.Y, tr.Origin.Z, transform_angle_degrees(tr))
        )

    # -------------------------------------------------------------------------
    # [8] ONE TRANSACTION on the host. Nothing writes to the linked file.
    # -------------------------------------------------------------------------
    output.print_md('**[8] Placing...**')
    t = Transaction(doc, 'Place Link at All Shared Coordinates: {0}'.format(link_name))
    preprocessor = LoggingFailuresPreprocessor(output)
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(preprocessor)
    t.SetFailureHandlingOptions(fho)

    created = []
    try:
        t.Start()
        created, completed = place_at_sites(link_type_id, targets)
        if not completed:
            t.RollBack()
            output.print_md('**[SKIP] Cancelled -- nothing was placed.**')
            TaskDialog.Show('Link to All Sites', 'Cancelled. Nothing was placed.')
            return
        t.Commit()
        output.print_md('**[8] Committed -- {0} placement(s).**'.format(len(created)))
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

    if created:
        output.print_md('**[9] Shared-site probe on what was just placed...**')
        for inst_id, site_name in created:
            new_inst = doc.GetElement(inst_id)
            if new_inst is not None:
                describe_shared_site(
                    new_inst,
                    'Placed by this tool, meant for "{0}"'.format(site_name)
                )

    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Placed and verified | {0} |\n'
        '| [SKIP] Already placed | {1} |'.format(len(created), len(skipped))
    )
    TaskDialog.Show(
        'Link to All Sites -- Done',
        'Link: {0}\n\n'
        '[OK] Placed  : {1}\n'
        '[SKIP] Already placed : {2}\n\n'
        'Formula: {3}\n\n'
        'Checked against the link already placed at "{4}".\n\n'
        'Shared Site reads "<Not Shared>" on the new instances. The Revit API '
        'cannot set it -- only the geometry can be placed, and it was placed '
        'and verified. Assign it by hand in Properties if you need the label.'.format(
            link_name, len(created), len(skipped), formula_label, reference[0])
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
