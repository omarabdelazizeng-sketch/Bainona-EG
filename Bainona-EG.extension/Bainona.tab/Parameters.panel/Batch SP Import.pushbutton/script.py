# -*- coding: utf-8 -*-
"""Batch Import Shared Parameters to Multiple Revit Projects.

Automates the process of importing shared parameters into multiple Revit
projects (central or not) at once. Each parameter row carries its own UI
Group and Binding Type (Instance/Type), so a single run can mix bindings
and groups across many projects.
"""
__title__  = 'Batch SP\nImport'
__author__ = 'Omar Abdelaziz'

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

    model_path   = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(file_path)
    open_options = DB.OpenOptions()
    target_doc   = app.OpenDocumentFile(model_path, open_options)

    # Revit returns the in-memory linked-doc object when the file is already
    # loaded as a Revit Link. Transactions are illegal on linked docs.
    if target_doc.IsLinked:
        return None, 'File is loaded as a Revit Link in another open project.'
    if target_doc.IsFamilyDocument:
        try: target_doc.Close(False)
        except Exception: pass
        return None, 'File is a Family document.'
    return target_doc, None


def _import_into_doc(target_doc, param_specs, output, pb, state, total_steps,
                     file_label, update_existing=False):
    """Insert shared parameters into an already-open document.

    Returns (added_count, updated_count). Does NOT open, close, or save --
    the caller owns the document lifecycle (batch files vs. the active doc).

    Each spec in `param_specs` carries its own `categories` list (resolved
    from the user's Mapping Group on Step 3). We cache the per-group
    CategorySet for the target doc so we don't rebuild it for every spec.

    `update_existing` is accepted here so the Phase 4 update-mode contract
    is already threaded through -- the interior logic still only handles
    fresh Inserts (v1 behavior: an existing name is always skipped) until
    Phase 4 rewrites this function's existing-name branch.
    """
    added_count   = 0
    updated_count = 0
    skipped_count = 0

    # Build the existing-name set once -- O(n) instead of O(n*m)
    existing_param_names = set()
    iterator = target_doc.ParameterBindings.ForwardIterator()
    while iterator.MoveNext():
        existing_param_names.add(iterator.Key.Name)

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
    try:
        t.Start()
        for spec in param_specs:
            if pb.cancelled:
                break
            state['done'] += 1
            pb.title = 'Importing: {0}  |  {1}  ({{value}} of {{max_value}})'.format(
                file_label, spec['definition'].Name)
            pb.update_progress(state['done'], total_steps)

            sp_def     = spec['definition']
            group_name = spec.get('mapping_group', '?')
            source_cats = spec.get('categories') or []

            if sp_def.Name in existing_param_names:
                output.print_md('[SKIP] `{0}` already exists.'.format(sp_def.Name))
                skipped_count += 1
                continue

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
                    output.print_md(
                        '[OK] Added `{0}` (Group: {1}, Binding: {2}, Mapping: {3})'.format(
                            sp_def.Name, spec.get('ui_group_name', '?'),
                            spec['binding_type'], group_name))
                    added_count += 1
                else:
                    output.print_md('[ERROR] Failed to add: `{0}`'.format(sp_def.Name))
            except Exception as ex:
                output.print_md('[ERROR] `{0}`: {1}'.format(sp_def.Name, ex))
        t.Commit()
    except Exception as t_ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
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
                do_sync(target_doc, output)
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

    if added_count or updated_count:
        save_method = get_save_method(doc)
        if save_method == 'sync':
            do_sync(doc, output)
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

    # Categories from the active doc drive the category picker
    all_categories = sorted(
        [c for c in doc.Settings.Categories if c.AllowsBoundParameters],
        key=lambda x: x.Name)

    group_options = _collect_group_options()

    # ----- show wizard ----------------------------------------------------
    window = OA_BatchSPImportWindow(app, all_categories, group_options)
    window.ShowDialog()

    if window.result_action != 'run':
        return

    rvt_files      = window.result_rvt_files
    sp_file_path   = window.result_sp_file
    param_specs    = window.result_param_specs    # list[dict]
    include_active = window.result_include_active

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

    # app.SharedParametersFilename was set inside the wizard's _load_sp_file.
    # Save and restore so other tools are not affected.
    original_sp_file = app.SharedParametersFilename
    try:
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
                              total_steps, os.path.basename(file_path))
                # Realign the counter to this file's boundary so skipped files
                # or an early break inside a file don't desync the bar.
                state['done'] = (i + 1) * n_params
                pb.update_progress(state['done'], total_steps)
                if pb.cancelled:
                    cancelled = True
                    break

            if not cancelled and include_active:
                _process_active_doc(doc, param_specs, output, pb, state, total_steps)
                state['done'] = total_steps
                pb.update_progress(state['done'], total_steps)

        if cancelled:
            output.print_md('### Batch process cancelled by user.')
        else:
            output.print_md('### Batch Process Complete!')

    finally:
        try:
            app.SharedParametersFilename = original_sp_file or ''
        except Exception:
            pass


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
