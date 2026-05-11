# -*- coding: utf-8 -*-
"""Batch Import Shared Parameters to Multiple Revit Projects.

Automates the process of importing shared parameters into multiple Revit projects
(central or not) at once.
"""
__title__ = 'Batch SP\nImport'
__author__ = 'Omar Abdelaziz'

import os
import clr

from pyrevit import forms, script, DB
from Autodesk.Revit.DB import Transaction
from oa_utils import get_save_method, do_save, do_sync
from bsi_window import OA_BatchSPImportWindow

app   = __revit__.Application         # noqa: F821
uidoc = __revit__.ActiveUIDocument    # noqa: F821


def main():
    if not uidoc:
        forms.alert('Please open a Revit project first.', exitscript=True)
        return

    doc = uidoc.Document

    # Categories from the active doc -- drives the category picker in the window
    all_categories = sorted(
        [c for c in doc.Settings.Categories if c.AllowsBoundParameters],
        key=lambda x: x.Name)

    # UI Group options: enumerate GroupTypeId static properties dynamically
    group_options = {}
    if hasattr(DB, 'GroupTypeId'):
        group_type_clr = clr.GetClrType(DB.GroupTypeId)
        for prop in group_type_clr.GetProperties():
            try:
                forge_id = prop.GetValue(None, None)
                label = DB.LabelUtils.GetLabelForGroup(forge_id)
                if label:
                    group_options[label] = forge_id
            except Exception:
                pass

    window = OA_BatchSPImportWindow(app, all_categories, group_options)
    window.ShowDialog()

    if window.result_action != 'run':
        return

    rvt_files         = window.result_rvt_files
    sp_file_path      = window.result_sp_file
    selected_sps      = window.result_parameters   # list[ExternalDefinition]
    selected_cats     = window.result_categories   # list[Category]
    binding_type      = window.result_binding_type
    selected_group_id = window.result_group_id

    output = script.get_output()
    output.print_md('# Batch Shared Parameter Import Report')
    output.print_md('**Binding Type:** {0}'.format(binding_type))
    output.print_md('**Categories:** {0}'.format(', '.join([c.Name for c in selected_cats])))
    output.print_md('---')

    # app.SharedParametersFilename is already set to sp_file_path from the window's
    # _load_sp_file call. Capture and restore the original in the finally block.
    original_sp_file = app.SharedParametersFilename
    try:
        # Ensure it's set (in case user changed something between window close and here)
        app.SharedParametersFilename = sp_file_path

        for file_path in rvt_files:
            output.print_md('### Processing: {0}'.format(os.path.basename(file_path)))

            # Read-only pre-check -- bail before opening a file we cannot save
            if not os.access(file_path, os.W_OK):
                output.print_md('[SKIP] File is read-only -- cannot save after import.')
                continue

            target_doc = None
            try:
                model_path   = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(file_path)
                open_options = DB.OpenOptions()
                target_doc   = app.OpenDocumentFile(model_path, open_options)

                # Revit returns the in-memory linked-doc object when the file is already
                # loaded as a Revit Link. Transactions are illegal on linked docs.
                if target_doc.IsLinked:
                    output.print_md('[SKIP] File is loaded as a Revit Link in another open '
                                    'project. Close the host project first, then re-run.')
                    target_doc = None
                    continue

                if target_doc.IsFamilyDocument:
                    output.print_md('[SKIP] File is a Family document.')
                    continue

                # Map selected categories to the target document
                cat_set = app.Create.NewCategorySet()
                for c in selected_cats:
                    target_cat = DB.Category.GetCategory(target_doc, c.Id)
                    if target_cat:
                        cat_set.Insert(target_cat)

                if cat_set.IsEmpty:
                    output.print_md('[ERROR] Could not map selected categories to target document. Skipping.')
                    continue

                # Build existing param name set once -- avoids iterating ParameterBindings per param
                existing_param_names = set()
                iterator = target_doc.ParameterBindings.ForwardIterator()
                while iterator.MoveNext():
                    existing_param_names.add(iterator.Key.Name)

                added_count   = 0
                skipped_count = 0

                t = Transaction(target_doc, 'Batch Import Shared Parameters')
                try:
                    t.Start()
                    for sp_def in selected_sps:
                        if sp_def.Name in existing_param_names:
                            output.print_md('[SKIP] `{0}` already exists.'.format(sp_def.Name))
                            skipped_count += 1
                            continue

                        if binding_type == 'Instance':
                            binding = app.Create.NewInstanceBinding(cat_set)
                        else:
                            binding = app.Create.NewTypeBinding(cat_set)

                        try:
                            success = target_doc.ParameterBindings.Insert(
                                sp_def, binding, selected_group_id)
                            if success:
                                output.print_md('[OK] Added: `{0}`'.format(sp_def.Name))
                                added_count += 1
                            else:
                                output.print_md('[ERROR] Failed to add: `{0}`'.format(sp_def.Name))
                        except Exception as ex:
                            output.print_md('[ERROR] `{0}`: {1}'.format(sp_def.Name, ex))
                    t.Commit()
                except Exception as t_ex:
                    if t.HasStarted():
                        try:
                            t.RollBack()
                        except Exception:
                            pass
                    raise t_ex

                if added_count > 0:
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
                # Only close docs we opened -- linked docs are owned by the host project
                if target_doc is not None:
                    try:
                        target_doc.Close(False)
                    except Exception:
                        pass

        output.print_md('### Batch Process Complete!')

    finally:
        # Restore the original SP file so other Revit tools are unaffected
        try:
            app.SharedParametersFilename = original_sp_file or ''
        except Exception:
            pass


if __name__ == '__main__':
    main()
