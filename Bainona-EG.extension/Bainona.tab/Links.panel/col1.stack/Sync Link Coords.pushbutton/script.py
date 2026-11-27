# -*- coding: utf-8 -*-
# Sync Link Coordinates
# Author: Omar Abdelaziz

__title__  = 'Sync Link Coords'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.3.1.0
Date    = 14.10.2026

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
4. If the Arch link is attached INSIDE a linked project, tick "Show nested
   links (inside linked projects)" above the right combo box.
5. Pick the Arch Link (coordinate source) in the right combo box.
6. Tick the shared-coordinate instances to acquire in the grid. Each row
   shows its Shared Site name, its X / Y / Z / Angle and its shared
   E/W, N/S, Elev. A nested source also shows the Parent Site.
   Right-click the grid (header, a row or the blank space) to show or hide
   columns. Instance Identifier, E/W and N/S start hidden.
7. Click "Sync Coordinates".
8. Answer the "Publish Shared Sites?" prompt (not asked for nested sources).
   A Yes saves a read-only snapshot of the MEP file's sites first, then
   publishes, then prints a before/after comparison.
9. Done -- check the output panel for the full report.

_____________________________________________________________________
Naming Convention (for auto-matching):

  {FLAT-TYPE}-{DISCIPLINE}
  e.g.  2BT3-EL  /  2BT3-ME  /  2BT3-ST
  AR file must end with  -AR

_____________________________________________________________________
Notes:

- The grid shows, per AR placement, the saved Shared Site name and the
  X / Y / Z (ft) / Angle of the instance origin in this model's internal
  coordinates (the same frame for all three -- Z is the instance's
  elevation, not the shared-coordinate Elevation). The site name is read
  from Revit's own " : location <Site>" suffix on the instance name. Many
  instances read "<Not Shared>" there however they were placed (Link to
  All Sites placements do), so the placement is also compared with every
  saved site of the AR file, and the matching site name is shown instead.
  A placement that sits on no saved site stays "<Not Shared>". Hover the
  status line to list the file's saved sites with their shared E/W, N/S,
  Elev and their X / Y / Z / Angle, so a placement can be compared by eye.
  Display only: the sync, and what it may publish, still use the instance
  name.
- E/W, N/S, Elev (ft) is where the link's origin lands in this model's
  shared coordinates. It is always available, for every row, whether or not
  the instance is assigned to a site: a link placed at the right
  coordinates but never assigned still shows the right numbers.
- For a NESTED source each link on the way down is compared with the saved
  sites of the file it places, using that link's own transform inside its
  parent. "Shared Site" is the saved site of the nested file; "Parent Site"
  is the saved site each parent link sits on (host-most first, joined with
  " > "). This does not depend on how the parent is placed, so a nested file
  standing on one of its saved sites reads that name even when its parent
  sits on a different tower.
- Mirrored AR placements ARE copied, mirrored to match. The AR placement
  is the authority: a handed flat type placed left handed gets a left
  handed MEP copy. Each one is read back and its hand verified.
- After placing, the tool OFFERS to publish the shared sites into the MEP
  file so Properties shows the site name instead of "<Not Shared>". That
  is a write to the linked file -- it reaches every project linking it
  and host Undo will not reverse it -- so it always asks first, and it
  only ever overwrites site names that already exist in that file.
  Say No and the geometry is still correct; it just reads "<Not Shared>".
- A NEW MEP file has none of the AR site names, so nothing gets published.
  First open the MEP file itself, run this tool there, pick the AR link on
  the right and click "Copy AR Site Names": it creates the missing NAMES
  in that file (positions do not matter yet). Save it, go back to the
  federated model, reload the MEP link and Sync again -- Publish then
  writes each site's real position.
- MIRRORED placements are published too (pending test): publishing a
  mirrored instance writes a mirrored site, the same as the AR one.
- Publishing keeps a safety net, automatically. After you answer Yes and
  before anything is written, EVERY shared site in the MEP file is saved to
  a read-only CSV in %APPDATA%\\Bainona\\site_snapshots. If that snapshot
  cannot be saved, nothing is published. After the write the file is read
  again, an "after" snapshot is saved, and the output panel shows a
  before/after table that flags any site this run did not publish. To look
  at an old snapshot later, use Link Manager > Site Audit > Compare.
- NESTED LINKS are opt-in and SOURCE ONLY. With the checkbox off the
  window behaves exactly as 1.0.4.0. With it on, the Arch combo also lists
  links attached inside a linked project. Revit loads each of those as
  its own link instance in this model, so they are read from this model's
  own instance list, already in this model's coordinates -- nothing is
  composed or walked through the linked files. The MEP link must still be
  linked directly in this model -- Revit cannot move or create an
  instance of a link that lives inside another linked file.
- Nested sources NEVER publish shared sites. Their position is only as
  good as the placement of the parent project here; a wrong site would be
  written into a file other projects link. Geometry is still placed and
  verified; instances read "<Not Shared>".
- One grid row per nested link instance Revit loaded, so each file is
  listed once with its real count. The Via column names the parent link
  each one sits in; the parent is found by comparing the nested instance
  with the parent file's own link instances.
- A parent link placed more than once in this model (a tower copied in the
  federated file) carries every nested link once per copy, so each one has
  the same position inside the parent file but two or more host instances.
  Those are DUPLICATES: only one placement per position is listed (the one
  sitting on a saved site, else the lowest element id), the combo caption
  says how many duplicates there are, and the status line says how many are
  hidden. Right-click the grid > "Show duplicate placements" lists them
  too, marked [duplicate] and unticked so a sync cannot place them by
  accident. Your other ticks are kept when you toggle it.
- Only attachment links are listed. An unloaded nested link, or an
  overlay, cannot be read; it is reported and surplus deletion is skipped.
- The checkbox caption shows how many nested link files were found. If
  none were, a popup lists what the scan read (how many link instances,
  how many nested, how many matched to a parent) so the cause is visible.

_____________________________________________________________________
TODO:
[FEATURE] - Batch mode for all disciplines in one run

_____________________________________________________________________
Last Updates:
- [27.11.2026] pending test -- MEP copies get the AR site names. New "Copy AR
  Site Names" button (run in the MEP file) creates the missing site names
  there; Publish no longer skips mirrored placements.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them. "pending test" marks a release
not yet confirmed in Revit.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Match existing instances by site, then distance, keeping
  their hand; block syncing a link type to itself.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on the window (logo header,
  no hard-coded colours; Angle / Element ID columns widened for the new font). Docstring of
  publish_shared_sites corrected: PublishCoordinates OVERWRITES the site, it does not bind.
- [16.10.2026] pending test -- FEATURE. Automatic site snapshot around Publish
                          Shared Sites. After the confirm and before the first write, every shared
                          site in the MEP file is saved to a read-only CSV; if that cannot be saved
                          nothing is published. After the write the file is re-read, an "after"
                          snapshot is saved and a before/after table flags every site this run did
                          not publish. The comparison replaces the old advice to run Site Audit by
                          hand. New shared module lib/bainona/site_snapshots.py, so a FULL Revit
                          restart is needed. Not yet run in Revit.
- [13.10.2026] 1.3.1.0 -- FIX (was v2.9). A nested file is listed once per
                          position when its parent link is placed more than once. A tower copied
                          in the federated model gave every apartment in it a second set of
                          placements with the same saved sites; now only one is listed and the
                          rest are counted as duplicates (hidden, or shown unticked from the
                          right-click menu). Window code only -- a pyRevit Reload is enough.
- [13.10.2026] 1.3.0.0 -- FEATURE (was v2.8). Right-click the grid to show or
                          hide columns, like DiRoots. Instance Identifier, E/W (ft) and N/S (ft)
                          are hidden by default; the choice is remembered between sessions
                          (%APPDATA%\\Bainona). Via and Parent Site are listed too but only apply
                          to a nested source. Show all / Reset to default at the bottom of the
                          menu. Window code only -- a pyRevit Reload is enough.
- [14.10.2026] 1.2.1.0 -- FIX (was v2.7). Nested links are read from this
                          model's own link instances. v2.6 walked the linked projects' link
                          instances and composed placements, which also followed federated routes
                          Revit never loads: a file showed up 4-5x its real count (189 instead of
                          42, 450 instead of 100), twice under two names, and many rows could not
                          resolve their site. Now each nested link is the instance Revit loaded:
                          its position is already in this model's coordinates, its documents are
                          the ones Revit holds (no path matching), and the parent link is found by
                          geometry. One entry per file, real counts, every row can name its site.
                          Display and scan only; the sync and publish gates are unchanged.
                          lib/bainona/links.py changed, so a FULL Revit restart is needed.
                          This is the confirmed fix for the Shared Site name that 1.2.0.0 added:
                          three attempts had failed to read it (the name column of v2.4, v2.5 and
                          v2.6), so b stood at 3 and this version resets it.
- [13.10.2026] b+1 -- FAILED ATTEMPT (was v2.6). Reads the coordinates from
                          the links themselves. v2.5 left most nested placements "<Not Shared>"
                          because it compared the COMPOSED placement with the sites as seen from
                          this model, which only matches when every parent is placed by shared
                          coordinates too. Now each hop is compared with the saved sites of the
                          file it places, using its own transform inside its parent ("Shared Site"
                          = the nested file's site, new "Parent Site" column = the parents' sites).
                          New E/W, N/S, Elev columns show the shared position of every link's
                          origin, assigned or not. Display only; the sync and publish gates are
                          unchanged. lib/bainona/links.py changed (NestedPlacement.hops), so a FULL
                          Revit restart is needed. Reported: some links right, some wrong, some with
                          an absurd number of placements.
- [13.10.2026] b+1 -- FAILED ATTEMPT (was v2.5). Shared Site now works for
                          placements Revit reports as "<Not Shared>": each placement is matched
                          against the saved sites of the AR file (transform equality, ~3 mm /
                          0.006 deg) and shows the site it sits on. The status line says how many
                          placements matched and its hover lists the file's saved sites. Display
                          only; read-only; window code only, so a pyRevit Reload is enough.
                          Reported: only some of the names became readable.
- [12.10.2026] 1.2.0.0 -- FEATURE (was v2.4). Grid now shows the Z coordinate
                          and the saved Shared Site name. Z (ft) sits beside X / Y (instance
                          origin, model-internal). "Shared Site" is its own column, parsed from the
                          instance name; the old combined "Instance Identifier / Shared Site"
                          column is now just "Instance Identifier". Display only -- the sync itself
                          is unchanged (Z was already copied, because the whole transform is).
                          Window code only, so a pyRevit Reload is enough. The Z column was
                          confirmed working; the Shared Site name could not be read on a real
                          model (counted as the first of the failed attempts above).
- [07.10.2026] 1.1.0.0 -- FEATURE (was v2.3 and its fix). Optional NESTED link
                          sources. The Arch combo could not see an AR link attached inside a linked
                          project: the host collector never returns nested instances (they live in
                          the parent link's document) and the window filtered nested link types
                          out. New checkbox lists them; positions are read through the parent link
                          (read-only) and composed into host coordinates. Source only -- the MEP
                          target stays top-level. Publishing shared sites is disabled for nested
                          sources. X / Y / Angle columns added so a position can be checked before
                          syncing. Needs a full Revit restart (lib/bainona/links.py changed).
                          The first build showed nothing on a real model (one failed attempt): a
                          nested instance whose document did not resolve through GetLinkDocument()
                          was dropped silently, and the reason sat in a tooltip. The fix, which
                          confirmed the feature: the document is also looked up by exact path among
                          the open linked documents, an unresolvable one is still listed with a
                          note, overlays are reported, the collector falls back to the Revit Links
                          category, the checkbox shows "N found", and an empty result pops up a
                          diagnostic of what was read. Also fixes link_doc_for_type: its path
                          fallback called ModelPathUtils.ModelPathToUserVisiblePath, which does not
                          exist, so it never ran (the real name is
                          ConvertModelPathToUserVisiblePath).
- [22.09.2026] 1.0.4.0 -- FIX (was v2.2). Shared site publishing RESTORED,
                          with gates. Reported as a bug: v2.0 had removed it and left every MEP
                          link reading "<Not Shared>". v2.0 removed it after PublishCoordinates
                          corrupted apartment files -- but that damage came from Link to All Sites,
                          which DERIVES placements arithmetically and published a position
                          computed by a formula that had a sign error. This tool derives nothing:
                          it copies GetTotalTransform() off an AR instance a human placed, so what
                          it publishes is the architect's own coordinate. What actually made v1.3
                          unsafe HERE was the mirror drop (fixed in v2.1), document resolution by
                          title substring (now link_doc_for_type), and a preprocessor that deleted
                          Revit's own warning (now logged). Publishing runs after the placement
                          transaction commits, only on verified non-mirrored placements, only onto
                          site names that already exist in the MEP file, and only after an
                          explicit confirmation naming that file.
- [22.09.2026] 1.0.3.0 -- FIX (was v2.1). Mirrored AR placements are now
                          REPRODUCED rather than skipped. v2.0 skipped them because a move plus a
                          rotation about Z cannot make a mirror; the instance is now mirrored once
                          about a vertical plane through its own origin and then aligned, which
                          reproduces the target exactly. (Proof: with both frames keeping
                          BasisZ = +Z, BasisY is fixed at +/-(BasisZ x BasisX) by handedness
                          alone, so matching handedness plus matching BasisX matches the whole
                          frame.) verify_placement now compares handedness too -- without that a
                          mirrored and an unmirrored placement read as identical whenever their
                          BasisX lines up, which is exactly the pair it has to tell apart.
                          Surplus deletion is no longer suppressed for mirrored placements, since
                          the target list is complete again; it is still suppressed if an AR
                          instance cannot be read.
- [11.09.2026] 1.0.2.0 -- FIX (was v2.0). Removed PublishCoordinates. It is
                          the API form of the Publish Coordinates command: it OVERWRITES the named
                          ProjectLocation inside the linked file with wherever the instance
                          currently sits. Used here in the belief that it "bound" an instance to a
                          site, it rewrote the shared sites of the MEP files it touched -- damage
                          the host's undo stack does not cover and that propagates to every other
                          project linking those files. Mirrored AR placements are now skipped and
                          reported instead of silently copied unmirrored. Every placement is
                          verified against its target, and warnings are logged rather than
                          deleted.
- [01.07.2026] 1.0.1.0 -- FIX (was v1.3). Cancelling the progress bar now
                          rolls back cleanly (no surplus deletion); progress shown for publish
                          step; removed unused imports and load-time log noise.
- [01.04.2026] 1.0.0.0 -- Initial release (was v1.0 to v1.2). All three were
                          built on 01.04.2026, the release day: v1.1 added step dialogs and error
                          handling, v1.2 moved the shared helpers into lib/oa_utils.py. They are
                          the first build-up of the tool, so they count as 1.0.0.0, not as
                          separate outcomes.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback
import os
import traceback

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Element,
    ElementId,
    FilteredElementCollector,
    LinkElementId,
    ProjectLocation,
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
from bainona import site_snapshots
from bainona.links import (
    LoggingFailuresPreprocessor,
    apply_transform,
    is_reflected,
    link_doc_for_type,
    transform_angle_degrees,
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
# Keep the gates in publish_shared_sites: verified placements only, existing
# site names only, and an explicit confirmation. The old "non-mirrored only"
# gate was lifted (pending test, 27.11.2026): publishing a mirrored instance
# was tested on a copy and wrote a mirrored site identical to the AR one.
# Missing site names are created in the MEP file itself by copy_site_names,
# never from here -- the API cannot create a site inside a linked file.
#
# Beside the gates, publish_shared_sites keeps a SAFETY NET: after the confirm
# and before the first write it saves a read-only CSV snapshot of EVERY shared
# site in the MEP file, and it refuses to publish if that baseline cannot be
# saved. After the write it re-reads the file and prints a before/after table.
# Nothing in Revit can undo a publish, so the snapshot is the only way back.
# Do not make the snapshot optional or move it after the write.
#
# A fifth restriction, added in v2.3, sits in main() rather than in
# publish_shared_sites: a NESTED source never publishes. Its position is the
# nested link's own placement composed with the parent project's placement in
# this model. That is still a copy rather than a derivation, but it is only as
# good as the parent's placement -- if the parent was dropped in by hand rather
# than by shared coordinates, the composed position is correct HERE and wrong
# as a site definition, and it would be written into a file other projects link.
# The geometry is still placed and verified; the label stays "<Not Shared>".

_TOOL_PATH = os.path.abspath(__file__)

_VERSION_FILE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'VERSION.md')
)


def _tool_version():
    """The 'Version = x.c.v.b' value out of this module's own __doc__."""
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


def _describe(transform):
    return 'X={0:.3f}  Y={1:.3f}  Z={2:.3f}  angle={3:.3f} deg{4}'.format(
        transform.Origin.X, transform.Origin.Y, transform.Origin.Z,
        transform_angle_degrees(transform),
        '  [MIRRORED]' if is_reflected(transform) else '')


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

def _new_publish_report():
    """
    What publish_shared_sites tells main() about the snapshot safety net.

    refused      -- True when the baseline snapshot could not be saved and
                    nothing was published because of it.
    before_path  -- the baseline CSV, or None when none was saved.
    after_path   -- the CSV saved after publishing, or None.
    compared     -- True when a before/after comparison was actually made.
    changes      -- number of sites that differ between before and after.
    unexpected   -- how many of those this run did not publish.
    """
    return {
        'refused':     False,
        'before_path': None,
        'after_path':  None,
        'compared':    False,
        'changes':     0,
        'unexpected':  0,
    }


def _verify_publish(mep_type_id, label, mep_type_name, before_rows,
                    before_path, published_names, report):
    """
    Re-reads every shared site in the MEP file after a publish, saves an
    "after" snapshot and prints a before/after table that flags anything this
    run did not publish. Never raises: a failure here must not hide the
    publish that already happened. Fills in `report`.
    """
    try:
        # The Document seen before the write may be stale -- resolve it again.
        linked_doc = link_doc_for_type(doc, mep_type_id)
        if linked_doc is None:
            output.print_md(
                '**[WARN] [7] Could not re-open the MEP file to compare sites** -- '
                'the link is no longer resolvable. The baseline snapshot is saved; '
                'run Site Audit > Compare from Link Manager once the link is loaded.'
            )
            return

        after_rows = site_snapshots.read_site_rows(label, linked_doc)

        try:
            report['after_path'] = site_snapshots.save_snapshot(
                after_rows, mep_type_name, 'after-publish')
        except Exception:
            output.print_md(
                '**[WARN] [7] The after-publish snapshot could not be saved** '
                '(the comparison below is still valid):'
            )
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

        expected = set((label, name) for name in published_names)
        diff = site_snapshots.diff_rows(before_rows, after_rows, expected=expected)
        report['compared']   = True
        report['changes']    = len(diff.changes)
        report['unexpected'] = site_snapshots.print_diff(
            output, diff, before_path, report['after_path'] or '(not saved)')

        if published_names and not diff.changes:
            output.print_md(
                '**[NOTE] [7] Publishing reported success but no site differs.** '
                'Either the sites already matched the AR placements, or Revit has '
                'not applied the write to the in-memory link yet. Check Properties '
                'on a synced instance before assuming either.'
            )
    except Exception:
        output.print_md('**[WARN] [7] The before/after comparison failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))


def publish_shared_sites(synced, mep_type_id, mep_type_name):
    """
    OVERWRITES each named shared site inside the MEP file with the position of
    the synced instance (PublishCoordinates is not a "bind"), after which
    Properties reads the site name instead of "<Not Shared>". The change lives
    in the MEP file, so every project linking it inherits it.

    Runs only AFTER the placement transaction has committed, so nothing is
    published that was not first read back and verified.

    Returns (published, skipped_mirrored, skipped_no_site, cancelled, report)
    where report comes from _new_publish_report.

    This WRITES to the MEP file. Read the long note at the top of this module
    before changing it. In particular: rolling back the transaction below does
    NOT undo the write, because Revit's undo stack is per-document. The
    transaction is here because the API requires one, not because it protects
    anything. The protection is the four gates applied before it, plus the
    baseline snapshot of every site in the file: with the gates passed and the
    user's Yes in hand, nothing is written until that snapshot is on disk.

    Mirrored placements ARE published (pending test). Publishing a mirrored
    instance writes a mirrored site: tested 27.11.2026 on a copy of an EL
    file, the site came out mirrored and identical to the AR site (0.0 ft,
    0 deg). skipped_mirrored is therefore always 0; it stays in the tuple so
    callers do not change.
    """
    report         = _new_publish_report()
    mirrored_skips = []
    candidates     = [(inst_id, name) for inst_id, name, _mirrored in synced]

    if not candidates:
        output.print_md('**[SKIP] [7] Nothing to publish** -- no placement was synced.')
        return 0, 0, 0, False, report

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
        return 0, len(mirrored_skips), 0, False, report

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
        return 0, len(mirrored_skips), 0, False, report

    targets   = [(inst_id, name) for inst_id, name in candidates if name in sites]
    no_site   = [name for _inst_id, name in candidates if name not in sites]

    for name in no_site:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[SKIP] [7] No site named "{0}" exists in the MEP file -- '
            'not published. (Publish overwrites existing sites; it cannot create one. '
            'Open the MEP file, run Sync Link Coords there and click "Copy AR Site '
            'Names", save, then sync again from here.)'.format(name)
        )

    if not targets:
        output.print_md(
            '**[SKIP] [7] Nothing to publish** -- no matching site names in the MEP file.'
        )
        return 0, len(mirrored_skips), len(no_site), False, report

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
        'Before anything is written, every shared site in that file is saved '
        'to a read-only CSV snapshot. If that cannot be saved, nothing is '
        'published.\n\n'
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
        return 0, len(mirrored_skips), len(no_site), True, report

    # [7-C2] Baseline snapshot -- every site in the file, not just the ones
    # about to be written, so a collateral change shows up afterwards. The
    # write below cannot be undone, so with no baseline there is no write.
    link_type = doc.GetElement(mep_type_id)
    label     = site_snapshots.link_label(link_type)
    try:
        before_rows = site_snapshots.read_site_rows(label, linked_doc)
        report['before_path'] = site_snapshots.save_snapshot(
            before_rows, mep_type_name, 'before-publish')
    except Exception:
        report['refused'] = True
        output.print_md(
            '**[STOP] [7] Nothing was published** -- the baseline snapshot of the '
            'MEP file\'s shared sites could not be saved, and a publish cannot be '
            'undone without one. Placements are committed and correct; they read '
            '"<Not Shared>". Fix the problem below and run Sync Link Coords again:'
        )
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(mirrored_skips), len(no_site), False, report

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] [7] Baseline saved ({0} site row(s)): `{1}`'.format(
            len(before_rows), report['before_path'])
    )

    # [7-D] Publish.
    output.print_md('**[7] Publishing {0} shared site(s)...**'.format(len(targets)))
    published = 0
    published_names = []
    publish_error = None
    t = Transaction(doc, 'Publish Shared Sites: {0}'.format(mep_type_name))
    fho = t.GetFailureHandlingOptions()
    fho.SetFailuresPreprocessor(LoggingFailuresPreprocessor(output))
    t.SetFailureHandlingOptions(fho)
    success_messages = []
    try:
        t.Start()
        for inst_id, site_name in iter_with_progress(
                targets, 'Publishing shared sites', cancellable=False):
            try:
                doc.PublishCoordinates(LinkElementId(inst_id, sites[site_name].Id))
                published += 1
                published_names.append(site_name)
                success_messages.append(
                    '&nbsp;&nbsp;&nbsp;[OK] [7] Published "{0}"'.format(site_name)
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[WARN] [7] Publish failed for "{0}": {1}'.format(
                        site_name, str(ex))
                )
        commit(t)
        for message in success_messages:
            output.print_md(message)
    except Exception as ex:
        safe_rollback(t)
        publish_error = ex
        published = 0
        output.print_md('**[WARN] [7] Publishing failed. Placements are still correct:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    if publish_error is None:
        output.print_md('**[7] Published {0} of {1}.**'.format(published, len(targets)))

    # [7-E] Re-read the file whatever happened above: an exception after some
    # PublishCoordinates calls may still have changed the linked file, and
    # nothing about a host rollback reverts it.
    _verify_publish(mep_type_id, label, mep_type_name, before_rows,
                    report['before_path'], published_names, report)

    if publish_error is not None:
        raise publish_error

    return published, len(mirrored_skips), len(no_site), False, report


# =============================================================================
# STEP 2-C -- COPY AR SITE NAMES (run in the MEP file itself)
# =============================================================================

def copy_site_names(arch_type_id):
    """
    Creates, in the ACTIVE document, every shared site NAME the AR link has
    and this document is missing. Meant to run with the MEP file open on its
    own: Publish from the federated can only overwrite a site that already
    exists, and no API can create a site inside a LINKED file.

    Names only. A new site's position does not matter, because Publish later
    overwrites it with the verified MEP placement. Sites that already exist
    are never touched, whatever their position. The AR file is only read.
    One transaction in the active document; the user saves.
    """
    output.print_md('## Copy AR Site Names')
    output.print_md(
        '**Sync Link Coords v{0}**  |  extension {1}'.format(
            _tool_version(), _extension_version()))
    output.print_md('`Running from: {0}`'.format(_TOOL_PATH))

    arch_type = doc.GetElement(arch_type_id)
    ar_doc = link_doc_for_type(doc, arch_type_id) if arch_type is not None else None
    if ar_doc is None:
        msg = ('The AR link is not loaded, so its site names cannot be read. '
               'Nothing was changed.')
        output.print_md('**[SKIP]** ' + msg)
        TaskDialog.Show('Copy AR Site Names', msg)
        return
    ar_name = Element.Name.GetValue(arch_type)

    ar_names = []
    for loc in ar_doc.ProjectLocations:
        if loc.Name and loc.Name not in ar_names:
            ar_names.append(loc.Name)
    existing = set(loc.Name for loc in doc.ProjectLocations)
    missing  = [name for name in ar_names if name not in existing]

    output.print_md('**AR link:** {0} ({1} site(s))'.format(ar_name, len(ar_names)))
    output.print_md('**This file already has:** {0}'.format(
        ', '.join(sorted(existing)) or '(none)'))

    if not missing:
        msg = 'This file already has all {0} AR site names. Nothing was changed.'.format(
            len(ar_names))
        output.print_md('**[OK]** ' + msg)
        TaskDialog.Show('Copy AR Site Names', msg)
        return

    this_file = doc.PathName or doc.Title
    confirm = TaskDialog.Show(
        'Copy AR Site Names',
        'Create {0} site name(s) in THIS file?\n\n{1}\n\n'
        'Names come from the AR link: {2}\n\n'
        'Names only: their position is set later, when Sync Coordinates runs '
        'from the federated model and publishes. Sites already in this file '
        'are not changed. Nothing is written to the AR file.\n\n'
        'Run this in the MEP file, not in the federated model. Save this file '
        'yourself afterwards.\n\n'
        'Create now?'.format(len(missing), this_file, ar_name),
        TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    )
    if confirm != TaskDialogResult.Yes:
        output.print_md('**[SKIP] Cancelled at the confirm dialog. Nothing was changed.**')
        return

    t = Transaction(doc, 'Copy AR Site Names')
    try:
        t.Start()
        site_id = doc.SiteLocation.Id
        for name in missing:
            ProjectLocation.Create(doc, site_id, name)
        commit(t)
    except Exception:
        safe_rollback(t)
        output.print_md('**[ERROR] Rolled back, nothing was changed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Copy AR Site Names',
                        'Failed and rolled back. Nothing was changed.\n'
                        'See the output panel.')
        return

    # Read back: every name asked for must now exist.
    now    = set(loc.Name for loc in doc.ProjectLocations)
    absent = [name for name in missing if name not in now]
    for name in missing:
        output.print_md('&nbsp;&nbsp;&nbsp;[{0}] {1}'.format(
            'MISSING' if name in absent else 'OK', name))
    msg = '{0} of {1} site name(s) created in this file.'.format(
        len(missing) - len(absent), len(missing))
    if absent:
        msg += '\n[WARN] Not found after the run: {0}'.format(', '.join(absent))
    msg += ('\n\nNext: save this file, reload it in the federated model, then run '
            'Sync Coordinates there and answer Yes to "Publish Shared Sites".')
    output.print_md('**' + msg.replace('\n', '  ') + '**')
    TaskDialog.Show('Copy AR Site Names -- Done', msg)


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


def _mep_site_label(inst):
    """Actual site suffix first, then an existing Link to All Sites Comments tag.
    These labels select reusable instances only; they do not authorize publishing.
    """
    name = Element.Name.GetValue(inst) or ''
    site = _extract_site_name(name) if ' : location ' in name else ''
    if site and site != '<Not Shared>':
        return site
    param = inst.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    comment = (param.AsString() or '') if param is not None else ''
    marker = 'OA_LINK_SITE|'
    return comment[len(marker):].strip() if comment.startswith(marker) else ''


def _match_mep_instances(ar_transforms, ar_site_names, existing_mep):
    """Reserve all same-site matches before matching remaining origins by distance.
    A reusable instance must already have the target's handedness.
    """
    available = [(inst, inst.GetTotalTransform(), _mep_site_label(inst))
                 for inst in existing_mep]
    matches = {}
    for by_site in (True, False):
        for i, target in enumerate(ar_transforms):
            if i in matches:
                continue
            site = ar_site_names[i] if i < len(ar_site_names) else ''
            candidates = [entry for entry in available
                          if is_reflected(entry[1]) == is_reflected(target)
                          and (not by_site or (site and site != '<Not Shared>'
                                               and entry[2] == site))]
            if not candidates:
                continue
            entry = min(candidates, key=lambda item: (
                item[1].Origin.DistanceTo(target.Origin), id_int(item[0].Id)))
            matches[i] = (entry[0], 'site label' if by_site else 'nearest origin')
            available.remove(entry)
    return matches


def sync_instances(mep_type_id, ar_transforms, ar_site_names, existing_mep,
                   success_messages, allow_delete=True):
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
    matches   = _match_mep_instances(ar_transforms, ar_site_names, existing_mep)
    processed = 0

    for i, target_transform in iter_with_progress(
            targets, 'Syncing link coordinates'):
        processed += 1
        site_name = ar_site_names[i] if i < len(ar_site_names) else '(site {0})'.format(i + 1)

        if i in matches:
            # [3-A] Move an existing instance of the same hand, matched before any moves.
            inst, match_reason = matches[i]
            try:
                if inst.Pinned:
                    inst.Pinned = False
                _place(inst, target_transform, site_name)
                inst.Pinned = True
                used_ids.add(inst.Id)
                synced.append((inst.Id, site_name, is_reflected(target_transform)))
                moved += 1
                success_messages.append(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-A] Instance {0} matched to site "{1}" by {2}, position {3} -- verified'.format(
                        id_int(inst.Id), site_name, match_reason, i + 1)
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
                success_messages.append(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-B] Created instance {0} for site "{1}", position {2} -- verified'.format(
                        id_int(new_inst.Id), site_name, i + 1)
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
            'could not be read or listed, so the target list may be incomplete and '
            'deleting against it could remove MEP placements that are still wanted.'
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
                success_messages.append(
                    '&nbsp;&nbsp;&nbsp;[OK] [3-C] Deleted surplus instance {0}'.format(str(inst.Id))
                )
            except Exception as ex:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[ERROR] [3-C] Delete failed for {0}: {1}'.format(str(inst.Id), str(ex))
                )
                raise

    return created, moved, deleted, synced, completed


# =============================================================================
# STEP 4 -- READ THE AR SOURCES
# =============================================================================

def _read_host_sources(arch_instance_ids):
    """
    Top-level AR instances, read from the host document.

    Returns ([(display_name, transform, via), ...], [ids that could not be read]).
    """
    sources    = []
    unreadable = []
    for val in arch_instance_ids:
        inst_id = make_id(val)
        inst    = doc.GetElement(inst_id)
        if not inst:
            # Cannot read it, so cannot sync it -- and the target list is
            # now short, which must suppress surplus deletion.
            unreadable.append(str(inst_id))
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] AR instance {0} could not be read -- skipped.'.format(str(inst_id))
            )
            continue
        # Element.Name on a link instance returns the full display name:
        # '<file.rvt> : <ElementId> : location <SiteName>'
        sources.append((Element.Name.GetValue(inst) or '(unnamed)',
                        inst.GetTotalTransform(), ''))
    return sources, unreadable


def _read_nested_sources(placements):
    """
    Nested AR placements. They were read in the window -- before it closed,
    purely reading -- and already carry their host-coordinates transform.
    """
    return [(p.display_name or '(unnamed)', p.transform, p.via) for p in placements]


def _print_nested_banner(placements, notes):
    output.print_md(
        '**Sync Link Coords v{0}**  |  extension {1}'.format(
            _tool_version(), _extension_version())
    )
    output.print_md('`Running from: {0}`'.format(_TOOL_PATH))
    parents = sorted(set(p.top_label for p in placements))
    output.print_md(
        '**[4] NESTED source:** {0} placement(s), reached through: {1}'.format(
            len(placements), '; '.join(parents))
    )
    for message in notes:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}'.format(message))

    # The position is the nested instance's own GetTotalTransform() in this
    # model -- nothing is composed. Print it for the first row so it can be
    # checked against where that unit sits in the model.
    first = placements[0]
    lines = [
        '**[4] Position check, first row** ("{0}"):\n'.format(first.display_name),
        '- in this model (used)    : {0}'.format(_describe(first.transform)),
    ]
    if first.parent_transform is not None:
        lines.append('- parent link -> model    : {0}'.format(
            _describe(first.parent_transform)))
    if first.local_transform is not None:
        lines.append('- nested link -> parent   : {0}'.format(
            _describe(first.local_transform)))
    lines.append(
        '\nIf the position is not where this unit sits in the model, '
        'stop and report it -- do not trust the rest of the run.')
    output.print_md('\n'.join(lines))


# =============================================================================
# STEP 5 -- MAIN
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
    params            = ui_window.result_params
    if params.get('action') == 'copy_site_names':
        copy_site_names(params['arch_type_id'])
        return
    mep_type_id       = params['mep_type_id']
    arch_instance_ids = params['arch_instance_ids']
    arch_nested       = params.get('arch_nested') or []
    nested_unreadable = params.get('arch_nested_unreadable') or 0
    nested_notes      = params.get('nested_notes') or []
    nested_source     = bool(arch_nested)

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
        if nested_source:
            _print_nested_banner(arch_nested, nested_notes)
            sources = _read_nested_sources(arch_nested)
        else:
            sources, unreadable = _read_host_sources(arch_instance_ids)

        for full_name, transform, via in sources:
            # full_name is '<file.rvt> : <ElementId> : location <SiteName>'.
            # We extract just the bare site name for reporting.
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
                '&nbsp;&nbsp;&nbsp;[+] "{0}" -> site: "{1}"  X={2:.3f}  Y={3:.3f}  Z={4:.3f}{5}{6}'.format(
                    full_name,
                    site_name,
                    transform.Origin.X,
                    transform.Origin.Y,
                    transform.Origin.Z,
                    '  [MIRRORED]' if mirrored else '',
                    '  via {0}'.format(via) if via else '')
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
    success_messages = []
    try:
        t.Start()
        created, moved, deleted, synced, completed = sync_instances(
            mep_type_id, ar_transforms, ar_site_names, existing_mep,
            success_messages, allow_delete=(not unreadable and not nested_unreadable)
        )
        if not completed:
            # User cancelled mid-run: discard everything, commit nothing.
            safe_rollback(t)
            output.print_md('**[SKIP] Cancelled by user -- no changes were made.**')
            TaskDialog.Show('Sync Link Coords', 'Cancelled. No changes were made.')
            return
        commit(t)
        for message in success_messages:
            output.print_md(message)
        output.print_md('**[6] Placement transaction committed -- OK**')
    except Exception:
        safe_rollback(t)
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
    if nested_source:
        # Fifth restriction -- see the note at the top of this module.
        output.print_md(
            '**[SKIP] [7] Shared sites not published -- the source is a nested link.** '
            'Its position is composed through the parent project, so it is only as '
            'reliable as that project\'s placement here, and a published site would '
            'be written into a file other projects link. Placements are correct and '
            'verified; they read "<Not Shared>".'
        )
        published, pub_no_site, pub_cancelled = 0, 0, False
        pub_report = _new_publish_report()
    else:
        # _pub_mirrored repeats len(mirrored_names); the summary reports that instead.
        published, _pub_mirrored, pub_no_site, pub_cancelled, pub_report = publish_shared_sites(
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
            '\n\n[OK] {0} placement(s) were mirrored to match the AR hand.'.format(
                len(mirrored_names))
        )
    if pub_report['refused']:
        extra += (
            '\n\n[STOP] Shared sites were NOT published: the baseline snapshot of '
            'the MEP file could not be saved. See the output panel.'
        )
    elif published:
        extra += (
            '\n\n[OK] {0} shared site(s) written into the MEP file.'.format(published)
        )
        if pub_report['compared']:
            if pub_report['unexpected']:
                extra += (
                    '\n[WARN] {0} site(s) changed that this run did not publish -- '
                    'check the before/after table in the output panel before '
                    'saving or closing the MEP file.'.format(pub_report['unexpected'])
                )
            else:
                extra += (
                    '\n[OK] Before/after comparison: every change is a site this '
                    'run published.'
                )
        else:
            extra += (
                '\n[WARN] The before/after comparison could not be made. See the '
                'output panel.'
            )
    elif pub_cancelled:
        extra += '\n\n[SKIP] Shared sites not published (cancelled at confirm).'
    if pub_report['before_path']:
        extra += (
            '\n[OK] Site snapshots (read-only CSV) are in:\n{0}'.format(
                os.path.dirname(pub_report['before_path']))
        )
    if nested_source:
        extra += (
            '\n\n[OK] Source was NESTED, reached through: {0}.\n'
            '[SKIP] Shared sites were not published for a nested source; the '
            'placements read "<Not Shared>".'.format(
                '; '.join(sorted(set(p.top_label for p in arch_nested))))
        )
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
    if nested_unreadable:
        extra += (
            '\n\n[WARN] {0} nested link(s) could not be listed (unloaded or '
            'unreadable), so the AR list may be incomplete and surplus deletion '
            'was skipped this run.'.format(nested_unreadable)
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
