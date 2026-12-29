# -*- coding: utf-8 -*-
# Link Manager -- batch reload / unload / remove / workset-assign of Revit links
# Author: Omar Abdelaziz

__title__  = 'Link Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.3.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

One panel to rule all Revit links. Lists every RevitLinkType in the
project with its load status, attachment, path, level, workset, pinned
state, and source file size + date. Lets you Reload / Unload / Remove
in batch, reassign workset, apply levels, pin/unpin, bulk-repath, and
export -- no more click-per-link in Revit's modal Manage Links dialog.
Site Audit (toolbar) reports the shared coordinate sites of this model
and its links, or compares them with a table saved earlier.

_____________________________________________________________________
How-To:

1. Click the button.
2. Tick the links you want to act on (or use Select All / Only Missing).
3. Click one of: Reload | Reload All | Unload | Remove | Set Workset |
   Apply Levels | Pin All | Unpin All | Repath, or Export the table.
   To move links to different worksets in one go, edit the Workset cell
   on each row (no ticking needed) and click Apply Worksets.
4. Check the output panel for a per-link report.
5. Site Audit needs no ticking: click it, then choose "Audit sites" (list
   the sites of what you pick) or "Compare with a saved table" (pick an
   earlier CSV and see only the sites that changed, were added or removed).

_____________________________________________________________________
Notes:

- Site Audit is READ-ONLY. It never writes to any document; the only file
  it can write is a CSV you choose. Compare also opens the automatic
  snapshots Sync Link Coords saves in %APPDATA%\\Bainona\\site_snapshots
  before it publishes shared sites. Site Audit used to be its own ribbon
  button; it now lives here.

- 1.3.0.0 makes the Workset column editable per row (same ComboBox pattern
  as Level): pick a workset on any rows you want, then Apply Worksets
  writes every one of them in a single transaction. The toolbar's
  Set Workset (one target for all ticked links) still works as before.
- Workset writes are VERIFIED: Parameter.Set() returns False instead of
  throwing when Revit refuses a workset move, so an instance only counts
  as succeeded once it has been re-read off the model on the target
  workset. Links are checked out first, and a pinned link is unpinned
  for the write and re-pinned straight after (Revit will not move a
  pinned element between worksets) -- all inside the one transaction.
- The audit pass of 01.07.2026 is internal: link names in the output log now
  resolve via Element.Name.GetValue (so per-link messages show the real
  name, not "id 12345"); the action dispatch was consolidated; no
  user-facing action changed.
- 1.2.0.0 adds Attachment / Pinned / Size / Modified columns, Pin All /
  Unpin All, Bulk Repath (dry-run preview), and Export (CSV / HTML).
- 1.1.0.0 added Level column, Workset column, Set Workset, and Reload All.
- Handles RVT links only. CAD / IFC / PDF / Image support is on the
  backlog (same API shape, different collector pass).
- Reload / Unload / Repath are called with NO open transaction (the Revit
  API drives its own for these), one link at a time, so a single failing
  link does not abort the rest of the batch.
- Remove runs as a single bulk transaction because doc.Delete already
  removes the type plus all its instances in one call.
- Set Workset, Apply Worksets, Apply Levels, and Pin/Unpin each run one
  transaction across all affected links' instances.
- Workset changes apply to the link INSTANCES (which is what the grid
  reads); the RevitLinkType element keeps its own workset.
- Repath previews every change and only writes paths that resolve on
  disk; cloud / BIM 360 links are skipped.

_____________________________________________________________________
TODO:
[FEATURE] - Add CAD / IFC / PDF / Image links
[FEATURE] - Path Type column (Absolute / Relative / Server)

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [22.11.2026] pending test -- Tick grids: Shift-click range selection and Space toggle selected rows; preserve selection and skip protected rows.
- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on both windows (Remove is red).
  Select All / None / Only Missing act on the visible (filtered) rows only; the Remove confirm
  lists the link names; Repath refuses to apply a stale preview and "Resolves" needs a file;
  tooltip no longer claims Reload/Unload use a transaction.
- [16.10.2026] pending test -- FEATURE. Site Audit moved here from its own ribbon button, as a
                          toolbar button next to Export, and gained a Compare mode: load a saved
                          CSV (or one of Sync Link Coords' automatic snapshots) and see only the
                          sites that changed, were added or removed since. New code: lm_audit.py
                          plus the shared lib/bainona/site_snapshots.py, which needs a FULL Revit
                          restart. Not yet run in Revit.
- [22.08.2026] 1.3.0.0 -- FEATURE (was v1.4). The Workset column is editable per row (same ComboBox
                          pattern as Level) and a new Apply Worksets action writes every changed row
                          in one transaction.
- [01.07.2026] 1.2.0.0 -- FEATURE (was v1.2 and v1.3). Attachment / Pinned / Size / Modified
                          columns, Pin All / Unpin All, Bulk Repath with a dry-run preview, and
                          Export. The audit pass of the same day (old v1.3) changed no action: log
                          messages now resolve real link names through Element.Name.GetValue and the
                          action dispatch is consolidated.
- [26.04.2026] 1.1.0.0 -- FEATURE (was v1.1). Level column, Workset column, Set Workset, Reload All
                          and Apply Levels.
- [23.04.2026] 1.0.0.0 -- Initial release (was v1.0).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback, CommitFailed
import os
import clr
import codecs
import traceback
from datetime import datetime

clr.AddReference('PresentationFramework')

from System.Collections.Generic import List
from Microsoft.Win32 import SaveFileDialog
from Autodesk.Revit.DB import (
    AttachmentType,
    BuiltInParameter,
    Element,
    ElementId,
    FilteredElementCollector,
    Level,
    LinkedFileStatus,
    ModelPathUtils,
    RevitLinkInstance,
    RevitLinkType,
    Transaction,
    WorksetId,
    WorksharingUtils,
)
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons, TaskDialogResult
from pyrevit import script as pyscript

from oa_utils import get_link_type_name_map, get_user_worksets
from lm_window import LinkData, OA_LinkManagerWindow
from lm_audit import run_site_audit
from rp_window import OA_RepathWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

# Friendly labels for the LinkedFileStatus enum
# Use enum members directly so the mapping is version-independent.
_STATUS_LABELS = {
    LinkedFileStatus.Loaded           : 'Loaded',
    LinkedFileStatus.Unloaded         : 'Unloaded',
    LinkedFileStatus.NotFound         : 'Not Found',
    LinkedFileStatus.LocallyUnloaded  : 'Locally Unloaded',
    LinkedFileStatus.InClosedWorkset  : 'In Closed Workset',
    LinkedFileStatus.Invalid          : 'Invalid',
}

def _status_label(link_type):
    """Returns a friendly status string for a RevitLinkType."""
    try:
        status = link_type.GetLinkedFileStatus()
        return _STATUS_LABELS.get(status, str(status))
    except Exception:
        return 'Unknown'


def _link_name(link_type, raw_id):
    """
    Human-readable name for a RevitLinkType. Element.Name.GetValue() is more
    reliable than link_type.Name on link types (see LESSONS_LEARNED / CLAUDE.md),
    so prefer it here; fall back to the element id when even that fails.
    """
    try:
        name = Element.Name.GetValue(link_type)
        if name:
            return name
    except Exception:
        pass
    return 'id {0}'.format(raw_id)


def _resolve_path(link_type):
    """
    Returns (absolute_path_string, path_status) where path_status is
    'OK' / 'Missing' / 'Unknown'.
    """
    try:
        ext_ref = link_type.GetExternalFileReference()
        if ext_ref is None:
            return ('', 'Unknown')
        model_path = ext_ref.GetAbsolutePath()
        path_str = ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
        if not path_str:
            return ('', 'Unknown')
        if path_str.lower().startswith(('bim 360://', 'autodesk docs://', 'rsn://')):
            return (path_str, 'Unknown')
        if os.path.exists(path_str):
            return (path_str, 'OK')
        return (path_str, 'Missing')
    except Exception:
        return ('', 'Unknown')


def _instances_for_type(link_type_id):
    """Returns all RevitLinkInstances whose type matches link_type_id (ElementId)."""
    try:
        all_inst = (FilteredElementCollector(doc)
                    .OfClass(RevitLinkInstance)
                    .ToElements())
        return [inst for inst in all_inst if inst.GetTypeId() == link_type_id]
    except Exception:
        return []


def _read_level(instances):
    """
    Returns the level name shared by all instances, 'Multiple' if they
    differ, or u'—' if none can be determined.

    Strategy:
    1. Try FAMILY_LEVEL_PARAM (set when the link was placed with level hosting).
    2. Fall back to finding the nearest Level by Z elevation from the instance
       transform origin -- covers links placed without an explicit level constraint.
    """
    # Load all levels once up-front for the Z-fallback path.
    # (nonlocal is Python 3 only -- IronPython 2 doesn't support it, so we
    #  pre-load instead of using a lazy-loading closure.)
    try:
        _all_levels = sorted(
            FilteredElementCollector(doc).OfClass(Level).ToElements(),
            key=lambda lv: lv.Elevation
        )
    except Exception:
        _all_levels = []

    names = set()
    for inst in instances:
        level_name = None
        # Primary: parameter-based lookup
        try:
            param = inst.get_Parameter(BuiltInParameter.FAMILY_LEVEL_PARAM)
            if param is not None:
                level_id = param.AsElementId()
                if level_id is not None and level_id != ElementId.InvalidElementId:
                    lv = doc.GetElement(level_id)
                    if lv is not None:
                        level_name = lv.Name
        except Exception:
            pass
        # Fallback: nearest level by Z elevation
        if level_name is None and _all_levels:
            try:
                z = inst.GetTotalTransform().Origin.Z
                closest = min(_all_levels, key=lambda lv: abs(lv.Elevation - z))
                level_name = closest.Name
            except Exception:
                pass
        names.add(level_name)

    clean = set(n for n in names if n is not None)
    if not clean:
        return u'\u2014'
    if len(clean) == 1:
        return next(iter(clean))
    return 'Multiple'


def _read_workset(instances):
    """
    Returns the workset name shared by all instances, 'Multiple' if they
    differ, or u'—' if none have a workset (non-workshared doc).
    """
    if not doc.IsWorkshared:
        return u'—'
    try:
        workset_table = doc.GetWorksetTable()
    except Exception:
        return u'—'

    names = set()
    for inst in instances:
        try:
            ws = workset_table.GetWorkset(inst.WorksetId)
            names.add(ws.Name if ws is not None else None)
        except Exception:
            names.add(None)

    clean = set(n for n in names if n is not None)
    if not clean:
        return u'—'
    if len(clean) == 1:
        return next(iter(clean))
    return 'Multiple'


def _read_attachment(link_type):
    """Returns 'Attach' or 'Overlay' for a RevitLinkType, or u'—' on failure."""
    try:
        if link_type.AttachmentType == AttachmentType.Attachment:
            return 'Attach'
        return 'Overlay'
    except Exception:
        return u'—'


def _read_pinned(instances):
    """
    Returns 'Y' / 'N' shared by all instances, 'Multiple' if they differ,
    or u'—' when there are no instances.
    """
    states = set()
    for inst in instances:
        try:
            states.add(bool(inst.Pinned))
        except Exception:
            pass
    if not states:
        return u'—'
    if len(states) == 1:
        return 'Y' if next(iter(states)) else 'N'
    return 'Multiple'


def _human_size(num_bytes):
    """Formats a byte count as a short human-readable string (B/KB/MB/GB/TB)."""
    size = float(num_bytes)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if size < 1024.0:
            if unit == 'B':
                return '{0} B'.format(int(size))
            return '{0:.1f} {1}'.format(size, unit)
        size /= 1024.0
    return '{0:.1f} PB'.format(size)


def _read_source_size(path, path_status):
    """
    File size of the resolved path, or u'—'. Only paths that resolved 'OK'
    on disk are stat'd -- cloud/RSN/BIM360 ('Unknown') and 'Missing' skip to
    u'—' and never touch os.path.
    """
    if path_status != 'OK' or not path:
        return u'—'
    try:
        return _human_size(os.path.getsize(path))
    except Exception:
        return u'—'


def _read_source_modified(path, path_status):
    """
    Last-modified date (YYYY-MM-DD HH:MM) of the resolved path, or u'—'.
    Same OK-only guard as _read_source_size -- cloud/missing never stat.
    """
    if path_status != 'OK' or not path:
        return u'—'
    try:
        ts = os.path.getmtime(path)
        return datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M')
    except Exception:
        return u'—'


def _build_link_data_list(workset_names):
    """
    Collects every non-nested RevitLinkType and wraps each in a LinkData.
    Reads Level and Workset from instances for display in the grid.

    workset_names: sorted list of user workset names (empty on a
    non-workshared doc) -- feeds the editable Workset combo in each row.
    """
    name_map = get_link_type_name_map(doc, output)

    link_types = (FilteredElementCollector(doc)
                  .OfClass(RevitLinkType)
                  .ToElements())

    # Get all levels for the dropdown
    all_levels = (FilteredElementCollector(doc)
                  .OfClass(Level)
                  .ToElements())
    level_names = sorted([lv.Name for lv in all_levels])
    # Add placeholders if needed by the items
    display_levels   = [u'\u2014', 'Multiple'] + level_names
    display_worksets = [u'\u2014', 'Multiple'] + list(workset_names)

    items = []
    for lt in link_types:
        if lt.IsNestedLink:
            continue

        id_val   = id_int(lt.Id)
        name     = name_map.get(id_val, '<unknown id {0}>'.format(id_val))
        status   = _status_label(lt)
        path, path_status = _resolve_path(lt)
        instances = _instances_for_type(lt.Id)
        count    = len(instances)
        level    = _read_level(instances)
        workset  = _read_workset(instances)
        attachment      = _read_attachment(lt)
        pinned          = _read_pinned(instances)
        source_size     = _read_source_size(path, path_status)
        source_modified = _read_source_modified(path, path_status)

        items.append(LinkData(id_val, name, status, path_status, path,
                              count, level, workset, attachment, pinned,
                              source_size, source_modified, display_levels,
                              display_worksets))

    # Sort: missing first, then by name
    items.sort(key=lambda it: (it.PathStatus != 'Missing', it.Name.lower()))
    return items


# =============================================================================
# STEP 3 -- ACTIONS (per-link transactions)
# =============================================================================

def _do_change_levels(level_changes):
    """
    Changes the level for all instances of selected link types.
    level_changes: {link_type_id: new_level_name}
    Returns (ok_count, fail_count, error_lines).
    """
    ok, fail, errors = 0, 0, []

    # Map level names to IDs once
    all_levels = (FilteredElementCollector(doc)
                  .OfClass(Level)
                  .ToElements())
    level_map = {lv.Name: lv.Id for lv in all_levels}

    t = Transaction(doc, 'Link Manager -- Apply Levels')
    try:
        t.Start()
        for raw_id, new_lv_name in level_changes.items():
            eid = make_id(raw_id)
            target_lv_id = level_map.get(new_lv_name)

            if target_lv_id is None:
                fail += 1
                errors.append('id {0}: Level "{1}" not found'.format(raw_id, new_lv_name))
                continue

            instances = _instances_for_type(eid)
            for inst in instances:
                try:
                    param = inst.get_Parameter(BuiltInParameter.FAMILY_LEVEL_PARAM)
                    if param is None or param.IsReadOnly:
                        fail += 1
                        errors.append('id {0}: Level parameter is read-only or missing'.format(raw_id))
                        continue
                    param.Set(target_lv_id)
                    ok += 1
                except Exception as ex:
                    fail += 1
                    errors.append('id {0}: {1}'.format(raw_id, str(ex)))

        commit(t)
        return ok, fail, errors
    except Exception as ex:
        safe_rollback(t)
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(level_changes), [str(ex)]


def _do_reload(link_ids):
    """
    Reloads each selected link. Returns (ok_count, fail_count, error_lines).

    RevitLinkType.Reload() must be called with NO open API transaction -- it
    drives its own internal transaction and throws InvalidOperationException
    ("Operation is not permitted when there is any open transaction phase
    started by API client") if one is active. So do NOT wrap it in a
    Transaction; each link is still isolated by its own try/except so one
    failure does not abort the rest of the batch.
    """
    ok, fail, errors = 0, 0, []

    for raw_id in link_ids:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        name = _link_name(lt, raw_id)

        result = None
        try:
            result = lt.Reload()
        except Exception as ex:
            fail += 1
            errors.append('{0}: {1}'.format(name, str(ex)))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Reload failed: {0} -- {1}'.format(name, str(ex)))
            continue

        load_state = 'Unknown'
        if result is not None:
            for attr in ('Result', 'LoadResult'):
                try:
                    load_state = str(getattr(result, attr))
                    break
                except Exception:
                    continue

        # 'LinkLoaded' = freshly reloaded; 'LinkAlreadyLoaded' = was already
        # current -- both are success states from the user's perspective.
        if load_state in ('LinkLoaded', 'LinkAlreadyLoaded'):
            ok += 1
            note = ' (already current)' if load_state == 'LinkAlreadyLoaded' else ''
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Reloaded{0}: {1}'.format(note, name))
        else:
            fail += 1
            errors.append('{0}: {1}'.format(name, load_state))
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Reload returned {0}: {1}'.format(load_state, name))

    return ok, fail, errors


def _do_unload(link_ids):
    """
    Unloads each selected link. Returns (ok_count, fail_count, error_lines).

    Like Reload(), RevitLinkType.Unload() runs its own internal transaction and
    throws if an API transaction is open, so it must be called OUTSIDE any
    Transaction. Each link stays isolated by its own try/except.
    """
    ok, fail, errors = 0, 0, []

    for raw_id in link_ids:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        name = _link_name(lt, raw_id)

        try:
            lt.Unload(None)
            ok += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Unloaded: {0}'.format(name))
        except Exception as ex:
            fail += 1
            errors.append('{0}: {1}'.format(name, str(ex)))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Unload failed: {0} -- {1}'.format(name, str(ex)))

    return ok, fail, errors


def _do_remove(link_ids):
    """
    Deletes selected link types (and their instances) in a single bulk
    transaction. Returns (ok_count, fail_count, error_lines).
    """
    id_name_pairs = []
    for raw_id in link_ids:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            id_name_pairs.append((eid, None, 'not found in document'))
            continue
        name = _link_name(lt, raw_id)
        id_name_pairs.append((eid, name, None))

    t = Transaction(doc, 'Link Manager -- Remove links')
    success_messages = []
    try:
        t.Start()
        ok, fail, errors = 0, 0, []
        for eid, name, pre_error in id_name_pairs:
            if pre_error is not None:
                fail += 1
                errors.append('{0}: {1}'.format(id_int(eid), pre_error))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: {1}'.format(id_int(eid), pre_error))
                continue
            try:
                doc.Delete(eid)
                ok += 1
                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Removed: {0}'.format(name))
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(name, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Remove failed: {0} -- {1}'.format(name, str(ex)))
        commit(t)
        for message in success_messages:
            output.print_md(message)
        return ok, fail, errors
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Remove transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(id_name_pairs), [str(ex)]


def _workset_block_reason(inst, was_pinned):
    """
    Best-effort explanation for a workset write Revit refused. Parameter.Set()
    reports rejection by returning False, with no message of its own, so we
    assemble the likely causes ourselves.
    """
    bits = []
    if was_pinned:
        bits.append('pinned')
    if doc.IsWorkshared:
        try:
            info = WorksharingUtils.GetWorksharingTooltipInfo(doc, inst.Id)
            if info is not None and info.Owner:
                bits.append('owned by {0}'.format(info.Owner))
        except Exception:
            pass
    if not bits:
        return 'Revit gave no reason -- check the target workset is not owned by another user'
    return ', '.join(bits)


def _instance_workset_int(element_id):
    """Re-reads an instance's workset straight from the model. None if gone."""
    try:
        el = doc.GetElement(element_id)
        if el is None:
            return None
        return el.WorksetId.IntegerValue
    except Exception:
        return None


def _workset_name_for_int(ws_int):
    """Workset name for a raw workset id, or '?' if it cannot be resolved."""
    if ws_int is None:
        return '?'
    try:
        ws = doc.GetWorksetTable().GetWorkset(WorksetId(ws_int))
        return ws.Name if ws is not None else '?'
    except Exception:
        return '?'


def _type_workset_note(element_id):
    """
    Workset of the RevitLinkType behind an instance, for the log. The type is a
    SEPARATE element with its own workset, so showing both makes a 'nothing
    changed' reading explainable instead of mysterious.
    Returns None when element_id IS a type (nothing further to report).
    """
    try:
        el = doc.GetElement(element_id)
        if el is None:
            return None
        lt = doc.GetElement(el.GetTypeId())
        if lt is None:
            return None
        return _workset_name_for_int(lt.WorksetId.IntegerValue)
    except Exception:
        return None


def _write_worksets(inst_specs, tx_name):
    """
    Writes ELEM_PARTITION_PARAM on every instance in inst_specs, in a single
    transaction so one Undo reverts the whole batch.

    inst_specs : [(element, label, target_workset_id)] -- the link instances
                 AND their RevitLinkType, which carries its own workset
    tx_name    : undo-stack description
    Returns (ok_count, fail_count, error_lines).

    Nothing is counted as OK until the instance has been RE-READ off the model
    after the commit and actually sits on the target workset. Parameter.Set()
    returns False rather than throwing when Revit refuses a workset move, so a
    success count that trusts the call alone reports writes that never landed.
    """
    ok, fail, errors = 0, 0, []

    if not inst_specs:
        return ok, fail, errors

    # Take ownership first. CheckoutElements must run with NO open transaction,
    # and an element we do not own silently refuses the write.
    if doc.IsWorkshared:
        try:
            id_list = List[ElementId]([inst.Id for inst, _nm, _ws in inst_specs])
            WorksharingUtils.CheckoutElements(doc, id_list)
        except Exception as ex:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not check out every link instance: {0}'.format(str(ex)))

    verify = []   # [(element_id, link_name, target_workset_int)]

    t = Transaction(doc, tx_name)
    try:
        t.Start()
        for inst, name, ws_id in inst_specs:
            was_pinned = False
            try:
                param = inst.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                if param is None:
                    fail += 1
                    errors.append('{0}: no workset parameter on this instance'.format(name))
                    output.print_md('&nbsp;&nbsp;&nbsp;[WARN] No workset param: {0}'.format(name))
                    continue

                # Revit will not move a PINNED element between worksets, and
                # links are commonly pinned. Unpin for the write and restore
                # the flag straight after -- same transaction, so one Undo
                # puts the workset AND the pin back.
                try:
                    was_pinned = inst.Pinned
                    if was_pinned:
                        inst.Pinned = False
                except Exception:
                    was_pinned = False

                if param.IsReadOnly:
                    fail += 1
                    errors.append('{0}: workset parameter is read-only ({1})'.format(
                        name, _workset_block_reason(inst, was_pinned)))
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[WARN] Workset param not writable: {0}'.format(name))
                    continue

                wrote = param.Set(ws_id.IntegerValue)  # workset id

                if not wrote:
                    fail += 1
                    errors.append('{0}: Revit refused the workset change ({1})'.format(
                        name, _workset_block_reason(inst, was_pinned)))
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;[ERROR] Refused by Revit: {0} -- {1}'.format(
                            name, _workset_block_reason(inst, was_pinned)))
                    continue

                verify.append((inst.Id, name, ws_id.IntegerValue))  # workset id
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(name, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Set workset failed: {0} -- {1}'.format(name, str(ex)))
            finally:
                # Restore the pin whatever happened above
                if was_pinned:
                    try:
                        inst.Pinned = True
                    except Exception:
                        pass
        commit(t)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Workset transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(inst_specs), [str(ex)]

    # Post-commit verification -- the only thing that earns an OK
    for eid, name, target_int in verify:
        actual_int = _instance_workset_int(eid)
        if actual_int == target_int:
            ok += 1
            now_on   = _workset_name_for_int(actual_int)
            type_ws  = _type_workset_note(eid)
            if type_ws:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] {0} -- now on `{1}` (its link type is on `{2}`)'.format(
                        name, now_on, type_ws))
            else:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] {0} -- now on `{1}`'.format(name, now_on))
        else:
            fail += 1
            errors.append(
                '{0}: write reported success but the instance still reads workset id {1}'.format(
                    name, actual_int))
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[ERROR] Did not stick: {0} (still on workset id {1})'.format(
                    name, actual_int))

    return ok, fail, errors


def _do_change_workset(link_ids, target_workset_id):
    """
    Moves all instances of the selected link types to target_workset_id
    (toolbar "Set Workset" -- one target for every ticked link).
    Returns (ok_count, fail_count, error_lines).
    """
    fail, errors = 0, []

    # Collect (instance, link_name, workset_id) triples up-front for logging
    inst_specs = []
    for raw_id in link_ids:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue
        name = _link_name(lt, raw_id)
        for inst in _instances_for_type(eid):
            inst_specs.append((inst, name, target_workset_id))
        # Move the link type too -- see _do_change_worksets for why
        inst_specs.append((lt, '{0} (link type)'.format(name), target_workset_id))

    ok, w_fail, w_errors = _write_worksets(inst_specs, 'Link Manager -- Set Workset')
    return ok, fail + w_fail, errors + w_errors


def _do_change_worksets(workset_changes, workset_dict):
    """
    Applies per-row Workset edits made in the grid.
    workset_changes : {link_type_id: new_workset_name}
    workset_dict    : {name: WorksetId}
    Every instance of each link type moves to that link's own target workset,
    all inside one transaction.
    Returns (ok_count, fail_count, error_lines).
    """
    fail, errors = 0, []

    inst_specs = []
    for raw_id, new_ws_name in workset_changes.items():
        target_ws_id = workset_dict.get(new_ws_name)
        if target_ws_id is None:
            fail += 1
            errors.append('id {0}: Workset "{1}" not found'.format(raw_id, new_ws_name))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Workset not found: {0}'.format(new_ws_name))
            continue

        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        name = _link_name(lt, raw_id)
        instances = _instances_for_type(eid)
        if not instances:
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] No instances placed: {0}'.format(name))

        for inst in instances:
            inst_specs.append((inst, '{0} -> {1}'.format(name, new_ws_name), target_ws_id))

        # The RevitLinkType carries its OWN workset, separate from its
        # instances. Revit puts both on the active workset when a link is
        # placed, so move both here -- otherwise the workset appears
        # unchanged wherever Revit shows the type rather than the instance.
        inst_specs.append(
            (lt, '{0} (link type) -> {1}'.format(name, new_ws_name), target_ws_id))

    ok, w_fail, w_errors = _write_worksets(inst_specs, 'Link Manager -- Apply Worksets')
    return ok, fail + w_fail, errors + w_errors


def _do_set_pinned(link_ids, pin_state):
    """
    Sets Pinned = pin_state (bool) on every instance of the selected link
    types. Runs as a single bulk transaction -- toggling the Pinned flag is
    cheap and there is no partial-failure state worth preserving per link.
    Returns (ok_count, fail_count, error_lines).
    """
    verb = 'Pin' if pin_state else 'Unpin'

    # Collect (instance, link_name) pairs up-front for logging
    inst_pairs = []
    for raw_id in link_ids:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail_line = 'id {0}: not found in document'.format(raw_id)
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(fail_line))
            continue
        name = _link_name(lt, raw_id)
        for inst in _instances_for_type(eid):
            inst_pairs.append((inst, name))

    if not inst_pairs:
        return 0, 0, []

    ok, fail, errors = 0, 0, []
    t = Transaction(doc, 'Link Manager -- {0} Links'.format(verb))
    success_messages = []
    try:
        t.Start()
        for inst, name in inst_pairs:
            try:
                if inst.Pinned != pin_state:
                    inst.Pinned = pin_state
                ok += 1
                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] {0}ned: {1}'.format(verb, name))
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(name, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} failed: {1} -- {2}'.format(verb, name, str(ex)))
        commit(t)
        for message in success_messages:
            output.print_md(message)
        return ok, fail, errors
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] {0} transaction rolled back:**'.format(verb))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(inst_pairs), [str(ex)]


def _remove_name_list(ids, link_data):
    """First 10 selected link names, one per line, plus '+N more'."""
    by_id = dict((it.Id, it.Name) for it in link_data)
    names = [str(by_id.get(i, i)) for i in ids]
    text = '\n'.join(names[:10])
    if len(names) > 10:
        text += '\n+{0} more'.format(len(names) - 10)
    return text


def _do_repath(changes):
    """
    Repoints selected link types at a new resolved path via
    RevitLinkType.LoadFrom. Run with no API transaction (Revit does its own),
    one link at a time so a single bad path does not abort the batch.

    changes : list of (link_type_id_int, new_user_visible_path). Every entry
              was preview-verified to resolve on disk in the Repath dialog.

    Returns (ok_count, fail_count, error_lines).

    Like Reload()/Unload(), RevitLinkType.LoadFrom() drives its own internal
    transaction and throws InvalidOperationException if an API transaction is
    open, so it must be called OUTSIDE any Transaction. Each link stays isolated
    by its own try/except so one bad path does not abort the batch. Result
    parsing mirrors _do_reload (tries .Result then .LoadResult);
    WorksetConfiguration is passed as None (use default).
    """
    ok, fail, errors = 0, 0, []

    for raw_id, new_path in changes:
        eid = make_id(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        name = _link_name(lt, raw_id)

        result = None
        try:
            model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(new_path)
            result = lt.LoadFrom(model_path, None)   # WorksetConfiguration=None -> default
        except Exception as ex:
            fail += 1
            errors.append('{0}: {1}'.format(name, str(ex)))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Repath failed: {0} -- {1}'.format(name, str(ex)))
            continue

        load_state = 'Unknown'
        if result is not None:
            for attr in ('Result', 'LoadResult'):
                try:
                    load_state = str(getattr(result, attr))
                    break
                except Exception:
                    continue

        if load_state in ('LinkLoaded', 'LinkAlreadyLoaded'):
            ok += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Repathed: {0} -> {1}'.format(name, new_path))
        else:
            fail += 1
            errors.append('{0}: {1}'.format(name, load_state))
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Repath returned {0}: {1}'.format(load_state, name))

    return ok, fail, errors


# =============================================================================
# STEP 3b -- EXPORT (read-only, no transactions)
# =============================================================================

# Column order shared by every export target (output panel / CSV / HTML).
_EXPORT_COLS = ['Name', 'Status', 'Attachment', 'Path Status', 'Instances',
                'Level', 'Workset', 'Pinned', 'Source Size', 'Source Modified', 'Path']


def _export_cells(ld):
    """Row values for one LinkData, in _EXPORT_COLS order (all as unicode)."""
    vals = [ld.Name, ld.Status, ld.Attachment, ld.PathStatus, ld.InstanceCount,
            ld.Level, ld.Workset, ld.Pinned, ld.SourceSize, ld.SourceModified, ld.Path]
    return [u'{0}'.format(v) for v in vals]


def _csv_field(val):
    """Quotes/escapes one CSV field (RFC-4180 style)."""
    s = u'{0}'.format(val).replace(u'"', u'""')
    return u'"' + s + u'"'


def _write_csv(path, link_data):
    lines = [u','.join(_csv_field(c) for c in _EXPORT_COLS)]
    for ld in link_data:
        lines.append(u','.join(_csv_field(v) for v in _export_cells(ld)))
    # utf-8-sig so Excel renders the em dash / unicode names correctly.
    with codecs.open(path, 'w', 'utf-8-sig') as f:
        f.write(u'\r\n'.join(lines))


def _html_escape(val):
    return (u'{0}'.format(val)
            .replace(u'&', u'&amp;').replace(u'<', u'&lt;')
            .replace(u'>', u'&gt;').replace(u'"', u'&quot;'))


def _write_html(path, link_data):
    head_cells = u''.join(u'<th>{0}</th>'.format(_html_escape(c)) for c in _EXPORT_COLS)
    body_rows = []
    for ld in link_data:
        row_cls = u' class="missing"' if ld.PathStatus == 'Missing' else u''
        cells = u''.join(u'<td>{0}</td>'.format(_html_escape(v)) for v in _export_cells(ld))
        body_rows.append(u'<tr{0}>{1}</tr>'.format(row_cls, cells))
    html = _HTML_TEMPLATE.format(
        count=len(link_data),
        generated=datetime.now().strftime('%Y-%m-%d %H:%M'),
        head=head_cells,
        rows=u''.join(body_rows))
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(html)


_HTML_TEMPLATE = u"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Link Audit</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #F0F4FA; color: #1A3A6B; margin: 0; padding: 30px; }}
  h1 {{ color: #1A3A6B; margin: 0 0 4px 0; font-size: 22px; }}
  .meta {{ color: #6B7A90; font-size: 13px; margin-bottom: 20px; }}
  table {{ border-collapse: collapse; width: 100%; background: #fff; box-shadow: 0 1px 4px rgba(26,58,107,0.12); }}
  th {{ background: #1A3A6B; color: #fff; text-align: left; padding: 9px 12px; font-size: 13px; }}
  th:first-child {{ border-left: 4px solid #C9A227; }}
  td {{ padding: 8px 12px; border-bottom: 1px solid #D1D9E6; font-size: 13px; }}
  tr:nth-child(even) td {{ background: #F7F9FC; }}
  tr.missing td {{ background: #FDECEC; color: #DC2626; }}
  .foot {{ margin-top: 16px; color: #6B7A90; font-size: 12px; }}
</style>
</head>
<body>
  <h1>Link Audit</h1>
  <div class="meta">{count} link(s) &middot; generated {generated}</div>
  <table>
    <thead><tr>{head}</tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <div class="foot">Bainona-EG &middot; Link Manager</div>
</body>
</html>"""


def _export_report(link_data):
    """
    Read-only export of the full link table (all columns). Always prints a
    summary to the pyRevit output panel, then offers a Save dialog (CSV or
    branded HTML, chosen by the file filter). No Revit writes.
    """
    # [a] Output-panel summary (always shown, even if the save is cancelled)
    output.print_md('---')
    output.print_md('## Link Audit -- {0} link(s)'.format(len(link_data)))
    output.print_md(u'| ' + u' | '.join(_EXPORT_COLS) + u' |')
    output.print_md(u'|' + u'---|' * len(_EXPORT_COLS))
    for ld in link_data:
        output.print_md(u'| ' + u' | '.join(_export_cells(ld)) + u' |')

    # [b] Save dialog -- CSV or HTML
    try:
        dlg = SaveFileDialog()
        dlg.Title = 'Export Link Audit'
        dlg.Filter = 'CSV file (*.csv)|*.csv|HTML report (*.html)|*.html'
        dlg.FileName = 'link_audit'
        if not dlg.ShowDialog():
            output.print_md('**[SKIP] Export not saved (dialog cancelled).**')
            return
        out_path = dlg.FileName
        if out_path.lower().endswith('.html'):
            _write_html(out_path, link_data)
        else:
            _write_csv(out_path, link_data)
        output.print_md('**[OK] Exported to:** `{0}`'.format(out_path))
        TaskDialog.Show('Link Manager -- Export', 'Saved:\n' + out_path)
    except Exception:
        output.print_md('**[ERROR] Export failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Link Manager')
    # Which copy of this file is Revit actually running? There are worktrees
    # under the extension search path holding older copies of this same
    # bundle, so "the fix did not work" and "the fix was never loaded" look
    # identical without this line.
    try:
        output.print_md('`v1.3.0.0 | running: {0}`'.format(os.path.abspath(__file__)))  # noqa: F821
    except Exception:
        output.print_md('`v1.3.0.0 | running: <path unavailable>`')

    # [1a] Collect worksets first (empty dict if not workshared) -- the grid's
    #      editable Workset column needs the names to build its dropdowns.
    workset_dict = {}
    if doc.IsWorkshared:
        try:
            workset_dict = get_user_worksets(doc, output)
        except Exception:
            workset_dict = {}
    workset_names = sorted(workset_dict.keys())

    # [1b] Collect current links
    output.print_md('**[1] Collecting links...**')
    try:
        link_data = _build_link_data_list(workset_names)
    except Exception as ex:
        output.print_md('**[ERROR] [1] Failed to collect links:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Link Manager', 'Failed to collect links:\n' + str(ex))
        return

    if not link_data:
        output.print_md('**[SKIP] No RVT links found in this document.**')
        TaskDialog.Show('Link Manager', 'No RVT links in this document.')
        return
    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} link(s) found'.format(len(link_data)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_LinkManagerWindow(link_data, workset_dict)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Link Manager', 'UI failed:\n' + str(ex))
        return

    # [3] Did the user pick anything?
    if window.result_action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    action = window.result_action
    ids    = list(window.result_ids)

    if action == 'apply_levels':
        output.print_md('**[3] Action:** `apply_levels` on **{0}** link(s)'.format(
            len(window.result_level_changes)))
    elif action == 'apply_worksets':
        output.print_md('**[3] Action:** `apply_worksets` on **{0}** link(s)'.format(
            len(window.result_workset_changes)))
    elif action == 'site_audit':
        output.print_md('**[3] Action:** `site_audit`')
    else:
        output.print_md('**[3] Action:** `{0}` on **{1}** link(s)'.format(action, len(ids)))

    # [4] Dispatch -- every branch sets (ok, fail, errors) or returns early.
    if action in ('reload', 'reload_all'):
        ok, fail, errors = _do_reload(ids)
    elif action == 'unload':
        ok, fail, errors = _do_unload(ids)
    elif action == 'remove':
        confirm = TaskDialog.Show(
            'Link Manager -- Confirm Remove',
            'Remove {0} link(s) from the document?\n\n'
            '{1}\n\n'
            'This deletes the link types and all their placed instances.\n'
            'Use Unload instead if you might want them back later.'.format(
                len(ids), _remove_name_list(ids, link_data)),
            TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        )
        if confirm != TaskDialogResult.Yes:
            output.print_md('**[SKIP] Remove cancelled at confirm dialog.**')
            return
        ok, fail, errors = _do_remove(ids)
    elif action == 'set_workset':
        ws_name = window.result_workset_name
        ws_id   = workset_dict.get(ws_name)
        if ws_id is None:
            output.print_md('**[ERROR] Workset "{0}" not found.**'.format(ws_name))
            TaskDialog.Show('Link Manager', 'Workset not found: ' + str(ws_name))
            return
        output.print_md('**Target workset:** `{0}`'.format(ws_name))
        ok, fail, errors = _do_change_workset(ids, ws_id)
    elif action == 'apply_worksets':
        # Per-row grid edits. No confirm gate -- moving a link between
        # worksets changes no geometry, and it is one undoable transaction.
        workset_changes = window.result_workset_changes
        output.print_md('**Target workset(s):** `{0}`'.format(
            ', '.join(sorted(set(workset_changes.values())))))
        ok, fail, errors = _do_change_worksets(workset_changes, workset_dict)
    elif action in ('pin', 'unpin'):
        ok, fail, errors = _do_set_pinned(ids, action == 'pin')
    elif action == 'repath':
        # Open the Bulk Repath sub-dialog seeded with the ticked links. The
        # dialog does all path find/replace + resolve checks in pure Python
        # (no Revit writes); only resolvable changes come back to be written.
        id_set = set(ids)
        rp_specs = [(ld.Id, ld.Name, ld.Path, ld.PathStatus)
                    for ld in link_data if ld.Id in id_set]
        try:
            rp_win = OA_RepathWindow(rp_specs)
            rp_win.ShowDialog()
        except Exception:
            output.print_md('**[ERROR] Repath dialog failed to load:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            return

        if not rp_win.result_apply:
            output.print_md('**[SKIP] Repath cancelled (no changes applied).**')
            return
        changes = list(rp_win.result_changes)
        if not changes:
            output.print_md('**[SKIP] Repath -- nothing resolvable to apply.**')
            return
        output.print_md('**Repath:** applying **{0}** resolved path change(s)'.format(len(changes)))
        ok, fail, errors = _do_repath(changes)
    elif action == 'apply_levels':
        # Apply Levels re-hosts link instances vertically (moves geometry), so
        # confirm before writing -- mirrors the Remove gate. It runs as one
        # transaction, so a single Undo reverts every change.
        level_changes = window.result_level_changes
        target_levels = sorted(set(level_changes.values()))
        confirm = TaskDialog.Show(
            'Link Manager -- Confirm Apply Levels',
            'Change the associated level for {0} link(s)?\n\n'
            'Target level(s): {1}\n\n'
            'This re-hosts the links\' instances vertically (moves geometry).\n'
            'It runs as one transaction, so a single Undo reverts all changes.'.format(
                len(level_changes), ', '.join(target_levels)),
            TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        )
        if confirm != TaskDialogResult.Yes:
            output.print_md('**[SKIP] Apply Levels cancelled at confirm dialog.**')
            return
        ok, fail, errors = _do_change_levels(level_changes)
    elif action == 'export':
        # Read-only: prints its own summary + writes the chosen file, then
        # returns so the ok/fail summary block below is skipped.
        _export_report(link_data)
        return
    elif action == 'site_audit':
        # Read-only: lists or compares the shared sites of this model and its
        # links. Runs here, after the window has closed, and returns so the
        # ok/fail summary block below is skipped.
        run_site_audit(doc, output)
        return
    else:
        output.print_md('**[ERROR] Unknown action: {0}**'.format(action))
        return

    # [5] Summary
    output.print_md('---')
    output.print_md(
        '## Summary -- {0}\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK] Succeeded | {1} |\n'
        '| [ERROR] Failed | {2} |'.format(action.capitalize(), ok, fail)
    )
    if errors:
        output.print_md('**Errors:**')
        for line in errors:
            output.print_md('- {0}'.format(line))

    TaskDialog.Show(
        'Link Manager -- Done',
        '{0} complete.\n\n'
        '[OK]    Succeeded : {1}\n'
        '[FAIL]  Failed    : {2}'.format(action.capitalize(), ok, fail)
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
