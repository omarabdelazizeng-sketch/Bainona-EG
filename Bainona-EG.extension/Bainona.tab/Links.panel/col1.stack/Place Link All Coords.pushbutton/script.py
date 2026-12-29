# -*- coding: utf-8 -*-
# Place Link at All Shared Coordinates
# Author: Omar Abdelaziz

__title__  = 'Link to All Sites'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2.1.0
Date    = 27.11.2026

_____________________________________________________________________
Description:

Places a loaded Revit link at ALL of its shared coordinate sites
in a single operation. Two methods:

- Revit site dialog (default): Revit places every copy and names it
  after its site, exactly as when you link "Auto - By Shared
  Coordinates" and pick the site. The tool answers Revit's
  "Location and Site" dialog for you: it selects the site and presses
  OK -- never Duplicate / Rename / Delete. Mirrored sites come out
  mirrored. Nothing is written to the linked file.
- Computed (fallback): the position is derived from the site and the
  copy moved there. Much faster, but copies read "<Not Shared>".
  Several candidate formulas are computed and the one that reproduces
  a link ALREADY placed by shared coordinates is used; if none does,
  nothing is placed. Mirrored sites are now mirrored too.

_____________________________________________________________________
How-To:

1. Click the button and pick the link.
2. Tick the sites you want it at.
3. Pick the method (Revit site dialog is selected by default).
4. Click "Place at All Sites". With the site dialog method the
   "Location and Site" dialog flashes once per copy -- do not touch it.

Sites that already carry a placement are left alone, so re-running
does not create duplicates.

_____________________________________________________________________
Notes:

- The link must be LOADED for site detection to work.
- Site dialog method: needs Revit in English (the dialog is matched
  by its texts); about 1-4 s per copy, slower for a link with many
  copies already placed (Revit fills the dialog slower).
- Computed method: WITHOUT a reference placement (one copy linked by
  shared coordinates) it refuses to run rather than place blind.
- Either way every placement is read back and checked against the
  site's position (handedness included); a mismatch rolls the whole
  run back. The site dialog method also compares the linked file's
  sites before and after.
- The linked file is only ever READ. Never use "Record current
  position as" or "Publish" in the Shared Site dialog by hand: those
  write into the linked file (see CLAUDE.md, Shared Coordinates).

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [27.11.2026] 1.2.1.0 -- FIX. (1) Progress shown in the output window instead of
  pyRevit's title-bar bar, which froze at "0 of N" / "Cancelling..." and never
  closed while Revit's site dialog opened and closed once per copy. (2) Computed
  (fallback) places MIRRORED sites (mirror, then align) instead of failing the
  whole run; formula check compares handedness. Confirmed by agent-runtime tests
  of the button code in Revit 2024.2, accepted by the owner: site dialog 10/10
  (5 mirrored) with progress 0..10 in the output window; fallback 7/7 with a
  normal reference (4 mirrored) and 7/7 with a mirrored reference (3 mirrored).
- [27.11.2026] 1.2.0.0 -- FEATURE. New default method "Revit site dialog": Revit
  places and NAMES every copy (no more <Not Shared>), mirrored sites included; the
  tool answers the Location and Site dialog (site + OK only) and checks every copy.
  Confirmed in Revit 2024.2 from the button: 94 copies of one apartment (47
  mirrored) placed, named and verified in one run.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on the window (logo header, no
  hard-coded colours). Wording only: the Not Shared advice now says "Move instance to"
  and warns never to use "Record current position as" (that publishes into the linked
  file); the window info text no longer claims Revit places the link; "nothing to
  place" and the summary now count sites that could not be read.
- [15.09.2026] 1.1.0.0 -- FEATURE (was v3.3). Prints the tool version, the extension version and the
                          FILE Revit loaded the script from at the start of every run (the ribbon
                          tooltip is a cached string).
- [15.09.2026] 1.0.4.0 -- FIX (was v3.2). Re-runs no longer duplicate placements
                          (OA_LINK_SITE|<site> is written to Comments and detection reads both that
                          and the instance name), plus a read-only probe of every site / shared
                          parameter.
- [15.09.2026] 1.0.3.0 -- FIX (was v3.1). The formula is selected from four candidates against a
                          link already placed through the UI; if none matches nothing is placed and
                          every error is printed. Confirmed in Revit (0.0000 ft / 0.0000 deg).
- [15.09.2026] b+1 -- FAILED ATTEMPT (was v3.0). Tried ImportPlacement.Shared after pointing the
                          linked document at the wanted site. Revit refuses: ActiveProjectLocation
                          on a linked document needs a transaction, which cannot be opened.
- [11.09.2026] 1.0.2.0 -- FIX (was v2.0). Removed PublishCoordinates, which overwrote the named
                          ProjectLocation inside the linked file (not undoable from the host,
                          inherited by every project linking it), and a sign error in the rotation /
                          translation maths. Positions are now derived by probing GetProjectPosition
                          at four points, each placement is read back and verified, and warnings are
                          logged instead of deleting. A correctness fix, not a feature.
- [01.07.2026] 1.0.1.0 -- FIX (was v1.1). Safe cancel.
- [30.04.2026] 1.0.0.0 -- Initial release (was v1.0). Places a loaded link once at each of its
                          shared coordinate sites.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int
from bainona.transactions import commit, safe_rollback
import math
import os
import time
import traceback

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Element,
    FilteredElementCollector,
    ImportPlacement,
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
    is_reflected,
    link_doc_for_type,
    project_location_transform,
    site_transforms,
    transform_angle_degrees,
    verify_placement,
)

from plac_window import OA_PlaceLinkAllCoordsWindow
from plac_site_dialog import SiteDialogDriver, file_labels_for, is_english_revit

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

SITE_MARKER = ' : location '

# -----------------------------------------------------------------------------
# Which file Revit actually ran
# -----------------------------------------------------------------------------
#
# Nothing else reports this. pyRevit can be pointed at more than one extension
# folder -- a local clone, the office server copy -- and the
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
                raw = 'ElementId {0}'.format(id_int(param.AsElementId()))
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
                proj_loc.Name or '(unnamed)', id_int(proj_loc.Id)))
    except Exception as ex:
        rows = ['unreadable: {0}'.format(str(ex))]
    output.print_md('&nbsp;&nbsp;&nbsp;{0}: {1}'.format(label, ', '.join(rows)))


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

        # Handedness too: a mirrored reference matched by an unmirrored candidate
        # (or the reverse) lines up BasisX and still puts every copy the wrong way round.
        same_hand = (is_reflected(candidate) == is_reflected(actual))
        fits = (d_origin <= origin_tol and d_angle <= angle_tol_deg and same_hand)
        output.print_md(
            '&nbsp;&nbsp;&nbsp;&nbsp;[{0}] {1} -- off by {2:.4f} ft, {3:.4f} deg{4}'.format(
                'MATCH' if fits else '    ', label, d_origin, d_angle,
                '' if same_hand else ', mirrored the other way')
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

def place_at_sites(link_type_id, targets, success_messages):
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
        # Mirrored sites are real: a handed unit (B = A mirrored) is published as a
        # mirrored site, and Revit's own placement reproduces the mirror. Mirror
        # first, then align; verify_placement compares handedness.
        apply_transform(doc, inst, target, site_name, allow_mirror=True)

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
        success_messages.append(
            '&nbsp;&nbsp;&nbsp;[OK] Placed at "{0}" -- verified '
            '(X={1:.3f} Y={2:.3f} Z={3:.3f})'.format(
                site_name, target.Origin.X, target.Origin.Y, target.Origin.Z)
        )

    return created, (processed == len(target_list))


# =============================================================================
# STEP 4b -- PLACE THROUGH REVIT'S OWN SITE DIALOG (default method)
# =============================================================================
#
# Revit places each copy and associates it with its site, exactly as when a
# person links "Auto - By Shared Coordinates" and picks the site. Nothing is
# written to the linked file. See plac_site_dialog.py for how the dialog is
# answered and what is checked before OK is pressed.
#
# Our own arithmetic is still the safety net: every copy must carry Revit's
# ' : location <site>' suffix AND sit where site_transforms says that site is,
# handedness included. The link's sites are compared before and after.

def _site_snapshot(linked_doc):
    """{site name: rounded transform} -- to prove the linked file was not touched."""
    snap = {}
    for proj_loc in linked_doc.ProjectLocations:
        try:
            t = project_location_transform(proj_loc)
            snap[proj_loc.Name] = tuple(round(v, 6) for v in (
                t.Origin.X, t.Origin.Y, t.Origin.Z,
                t.BasisX.X, t.BasisX.Y, t.BasisY.X, t.BasisY.Y))
        except Exception as ex:
            snap[proj_loc.Name] = 'unreadable: {0}'.format(ex)
    return snap


def place_by_site_dialog(link_type_id, link_name, linked_doc, site_names,
                         already_placed):
    """The whole dialog-method run. Returns nothing; reports as it goes."""
    app = __revit__.Application  # noqa: F821
    if not is_english_revit(app):
        msg = ('The Revit site dialog method needs Revit in English (this one is {0}): '
               'the dialog is recognised by its English texts.\n\n'
               'Run the tool again and choose "Computed (fallback)".'.format(app.Language))
        output.print_md('**[STOP]** ' + msg.replace('\n', ' '))
        TaskDialog.Show('Link to All Sites', msg)
        return

    expected = dict(site_transforms(doc, linked_doc)[0])
    todo, skipped, unreadable = [], [], []
    for name in site_names:
        if name in already_placed:
            skipped.append(name)
        elif name not in expected:
            unreadable.append(name)
        else:
            todo.append(name)
    for name in skipped:
        output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] "{0}" already has a placement -- left alone.'.format(name))
    for name in unreadable:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] "{0}" could not be read -- skipped.'.format(name))
    if not todo:
        msg = 'Nothing to place -- {0} already placed, {1} unreadable.'.format(
            len(skipped), len(unreadable))
        output.print_md('**[SKIP]** ' + msg)
        TaskDialog.Show('Link to All Sites', msg)
        return

    mirrored = [n for n in todo if is_reflected(expected[n])]
    output.print_md('**[5] Method: Revit site dialog** -- {0} site(s) to place{1}.'.format(
        len(todo), ', {0} of them mirrored'.format(len(mirrored)) if mirrored else ''))
    output.print_md('&nbsp;&nbsp;&nbsp;The "Location and Site" dialog will flash once per '
                    'copy. Do not click it.')

    labels = file_labels_for(linked_doc, link_name)
    all_sites = [pl.Name.strip() for pl in linked_doc.ProjectLocations]
    before = _site_snapshot(linked_doc)

    t = Transaction(doc, 'Link to All Sites (site dialog): {0}'.format(link_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(LoggingFailuresPreprocessor(output))
    t.SetFailureHandlingOptions(fho)

    driver = SiteDialogDriver()
    created = []
    t0 = time.time()
    try:
        t.Start()
        # Progress goes in the output window, NOT pyRevit's title-bar progress bar:
        # Revit's modal Location and Site dialog opening and closing once per copy
        # froze that bar at "0 of N", left it showing "Cancelling..." and never
        # closed it (first real run, 94 copies). The output window is separate.
        output.update_progress(0, len(todo))
        for idx, site_name in enumerate(todo):
            driver.arm(labels, all_sites, site_name)
            inst = RevitLinkInstance.Create(doc, link_type_id, ImportPlacement.Shared)
            driver.settle()
            driver.disarm()
            if driver.abort:
                raise Exception('The site dialog was cancelled for "{0}": {1}'.format(
                    site_name, driver.abort))
            got = Element.Name.GetValue(inst) or ''
            if not got.endswith(SITE_MARKER + site_name):
                raise Exception('Revit placed the copy as "{0}", not at site "{1}".'.format(
                    got, site_name))
            ok, d_origin, d_angle = verify_placement(inst, expected[site_name])
            if not ok:
                raise Exception(
                    'Copy at "{0}" is {1:.6f} ft / {2:.6f} deg away from where the '
                    'site says it should be (or mirrored differently).'.format(
                        site_name, d_origin, d_angle))
            inst.Pinned = True
            created.append(site_name)
            output.update_progress(idx + 1, len(todo))

        if len(created) != len(todo):
            raise Exception('Stopped after {0} of {1} copies.'.format(len(created), len(todo)))

        after = _site_snapshot(linked_doc)
        if after != before:
            changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            raise Exception('The linked file\'s shared sites changed during the run ({0}). '
                            'Everything was rolled back.'.format(', '.join(changed)))
        commit(t)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Rolled back -- nothing was placed.** {0}'.format(ex))
        for line in driver.log:
            output.print_md('&nbsp;&nbsp;&nbsp;`{0}`'.format(line))
        TaskDialog.Show(
            'Link to All Sites',
            'Nothing was placed and the linked file was not modified.\n\n{0}\n\n'
            'If this keeps happening, run the tool again with "Computed (fallback)".'.format(ex))
        return
    finally:
        driver.stop()

    secs = time.time() - t0
    for name in created:
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] "{0}" -- placed by Revit, named, verified{1}'.format(
            name, ' (mirrored)' if name in mirrored else ''))
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Action | Count |\n'
        '|---|---|\n'
        '| [OK] Placed by Revit and verified | {0} |\n'
        '| [SKIP] Already placed | {1} |\n'
        '| [WARN] Could not be read | {2} |\n\n'
        '{3:.0f} s ({4:.1f} s per copy). Each copy shows its site name under Shared Site.'.format(
            len(created), len(skipped), len(unreadable), secs, secs / max(1, len(created))))
    TaskDialog.Show(
        'Link to All Sites -- Done',
        'Link: {0}\n\n[OK] Placed : {1}\n[SKIP] Already placed : {2}\n\n'
        'Revit placed every copy and named it after its site; each was checked '
        'against the site\'s position. The linked file was not modified.'.format(
            link_name, len(created), len(skipped)))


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

    if ui_window.result_params.get('method') == 'dialog':
        place_by_site_dialog(link_type_id, link_name, linked_doc, site_names, already_placed)
        return

    output.print_md('**[5] Method: computed (fallback)**')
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
    targets, skipped, unreadable_sites = [], [], []
    for name in site_names:
        if name in already_placed:
            skipped.append(name)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[SKIP] "{0}" already has a placement -- left alone.'.format(name)
            )
            continue
        if name not in site_positions:
            unreadable_sites.append(name)
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] "{0}" could not be read -- skipped.'.format(name)
            )
            continue
        targets.append((name, formula(p_host, site_positions[name])))

    if not targets:
        if unreadable_sites and not skipped:
            msg = 'Nothing to place -- none of the selected sites could be read: {0}.'.format(
                ', '.join(unreadable_sites))
        elif unreadable_sites:
            msg = ('Nothing to place -- {0} selected site(s) already have a placement and '
                   '{1} could not be read: {2}.'.format(
                       len(skipped), len(unreadable_sites), ', '.join(unreadable_sites)))
        else:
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
    success_messages = []
    try:
        t.Start()
        created, completed = place_at_sites(link_type_id, targets, success_messages)
        if not completed:
            safe_rollback(t)
            output.print_md('**[SKIP] Cancelled -- nothing was placed.**')
            TaskDialog.Show('Link to All Sites', 'Cancelled. Nothing was placed.')
            return
        commit(t)
        for message in success_messages:
            output.print_md(message)
        output.print_md('**[8] Committed -- {0} placement(s).**'.format(len(created)))
    except Exception:
        safe_rollback(t)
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
        '| [SKIP] Already placed | {1} |\n'
        '| [WARN] Could not be read | {2} |'.format(len(created), len(skipped), len(unreadable_sites))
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
        'and verified.\n\nIf you need the label: Shared Site in Properties -> '
        '"Move instance to <site>". Do NOT use "Record current position as" -- '
        'that writes this position into the linked file.'.format(
            link_name, len(created), len(skipped), formula_label, reference[0])
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
