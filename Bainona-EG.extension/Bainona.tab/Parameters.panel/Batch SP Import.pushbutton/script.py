# -*- coding: utf-8 -*-
"""Batch Import Shared Parameters to Multiple Revit Projects.

Automates the process of importing shared parameters into multiple Revit projects 
(central or not) at once.
"""
__title__ = 'Batch SP\nImport'
__author__ = 'Omar Abdelaziz'

import os
import clr

from pyrevit import forms, revit, script, DB
from Autodesk.Revit.DB import Transaction
from oa_utils import get_save_method, do_save, do_sync

app = __revit__.Application
uidoc = __revit__.ActiveUIDocument

def main():
    if not uidoc:
        forms.alert("Please open a Revit project first to use for category selection.", exitscript=True)
        return
        
    doc = uidoc.Document

    # 1. UI: Choose Target Revit Models
    clr.AddReference("PresentationFramework")
    from Microsoft.Win32 import OpenFileDialog
    
    dialog_rvt = OpenFileDialog()
    dialog_rvt.Title = "Select Target Revit Models"
    dialog_rvt.Filter = "Revit Models (*.rvt)|*.rvt"
    dialog_rvt.Multiselect = True
    if dialog_rvt.ShowDialog() != True:
        return
    rvt_files = list(dialog_rvt.FileNames)

    # 2. UI: Choose Shared Parameter File
    dialog_txt = OpenFileDialog()
    dialog_txt.Title = "Select Shared Parameter File (.txt)"
    dialog_txt.Filter = "Text Files (*.txt)|*.txt"
    dialog_txt.Multiselect = False
    if dialog_txt.ShowDialog() != True:
        return
    sp_file_path = dialog_txt.FileName

    # Temporary set the shared parameter file for the application
    original_sp_file = app.SharedParametersFilename
    
    try:
        app.SharedParametersFilename = sp_file_path
        sp_file = app.OpenSharedParameterFile()
        if not sp_file:
            forms.alert('Could not open the selected Shared Parameter file.', exitscript=True)
            return
        
        # 3. UI: Select Parameters to Import
        sp_definitions = []
        for group in sp_file.Groups:
            for definition in group.Definitions:
                sp_definitions.append(definition)
        
        if not sp_definitions:
            forms.alert('No parameters found in the selected Shared Parameter file.', exitscript=True)
            return
            
        class SPDefOption(forms.TemplateListItem):
            @property
            def name(self):
                return "[{}] {}".format(self.item.OwnerGroup.Name, self.item.Name)

        sp_options = sorted([SPDefOption(d) for d in sp_definitions], key=lambda x: x.name)
        selected_sps = forms.SelectFromList.show(
            sp_options,
            title='Select Shared Parameters to Import',
            multiselect=True
        )
        if not selected_sps:
            return

        # 4. UI: Select Categories
        # Fetch categories from active document to show in UI
        all_categories = []
        for cat in doc.Settings.Categories:
            if cat.AllowsBoundParameters:
                all_categories.append(cat)
                
        all_categories.sort(key=lambda x: x.Name)
                
        class CategoryOption(forms.TemplateListItem):
            @property
            def name(self):
                return self.item.Name
                
        cat_options = [CategoryOption(c) for c in all_categories]
        selected_categories = forms.SelectFromList.show(
            cat_options,
            title='Select Categories',
            multiselect=True
        )
        if not selected_categories:
            return
        # 5. UI: Type or Instance
        binding_type = forms.CommandSwitchWindow.show(
            ['Instance', 'Type'],
            message='Bind parameters as Instance or Type?'
        )
        if not binding_type:
            return
            
        # 6. UI: UI Group
        # Enumerate every GroupTypeId static property and get its Revit display label dynamically.
        # This picks up all groups regardless of Revit version without a hardcoded list.
        group_options = {}
        if hasattr(DB, 'GroupTypeId'):
            import System
            group_type_clr = clr.GetClrType(DB.GroupTypeId)
            for prop in group_type_clr.GetProperties():
                try:
                    forge_id = prop.GetValue(None, None)
                    label = DB.LabelUtils.GetLabelForGroup(forge_id)
                    if label:
                        group_options[label] = forge_id
                except Exception:
                    pass
                
        selected_group_name = forms.SelectFromList.show(
            list(group_options.keys()),
            title='Select UI Group for Parameters',
            multiselect=False
        )
        if not selected_group_name:
            return
        selected_group_id = group_options[selected_group_name]

        # TODO: ADVANCED MAPPING WAY
        # FUTURE FEATURE: To map different parameters to different bindings/groups/categories,
        # you can replace the unified UI above with an Excel parser.
        # 
        # Example pseudo-code for the future:
        # excel_data = read_excel("mapping.xlsx")
        # param_rules = {} 
        # for row in excel_data:
        #     param_rules[row.ParamName] = {
        #         "Categories": row.CategoriesList,
        #         "Binding": row.BindingType, # Instance/Type
        #         "Group": row.GroupTypeId
        #     }
        # 
        # Then in the loop below, instead of using 'selected_group_id' and 'binding_type' globally,
        # you look up the specific rules for 'sp_def.Name' in 'param_rules'.

        # Setup processing
        output = script.get_output()
        output.print_md('# Batch Shared Parameter Import Report')
        output.print_md('**Binding Type:** {}'.format(binding_type))
        output.print_md('**UI Group:** {}'.format(selected_group_name))
        output.print_md('**Categories:** {}'.format(', '.join([c.Name for c in selected_categories])))
        output.print_md('---')

        # 7. Process Files
        for file_path in rvt_files:
            output.print_md('### Processing: {}'.format(os.path.basename(file_path)))

            # Read-only pre-check — bail before opening a file we can't save
            if not os.access(file_path, os.W_OK):
                output.print_md('[SKIP] File is read-only — cannot save after import.')
                continue

            target_doc = None
            try:
                model_path = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(file_path)
                open_options = DB.OpenOptions()
                target_doc = app.OpenDocumentFile(model_path, open_options)

                # Revit returns the in-memory linked-doc object when the file is already
                # loaded as a Revit Link. Transactions are illegal on linked docs.
                # Do NOT call Close() — the host project owns this object.
                if target_doc.IsLinked:
                    output.print_md('[SKIP] File is loaded as a Revit Link in another open '
                                    'project. Close the host project first, then re-run.')
                    target_doc = None
                    continue

                if target_doc.IsFamilyDocument:
                    output.print_md('[SKIP] File is a Family document.')
                    continue

                # Create a CategorySet for the target document
                cat_set = app.Create.NewCategorySet()
                for c in selected_categories:
                    target_cat = DB.Category.GetCategory(target_doc, c.Id)
                    if target_cat:
                        cat_set.Insert(target_cat)

                if cat_set.IsEmpty:
                    output.print_md('[ERROR] Could not map selected categories to target document. Skipping.')
                    continue

                added_count = 0
                skipped_count = 0

                # Build existing param name set once — avoids iterating ParameterBindings per param
                existing_param_names = set()
                iterator = target_doc.ParameterBindings.ForwardIterator()
                while iterator.MoveNext():
                    existing_param_names.add(iterator.Key.Name)

                t = Transaction(target_doc, 'Batch Import Shared Parameters')
                try:
                    t.Start()
                    for sp_def in selected_sps:
                        if sp_def.Name in existing_param_names:
                            output.print_md('[SKIP] `{}` already exists.'.format(sp_def.Name))
                            skipped_count += 1
                            continue

                        if binding_type == 'Instance':
                            binding = app.Create.NewInstanceBinding(cat_set)
                        else:
                            binding = app.Create.NewTypeBinding(cat_set)

                        try:
                            success = target_doc.ParameterBindings.Insert(sp_def, binding, selected_group_id)
                            if success:
                                output.print_md('[OK] Added: `{}`'.format(sp_def.Name))
                                added_count += 1
                            else:
                                output.print_md('[ERROR] Failed to add: `{}`'.format(sp_def.Name))
                        except Exception as ex:
                            output.print_md('[ERROR] `{}`: {}'.format(sp_def.Name, ex))
                    t.Commit()
                except Exception as t_ex:
                    if t.HasStarted():
                        try:
                            t.RollBack()
                        except Exception:
                            pass
                    raise t_ex

                # Save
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
                output.print_md('[ERROR] Critical error processing {}: {}'.format(os.path.basename(file_path), e))
            finally:
                # Only close docs we opened — linked docs are owned by the host project
                if target_doc is not None:
                    try:
                        target_doc.Close(False)
                    except Exception:
                        pass
                
        output.print_md('### Batch Process Complete!')

    finally:
        # Restore the original SP file for the application
        if original_sp_file:
            try:
                app.SharedParametersFilename = original_sp_file
            except Exception:
                pass

if __name__ == '__main__':
    main()
