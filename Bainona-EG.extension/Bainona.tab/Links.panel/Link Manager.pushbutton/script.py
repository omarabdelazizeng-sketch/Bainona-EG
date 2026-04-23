# -*- coding: utf-8 -*-
# Link Manager -- batch reload / unload / remove of Revit links
# Author: Omar Abdelaziz

__title__  = 'Link\nManager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 23.04.2026
_____________________________________________________________________
Description:

One panel to rule all Revit links. Lists every RevitLinkType in the
project, flags any whose source file is missing, and lets you Reload /
Unload / Remove them in batch -- no more click-per-link in Revit's
modal Manage Links dialog.

_____________________________________________________________________
How-To:

1. Click the button.
2. Tick the links you want to act on (or use Select All / Only Missing).
3. Click one of: Reload  |  Unload  |  Remove.
4. Check the output panel for a per-link report.

_____________________________________________________________________
Notes:

- v1 handles RVT links only. CAD / IFC / PDF / Image support is on
  the backlog (same API shape, different collector pass).
- Reload and Unload run one transaction per link, so a single failing
  link does not abort the rest.
- Remove runs as a single bulk transaction because doc.Delete already
  removes the type plus all its instances in one call.

_____________________________________________________________________
TODO:
[FEATURE] - Add CAD / IFC / PDF / Image links
[FEATURE] - "Reload from..." with file picker (LoadFrom)
[FEATURE] - Bulk path find-and-replace for relocated servers

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import traceback

from Autodesk.Revit.DB import (
    ElementId,
    FilteredElementCollector,
    RevitLinkInstance,
    RevitLinkType,
    Transaction,
)
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons, TaskDialogResult
from pyrevit import script as pyscript

from oa_utils import get_link_type_name_map
from lm_window import LinkData, OA_LinkManagerWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

# Friendly labels for the LinkedFileStatus enum
_STATUS_LABELS = {
    'Loaded'           : 'Loaded',
    'Unloaded'         : 'Unloaded',
    'NotFound'         : 'Not Found',
    'LocallyUnloaded'  : 'Locally Unloaded',
    'InClosedWorkset'  : 'In Closed Workset',
    'Invalid'          : 'Invalid',
}

def _status_label(link_type):
    """Returns a friendly status string for a RevitLinkType."""
    try:
        status = link_type.GetLinkedFileStatus()
        return _STATUS_LABELS.get(str(status), str(status))
    except Exception:
        return 'Unknown'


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
        # ModelPathUtils to turn ModelPath into a user path
        from Autodesk.Revit.DB import ModelPathUtils
        path_str = ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
        # Workshared centrals live on the server -- os.path.exists only works
        # for file-backed paths, so treat cloud / BIM360 paths as 'Unknown'.
        if not path_str:
            return ('', 'Unknown')
        if path_str.lower().startswith(('bim 360://', 'autodesk docs://', 'rsn://')):
            return (path_str, 'Unknown')
        if os.path.exists(path_str):
            return (path_str, 'OK')
        return (path_str, 'Missing')
    except Exception:
        return ('', 'Unknown')


def _instance_count(link_type_id):
    """Returns the number of RevitLinkInstances that reference this type."""
    try:
        all_inst = (FilteredElementCollector(doc)
                    .OfClass(RevitLinkInstance)
                    .ToElements())
        return sum(1 for inst in all_inst if inst.GetTypeId() == link_type_id)
    except Exception:
        return 0


def _build_link_data_list():
    """
    Collects every non-nested RevitLinkType and wraps each in a LinkData.
    Uses oa_utils.get_link_type_name_map for the name lookup.
    """
    name_map = get_link_type_name_map(doc, output)

    link_types = (FilteredElementCollector(doc)
                  .OfClass(RevitLinkType)
                  .ToElements())

    items = []
    for lt in link_types:
        if lt.IsNestedLink:
            continue  # nested links are managed by their parent type

        id_val  = lt.Id.IntegerValue
        name    = name_map.get(id_val, '<unknown id {0}>'.format(id_val))
        status  = _status_label(lt)
        path, path_status = _resolve_path(lt)
        count   = _instance_count(lt.Id)

        items.append(LinkData(id_val, name, status, path_status, path, count))

    # Sort: missing first, then by name
    items.sort(key=lambda it: (it.PathStatus != 'Missing', it.Name.lower()))
    return items


# =============================================================================
# STEP 3 -- ACTIONS (per-link transactions)
# =============================================================================

def _do_reload(link_ids):
    """
    Reloads each selected link in its own transaction.
    Returns (ok_count, fail_count, error_lines).
    """
    ok       = 0
    fail     = 0
    errors   = []

    for raw_id in link_ids:
        eid  = ElementId(raw_id)
        lt   = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        try:
            name = lt.Name
        except Exception:
            name = 'id {0}'.format(raw_id)

        # The transaction try owns ONLY the Start/Reload/Commit calls.
        # Result-object parsing happens after -- otherwise a future API
        # rename would make successful reloads look like failures.
        t      = Transaction(doc, 'Link Manager -- Reload {0}'.format(name))
        result = None
        try:
            t.Start()
            result = lt.Reload()
            t.Commit()
        except Exception as ex:
            if t.HasStarted():
                try: t.RollBack()
                except Exception: pass
            fail += 1
            errors.append('{0}: {1}'.format(name, str(ex)))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Reload failed: {0} -- {1}'.format(name, str(ex)))
            continue

        # Parse the LinkLoadResult defensively -- the property name has
        # differed between API versions (.Result vs .LoadResult), so try
        # both before giving up.
        load_state = 'Unknown'
        if result is not None:
            for attr in ('Result', 'LoadResult'):
                try:
                    load_state = str(getattr(result, attr))
                    break
                except Exception:
                    continue

        if load_state == 'LinkLoaded':
            ok += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Reloaded: {0}'.format(name))
        else:
            fail += 1
            errors.append('{0}: {1}'.format(name, load_state))
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Reload returned {0}: {1}'.format(load_state, name))

    return ok, fail, errors


def _do_unload(link_ids):
    """
    Unloads each selected link in its own transaction.
    Returns (ok_count, fail_count, error_lines).
    """
    ok     = 0
    fail   = 0
    errors = []

    for raw_id in link_ids:
        eid  = ElementId(raw_id)
        lt   = doc.GetElement(eid)
        if lt is None:
            fail += 1
            errors.append('id {0}: not found in document'.format(raw_id))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: not found in document'.format(raw_id))
            continue

        try:
            name = lt.Name
        except Exception:
            name = 'id {0}'.format(raw_id)

        t = Transaction(doc, 'Link Manager -- Unload {0}'.format(name))
        try:
            t.Start()
            lt.Unload(None)
            t.Commit()
            ok += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Unloaded: {0}'.format(name))
        except Exception as ex:
            if t.HasStarted():
                try: t.RollBack()
                except Exception: pass
            fail += 1
            errors.append('{0}: {1}'.format(name, str(ex)))
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Unload failed: {0} -- {1}'.format(name, str(ex)))

    return ok, fail, errors


def _do_remove(link_ids):
    """
    Deletes selected link types (and their instances) in a single bulk
    transaction. Returns (ok_count, fail_count, error_lines).
    """
    # Resolve names up-front for logging -- the element is gone after Delete
    id_name_pairs = []
    for raw_id in link_ids:
        eid = ElementId(raw_id)
        lt  = doc.GetElement(eid)
        if lt is None:
            id_name_pairs.append((eid, None, 'not found in document'))
            continue
        try:
            name = lt.Name
        except Exception:
            name = 'id {0}'.format(raw_id)
        id_name_pairs.append((eid, name, None))

    t = Transaction(doc, 'Link Manager -- Remove links')
    try:
        t.Start()
        ok       = 0
        fail     = 0
        errors   = []
        for eid, name, pre_error in id_name_pairs:
            if pre_error is not None:
                fail += 1
                errors.append('{0}: {1}'.format(eid.IntegerValue, pre_error))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] id {0}: {1}'.format(eid.IntegerValue, pre_error))
                continue
            try:
                doc.Delete(eid)
                ok += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] Removed: {0}'.format(name))
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(name, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] Remove failed: {0} -- {1}'.format(name, str(ex)))
        t.Commit()
        return ok, fail, errors
    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Remove transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(id_name_pairs), [str(ex)]


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Link Manager')

    # [1] Collect current links
    output.print_md('**[1] Collecting links...**')
    try:
        link_data = _build_link_data_list()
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
        window = OA_LinkManagerWindow(link_data)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Link Manager', 'UI failed:\n' + str(ex))
        return

    # [3] Did the user pick anything?
    if window.result_action is None or not window.result_ids:
        output.print_md('**[SKIP] User cancelled.**')
        return

    action = window.result_action
    ids    = list(window.result_ids)
    output.print_md('**[3] Action:** `{0}` on **{1}** link(s)'.format(action, len(ids)))

    # [4] Dispatch
    if action == 'reload':
        ok, fail, errors = _do_reload(ids)
    elif action == 'unload':
        ok, fail, errors = _do_unload(ids)
    elif action == 'remove':
        # Confirm before deleting -- this one is destructive
        confirm = TaskDialog.Show(
            'Link Manager -- Confirm Remove',
            'Remove {0} link(s) from the document?\n\n'
            'This deletes the link types and all their placed instances.\n'
            'Use Unload instead if you might want them back later.'.format(len(ids)),
            TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        )
        if confirm != TaskDialogResult.Yes:
            output.print_md('**[SKIP] Remove cancelled at confirm dialog.**')
            return
        ok, fail, errors = _do_remove(ids)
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
    main()
