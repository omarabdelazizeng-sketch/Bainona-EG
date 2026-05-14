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

from oa_utils import get_save_method, do_save, do_sync
from bsi_window   import OA_BatchSPImportWindow
from bsi_progress import OA_BSIProgressWindow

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


def _process_file(file_path, param_specs, selected_cats, output, progress):
    """Open file, insert shared parameters, save. Returns added_count.

    param_specs: list[dict] with definition / ui_group_id / binding_type.
    """
    output.print_md('### Processing: {0}'.format(os.path.basename(file_path)))

    target_doc, skip = _open_target(file_path)
    if skip:
        output.print_md('[SKIP] {0}'.format(skip))
        return 0
    if target_doc is None:
        return 0

    added_count   = 0
    skipped_count = 0
    try:
        # Map selected categories to the target doc
        cat_set = app.Create.NewCategorySet()
        for c in selected_cats:
            target_cat = DB.Category.GetCategory(target_doc, c.Id)
            if target_cat:
                cat_set.Insert(target_cat)
        if cat_set.IsEmpty:
            output.print_md('[ERROR] Could not map selected categories to target document. Skipping.')
            return 0

        # Build the existing-name set once -- O(n) instead of O(n*m)
        existing_param_names = set()
        iterator = target_doc.ParameterBindings.ForwardIterator()
        while iterator.MoveNext():
            existing_param_names.add(iterator.Key.Name)

        t = Transaction(target_doc, 'Batch Import Shared Parameters')
        try:
            t.Start()
            n_specs = len(param_specs)
            for i, spec in enumerate(param_specs):
                if progress is not None:
                    progress.set_param(i, spec['definition'].Name)
                    progress.pump()
                    if progress.is_cancelled:
                        break

                sp_def = spec['definition']
                if sp_def.Name in existing_param_names:
                    output.print_md('[SKIP] `{0}` already exists.'.format(sp_def.Name))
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
                            '[OK] Added `{0}` (Group: {1}, Binding: {2})'.format(
                                sp_def.Name, spec.get('ui_group_name', '?'),
                                spec['binding_type']))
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

        if added_count > 0:
            save_method = get_save_method(target_doc)
            if save_method == 'sync':
                if progress is not None: progress.set_status('Syncing to central...')
                do_sync(target_doc, output)
            else:
                if progress is not None: progress.set_status('Saving...')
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

    return added_count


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

    rvt_files     = window.result_rvt_files
    sp_file_path  = window.result_sp_file
    param_specs   = window.result_param_specs    # list[dict]
    selected_cats = window.result_categories

    # ----- report header --------------------------------------------------
    output = script.get_output()
    output.print_md('# Batch Shared Parameter Import Report')
    output.print_md('**SP File:** `{0}`'.format(sp_file_path))
    output.print_md('**Categories:** {0}'.format(', '.join([c.Name for c in selected_cats])))
    output.print_md('**Parameters:** {0}'.format(len(param_specs)))
    output.print_md('---')

    # ----- progress window ------------------------------------------------
    progress = OA_BSIProgressWindow(n_files=len(rvt_files), n_params=len(param_specs))
    progress.Show()
    progress.pump()

    # app.SharedParametersFilename was set inside the wizard's _load_sp_file.
    # Save and restore so other tools are not affected.
    original_sp_file = app.SharedParametersFilename
    try:
        app.SharedParametersFilename = sp_file_path

        for i, file_path in enumerate(rvt_files):
            progress.set_file(i, os.path.basename(file_path))
            progress.pump()
            if progress.is_cancelled:
                output.print_md('### Cancelled before processing `{0}`.'.format(
                    os.path.basename(file_path)))
                break
            _process_file(file_path, param_specs, selected_cats, output, progress)

        if progress.is_cancelled:
            output.print_md('### Batch process cancelled by user.')
        else:
            output.print_md('### Batch Process Complete!')

    finally:
        try:
            app.SharedParametersFilename = original_sp_file or ''
        except Exception:
            pass
        progress.close_window()


if __name__ == '__main__':
    main()
