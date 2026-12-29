# -*- coding: utf-8 -*-
"""Version = 1.0.1.0
Date    = 26.10.2026
_____________________________________________________________________
Description:

Batch Import Shared Parameters to Multiple Revit Projects.

Automates the process of importing shared parameters into multiple Revit
projects (central or not) at once. Each parameter row carries its own UI
Group and Binding Type (Instance/Type), so a single run can mix bindings
and groups across many projects.

4-step wizard (Projects - Parameters - Categories - Review & Run). Targets
are .rvt/.rte files and/or the active document, processed in place. Also:
named unlimited mapping groups, a Review & Run summary step, save/load JSON
configs (embedded definitions when the SP file is gone), an opt-in
update-existing mode (union categories on same-GUID parameters) and a
recently-used SP files list.

How-To: To edit a shared parameter file without Revit model writes, click 'Edit SP file…' in the Parameters step.

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [08.12.2026] 1.0.1.0 -- FIX (confirmed live, Revit 2023). An invalid shared-parameter file shows "Could not open" instead of stopping the tool; your SP-file setting is restored on every exit; an unreadable parameter binding is skipped with a warning; a mapping group keeps its categories when none of its rows is ticked.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them. "pending test" marks a release
not yet confirmed in Revit.
On 26.10.2026 the whole history below was REPLAYED under that rule; this tool
had no version before. "(was vN.N)" is the old label, which the commits, PRs,
CHANGELOG and TEST_CASES.md still use for that release.

- [22.11.2026] pending test -- FEATURE. Shared Parameter File Editor: open, edit groups and parameters in a grid, find/replace, safe atomic save with backup, round-trip preserving file encoding and column format.
- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme. Your shared-parameter file setting
  is restored on every exit (it was read after the wizard had already changed it); one file that
  fails to open no longer stops the batch; family documents are refused; an Untitled active
  document is not saved; Select All/None act on the filtered rows only; Add Folder skips
  .0001.rvt backups; sync comment says Batch SP Import.
- [17.07.2026] pending test -- FEATURE (was v2.0). Named unlimited mapping groups, a Review & Run
                               step, .rte templates and the active document as targets, per-row
                               Vary, opt-in update-existing mode, JSON config save/load, recent
                               SP files and embedded-definition SP file regeneration. The window
                               opens (a launch crash in the Vary column was fixed the same day),
                               but no import run has been confirmed in Revit yet.
- [05.05.2026] 1.0.0.0 -- Initial release (was v1.0). Imports shared parameters into many
                          projects in one run. The May 2026 build-up (WPF window, 3-step wizard,
                          per-parameter UI Group / Binding, mapping groups, progress bar) is
                          counted as this one release.

_____________________________________________________________________
"""
__title__  = 'Batch SP\nImport'
__author__ = 'Omar Abdelaziz'

from bainona.ids import id_int
from bainona.transactions import commit, safe_rollback
import os
import clr

from pyrevit import forms, script, DB
from Autodesk.Revit.DB import Transaction

from oa_utils import get_save_method, do_save, do_sync, progress_bar
from bsi_window   import OA_BatchSPImportWindow

app   = __revit__.Application         # noqa: F821
uidoc = __revit__.ActiveUIDocument    # noqa: F821


def _collect_group_options():
    """Build {label_str: ForgeTypeId} from DB.GroupTypeId static properties."""
    group_options = {}
    if not hasattr(DB, 'GroupTypeId'):
        return group_options
    group_type_clr = clr.GetClrType(DB.GroupTypeId)
    for prop in group_type_clr.GetProperties():
        try:
            forge_id = prop.GetValue(None, None)
            label    = DB.LabelUtils.GetLabelForGroup(forge_id)
            if label:
                group_options[label] = forge_id
        except Exception:
            pass
    return group_options


def _open_target(file_path):
    """Open a .rvt; return (doc, skip_reason_or_None). Caller closes the doc."""
    if not os.access(file_path, os.W_OK):
        return None, 'File is read-only -- cannot save after import.'

    try:
        model_path   = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(file_path)
        open_options = DB.OpenOptions()
        target_doc   = app.OpenDocumentFile(model_path, open_options)
    except Exception as ex:
        return None, 'Open failed: {0}'.format(ex)

    # Revit returns the in-memory linked-doc object when the file is already
    # loaded as a Revit Link. Transactions are illegal on linked docs.
    if target_doc.IsLinked:
        return None, 'File is loaded as a Revit Link in another open project.'
    if target_doc.IsFamilyDocument:
        try: target_doc.Close(False)
        except Exception: pass
        return None, 'File is a Family document.'
    return target_doc, None


def _scan_existing_bindings(target_doc, output=None):
    """Scan the target doc's ParameterBindings once (O(n) instead of O(n*m)).

    Returns {param_name: {'definition': Definition, 'binding': ElementBinding,
    'guid': lowercase_str_or_None}}. `guid` is None for project parameters
    (no backing SharedParameterElement) or when the lookup fails -- those
    can never match an incoming shared parameter's GUID, so update mode
    always reports them as a [CONFLICT] rather than silently rebinding a
    different definition.
    """
    existing   = {}
    unreadable = 0
    iterator = target_doc.ParameterBindings.ForwardIterator()
    while iterator.MoveNext():
        # A binding left by a rolled-back change can throw "The referenced
        # object is not valid" on d.Name -- skip that entry, keep scanning.
        try:
            d       = iterator.Key
            binding = iterator.Current
            name    = d.Name
        except Exception:
            unreadable += 1
            continue
        guid = None
        try:
            elem = target_doc.GetElement(d.Id)
            if isinstance(elem, DB.SharedParameterElement):
                guid = str(elem.GuidValue).lower()
        except Exception:
            guid = None
        existing[name] = {'definition': d, 'binding': binding, 'guid': guid}
    if unreadable and output is not None:
        output.print_md('[WARN] Skipped {0} unreadable parameter binding(s) in this document. '
                        'If this repeats, close and reopen the file.'.format(unreadable))
    return existing


def _import_into_doc(target_doc, param_specs, output, pb, state, total_steps,
                     file_label, update_existing=False):
    """Insert (or, in update mode, ReInsert) shared parameters into an
    already-open document.

    Returns (added_count, updated_count). Does NOT open, close, or save --
    the caller owns the document lifecycle (batch files vs. the active doc).

    Each spec in `param_specs` carries its own `categories` list (resolved
    from the user's Mapping Group on Step 3). We cache the per-group
    CategorySet for the target doc so we don't rebuild it for every spec.
    """
    added_count   = 0
    updated_count = 0
    skipped_count = 0

    existing_bindings = _scan_existing_bindings(target_doc, output)

    # Per-mapping-group CategorySet cache, populated lazily as we see
    # each spec. Categories are resolved against the *target* doc, since
    # Category objects are doc-bound.
    cat_set_cache = {}

    def _get_cat_set(group_name, source_cats):
        cs = cat_set_cache.get(group_name)
        if cs is not None:
            return cs
        cs = app.Create.NewCategorySet()
        for c in source_cats:
            target_cat = DB.Category.GetCategory(target_doc, c.Id)
            if target_cat:
                cs.Insert(target_cat)
        cat_set_cache[group_name] = cs
        return cs

    t = Transaction(target_doc, 'Batch Import Shared Parameters')
    success_messages = []
    try:
        t.Start()
        for spec in param_specs:
            if pb.cancelled:
                break
            state['done'] += 1
            pb.title = 'Importing: {0}  |  {1}  ({{value}} of {{max_value}})'.format(
                file_label, spec['definition'].Name)
            pb.update_progress(state['done'], total_steps)

            sp_def      = spec['definition']
            group_name  = spec.get('mapping_group', '?')
            source_cats = spec.get('categories') or []

            entry = existing_bindings.get(sp_def.Name)

            # ----- existing parameter of this name -------------------------
            if entry is not None:
                if not update_existing:
                    output.print_md('[SKIP] `{0}` already exists.'.format(sp_def.Name))
                    skipped_count += 1
                    continue

                incoming_guid = str(sp_def.GUID).lower()
                if entry['guid'] != incoming_guid:
                    output.print_md(
                        '[CONFLICT] `{0}` exists with a different GUID (or project '
                        'parameter). Skipped.'.format(sp_def.Name))
                    skipped_count += 1
                    continue

                old_binding   = entry['binding']
                existing_kind = 'Instance' if isinstance(old_binding, DB.InstanceBinding) else 'Type'

                # Union CategorySet: keep every existing category, add any
                # newly-requested one that isn't already there. Compare by
                # id_int(Id) -- CategorySet.Contains() is flaky in
                # IronPython interop.
                new_cat_set  = app.Create.NewCategorySet()
                existing_ids = set()
                for c in old_binding.Categories:
                    new_cat_set.Insert(c)
                    existing_ids.add(id_int(c.Id))
                n_new = 0
                for c in source_cats:
                    target_cat = DB.Category.GetCategory(target_doc, c.Id)
                    if target_cat and id_int(target_cat.Id) not in existing_ids:
                        new_cat_set.Insert(target_cat)
                        existing_ids.add(id_int(target_cat.Id))
                        n_new += 1

                if n_new == 0:
                    output.print_md(
                        '[SKIP unchanged] `{0}` -- already bound to every requested category.'.format(
                            sp_def.Name))
                    skipped_count += 1
                    continue

                # Always rebuild with the EXISTING binding kind -- ReInsert can
                # flip Instance<->Type and orphan values on an already-bound
                # parameter. The user's requested kind is only honored on a
                # fresh Insert (see below).
                if existing_kind == 'Instance':
                    new_binding = app.Create.NewInstanceBinding(new_cat_set)
                else:
                    new_binding = app.Create.NewTypeBinding(new_cat_set)

                try:
                    success = target_doc.ParameterBindings.ReInsert(
                        entry['definition'], new_binding, spec['ui_group_id'])
                    if success:
                        success_messages.append('[UPDATED cats +{0}] `{1}`'.format(n_new, sp_def.Name))
                        updated_count += 1
                    else:
                        output.print_md('[ERROR] ReInsert returned False for `{0}`'.format(sp_def.Name))
                except Exception as ex:
                    output.print_md('[ERROR] `{0}`: {1}'.format(sp_def.Name, ex))
                    continue

                if spec['binding_type'] != existing_kind:
                    output.print_md(
                        '[WARN] `{0}` binding type mismatch -- kept existing {1}.'.format(
                            sp_def.Name, existing_kind))
                continue

            # ----- fresh insert (no existing binding with this name) -------
            cat_set = _get_cat_set(group_name, source_cats)
            if cat_set.IsEmpty:
                output.print_md(
                    '[SKIP] `{0}` -- mapping group "{1}" has no categories that map to this document.'.format(
                        sp_def.Name, group_name))
                skipped_count += 1
                continue

            if spec['binding_type'] == 'Instance':
                binding = app.Create.NewInstanceBinding(cat_set)
            else:
                binding = app.Create.NewTypeBinding(cat_set)

            try:
                success = target_doc.ParameterBindings.Insert(
                    sp_def, binding, spec['ui_group_id'])
                if success:
                    success_messages.append(
                        '[OK] Added `{0}` (Group: {1}, Binding: {2}, Mapping: {3})'.format(
                            sp_def.Name, spec.get('ui_group_name', '?'),
                            spec['binding_type'], group_name))
                    added_count += 1

                    # Vary-by-group only makes sense on Instance bindings --
                    # SetAllowVaryBetweenGroups throws on a Type binding.
                    if spec['binding_type'] == 'Instance' and spec.get('vary_by_group'):
                        try:
                            sp_elem = DB.SharedParameterElement.Lookup(target_doc, sp_def.GUID)
                            if sp_elem is not None:
                                sp_elem.GetDefinition().SetAllowVaryBetweenGroups(target_doc, True)
                        except Exception as vex:
                            output.print_md(
                                '[WARN] Vary-by-group failed for `{0}`: {1}'.format(sp_def.Name, vex))
                    elif spec.get('vary_by_group') and spec['binding_type'] != 'Instance':
                        output.print_md(
                            '[WARN] `{0}` vary-by-group ignored (Type binding).'.format(sp_def.Name))
                else:
                    output.print_md('[ERROR] Failed to add: `{0}`'.format(sp_def.Name))
            except Exception as ex:
                output.print_md('[ERROR] `{0}`: {1}'.format(sp_def.Name, ex))
        commit(t)
        for message in success_messages:
            output.print_md(message)
    except Exception as t_ex:
        safe_rollback(t)
        raise t_ex

    return added_count, updated_count


def _process_file(file_path, param_specs, output, pb, state, total_steps,
                  file_label, update_existing=False):
    """Open file, insert shared parameters, save/sync, close.

    Returns (added_count, updated_count).
    """
    output.print_md('### Processing: {0}'.format(os.path.basename(file_path)))

    target_doc, skip = _open_target(file_path)
    if skip:
        output.print_md('[SKIP] {0}'.format(skip))
        return 0, 0
    if target_doc is None:
        return 0, 0

    added_count   = 0
    updated_count = 0
    try:
        added_count, updated_count = _import_into_doc(
            target_doc, param_specs, output, pb, state, total_steps,
            file_label, update_existing=update_existing)

        if added_count or updated_count:
            save_method = get_save_method(target_doc)
            if save_method == 'sync':
                do_sync(target_doc, output, 'Batch SP Import -- Bainona-EG')
            else:
                do_save(target_doc)
                output.print_md('[OK] Saved local model.')
        else:
            output.print_md('[WARN] No new parameters added (all skipped or failed). Model not saved.')

    except Exception as e:
        output.print_md('[ERROR] Critical error processing {0}: {1}'.format(
            os.path.basename(file_path), e))
    finally:
        try:
            target_doc.Close(False)
        except Exception:
            pass

    return added_count, updated_count


def _process_active_doc(doc, param_specs, output, pb, state, total_steps,
                        update_existing=False):
    """Import shared parameters into the already-open active document in
    place, then save/sync. The document is left open (Family Reloader
    `process_open_doc` precedent -- do NOT close a doc we don't own).

    Returns (added_count, updated_count).
    """
    output.print_md('### Processing: {0} (active document)'.format(
        doc.Title or 'Untitled'))

    added_count, updated_count = _import_into_doc(
        doc, param_specs, output, pb, state, total_steps,
        'Active document', update_existing=update_existing)

    if (added_count or updated_count) and not doc.PathName:
        output.print_md('[NOTE] Parameters added to the active document, '
                        'which has never been saved -- save it yourself.')
    elif added_count or updated_count:
        save_method = get_save_method(doc)
        if save_method == 'sync':
            do_sync(doc, output, 'Batch SP Import -- Bainona-EG')
        else:
            do_save(doc)
        output.print_md('[OK] Saved active document.')
    else:
        output.print_md('[WARN] No new parameters added to the active document. Not saved.')

    return added_count, updated_count


def main():
    if not uidoc:
        forms.alert('Please open a Revit project first.', exitscript=True)
        return

    doc = uidoc.Document
    if doc.IsFamilyDocument:
        forms.alert('Open a project (not a family) first.', exitscript=True)
        return

    # Categories from the active doc drive the category picker
    all_categories = sorted(
        [c for c in doc.Settings.Categories if c.AllowsBoundParameters],
        key=lambda x: x.Name)

    group_options = _collect_group_options()

    # The user's own shared-parameter file setting. Read BEFORE the wizard:
    # the wizard itself switches app.SharedParametersFilename while browsing
    # (bsi_window._load_sp_file, bsi_config.write_embedded_sp_file), so reading
    # it afterwards would "restore" the wizard's value instead of the user's.
    user_sp_file = app.SharedParametersFilename

    # One finally restores the setting on every exit: cancel, a wizard
    # crash, the SP File Editor loop and the run itself.
    try:
        # ----- show wizard ----------------------------------------------------
        while True:
            window = OA_BatchSPImportWindow(app, all_categories, group_options)
            window.ShowDialog()

            if window.result_action == 'edit_sp_file':
                target_sp = getattr(window, '_sp_path', None) or user_sp_file
                from spf_window import OA_SPFileEditorWindow
                editor = OA_SPFileEditorWindow(app, initial_file=target_sp)
                editor.ShowDialog()
                continue

            if window.result_action != 'run':
                return

            break

        rvt_files       = window.result_rvt_files
        sp_file_path    = window.result_sp_file
        param_specs     = window.result_param_specs    # list[dict]
        include_active  = window.result_include_active
        update_existing = window.result_update_existing

        # ----- report header --------------------------------------------------
        output = script.get_output()
        output.print_md('# Batch Shared Parameter Import Report')
        output.print_md('**SP File:** `{0}`'.format(sp_file_path))
        output.print_md('**Parameters:** {0}'.format(len(param_specs)))

        # The active document can never be batch-opened -- Revit already holds
        # it locked, and OpenDocumentFile() on its own path would either fail or
        # hand back a second, desynced Document object. Always drop it from the
        # file list; _process_active_doc() handles it in place when opted in.
        doc_path      = doc.PathName
        doc_path_norm = os.path.normcase(os.path.normpath(doc_path)) if doc_path else None
        filtered_files = []
        for fp in rvt_files:
            if doc_path_norm and os.path.normcase(os.path.normpath(fp)) == doc_path_norm:
                if include_active:
                    output.print_md('[SKIP] {0} is the active document; handled in place.'.format(
                        os.path.basename(fp)))
                else:
                    output.print_md('[SKIP] {0} is currently open in Revit.'.format(
                        os.path.basename(fp)))
                continue
            filtered_files.append(fp)
        rvt_files = filtered_files

        # Per-mapping-group category breakdown (one line per group in use).
        seen_groups = []
        group_cats  = {}
        group_count = {}
        for spec in param_specs:
            gname = spec.get('mapping_group', '?')
            if gname not in group_cats:
                seen_groups.append(gname)
                group_cats[gname]  = [c.Name for c in (spec.get('categories') or [])]
                group_count[gname] = 0
            group_count[gname] += 1
        for gname in seen_groups:
            cats_str = ', '.join(group_cats[gname]) if group_cats[gname] else '(none)'
            output.print_md('**{0}** ({1} param(s)): {2}'.format(
                gname, group_count[gname], cats_str))
        output.print_md('---')

        # ----- progress bar ---------------------------------------------------
        # One flat bar across files x parameters; the title shows the current file
        # and parameter, the bar advances 1..(files * params).
        n_params    = max(1, len(param_specs))
        total_steps = (len(rvt_files) + (1 if include_active else 0)) * n_params
        cancelled   = False

        # Point Revit at the chosen SP file for the run; the outer finally
        # puts the user's own setting (read before the wizard) back.
        app.SharedParametersFilename = sp_file_path

        with progress_bar('Importing shared parameters') as pb:
            pb.update_progress(0, total_steps)
            state = {'done': 0}
            for i, file_path in enumerate(rvt_files):
                if pb.cancelled:
                    cancelled = True
                    output.print_md('### Cancelled before processing `{0}`.'.format(
                        os.path.basename(file_path)))
                    break
                _process_file(file_path, param_specs, output, pb, state,
                              total_steps, os.path.basename(file_path),
                              update_existing=update_existing)
                # Realign the counter to this file's boundary so skipped files
                # or an early break inside a file don't desync the bar.
                state['done'] = (i + 1) * n_params
                pb.update_progress(state['done'], total_steps)
                if pb.cancelled:
                    cancelled = True
                    break

            if not cancelled and include_active:
                _process_active_doc(doc, param_specs, output, pb, state, total_steps,
                                    update_existing=update_existing)
                state['done'] = total_steps
                pb.update_progress(state['done'], total_steps)

        if cancelled:
            output.print_md('### Batch process cancelled by user.')
        else:
            output.print_md('### Batch Process Complete!')

    finally:
        _restore_sp_file(user_sp_file)


def _restore_sp_file(path):
    """Put the user's shared-parameter file setting back (best effort)."""
    try:
        app.SharedParametersFilename = path or ''
    except Exception:
        pass


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
