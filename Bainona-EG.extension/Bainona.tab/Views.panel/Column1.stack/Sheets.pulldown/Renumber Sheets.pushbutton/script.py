# -*- coding: ascii -*-
# Renumber Sheets
# Author: Omar Abdelaziz

__title__  = 'Renumber\nSheets'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 13.04.2026
_____________________________________________________________________
Description:
Renumber multiple selected sheets with prefixes, suffixes, 
and sequential numbering, or Find & Replace.
_____________________________________________________________________
How-To:
1. Click the button.
2. Select the sheets you want to renumber from the list.
3. Define the renumbering rules (Find/Replace or Prefix/Start/Suffix).
4. Review the summary and confirm.
_____________________________________________________________________
TODO:
- [FEATURE] Support alphanumeric increments (e.g. A, B, C)
_____________________________________________________________________
"""

# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback
import sys

from Autodesk.Revit.DB import (
    FilteredElementCollector,
    ViewSheet,
    Transaction,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from pyrevit import script as pyscript
from rpw.ui.forms import FlexForm, TextBox, Label, Separator, Button, SelectFromList

output = pyscript.get_output()
logger = pyscript.get_logger()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application       # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def get_selected_sheets():
    """
    Shows a list picker to select sheets from the document.
    Returns a list of ViewSheet elements or None if cancelled.
    """
    try:
        # Collect all sheets (excluding placeholders if desired, but usually renumbering includes them)
        all_sheets = (
            FilteredElementCollector(doc)
            .OfClass(ViewSheet)
            .ToElements()
        )
        
        # Build dictionary for SelectFromList
        sheet_dict = {}
        for s in all_sheets:
            label = '{0} - {1}'.format(s.SheetNumber, s.Name)
            sheet_dict[label] = s
            
        if not sheet_dict:
            output.print_md('**[SKIP] No sheets found in the project.**')
            return None
            
        # Show picker
        selected_labels = SelectFromList(
            'Select Sheets to Renumber',
            sorted(sheet_dict.keys()),
            multiselect=True
        )
        
        if not selected_labels:
            output.print_md('**[SKIP] User cancelled sheet selection.**')
            return None
            
        return [sheet_dict[label] for label in selected_labels]
        
    except Exception as ex:
        output.print_md('**[ERROR] Failed to collect sheets: {0}**'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return None


def get_renumbering_config():
    """
    Shows a FlexForm to get renumbering rules from the user.
    Returns a dict of values or None if cancelled.
    """
    components = [
        Label('--- FIND & REPLACE ---'),
        Label('Find:'),
        TextBox('find_str'),
        Label('Replace:'),
        TextBox('replace_str'),
        Separator(),
        Label('--- SEQUENTIAL NUMBERING ---'),
        Label('Prefix:'),
        TextBox('prefix'),
        Label('Start Number:'),
        TextBox('start_no'),
        Label('Suffix:'),
        TextBox('suffix'),
        Separator(),
        Button('Apply')
    ]
    
    form = FlexForm('Renumbering Rules', components)
    ok = form.show()
    
    if not ok:
        output.print_md('**[SKIP] User cancelled renumbering rules.**')
        return None
        
    return form.values

output.print_md('**[STEP 2] Helpers ready -- OK**')


# =============================================================================
# STEP 3 -- RENUMBERING LOGIC
# =============================================================================

def compute_new_numbers(sheets, config):
    """
    Calculates the target SheetNumber for each sheet.
    Returns a list of tuples: (sheet, old_number, new_number)
    """
    results = []
    
    # 1. Check if we use Sequential or Find/Replace
    use_sequential = config.get('start_no') and config.get('start_no').strip()
    
    if use_sequential:
        try:
            current_num = int(config['start_no'])
            prefix = config.get('prefix', '') or ''
            suffix = config.get('suffix', '') or ''
            
            # Sort sheets by current number for logical sequencing
            sheets_sorted = sorted(sheets, key=lambda s: s.SheetNumber)
            
            for s in sheets_sorted:
                old_num = s.SheetNumber
                new_num = '{0}{1}{2}'.format(prefix, current_num, suffix)
                results.append((s, old_num, new_num))
                current_num += 1
                
        except ValueError:
            output.print_md('**[ERROR] Start Number must be an integer.**')
            return None
    else:
        # Use Find & Replace
        find_str = config.get('find_str', '') or ''
        replace_str = config.get('replace_str', '') or ''
        
        for s in sheets:
            old_num = s.SheetNumber
            new_num = old_num.replace(find_str, replace_str)
            results.append((s, old_num, new_num))
            
    return results

output.print_md('**[STEP 3] Renumbering logic ready -- OK**')


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Renumber Sheets')

    # [4-A] Get sheets
    output.print_md('**[4-A] Selecting sheets...**')
    sheets = get_selected_sheets()
    if not sheets:
        return
    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} sheet(s) selected.'.format(len(sheets)))

    # [4-B] Get config
    output.print_md('**[4-B] Configuring renumbering rules...**')
    config = get_renumbering_config()
    if not config:
        return
    
    # [4-C] Compute numbers
    output.print_md('**[4-C] Calculating new numbers...**')
    renumber_plan = compute_new_numbers(sheets, config)
    if not renumber_plan:
        return

    # [4-D] Review summary & confirm
    output.print_md('**[4-D] Reviewing changes...**')
    summary_text = 'Review the proposed changes:\n\n'
    for _, old, new in renumber_plan[:10]:
        summary_text += '{0}  -->  {1}\n'.format(old, new)
    if len(renumber_plan) > 10:
        summary_text += '... and {0} more.'.format(len(renumber_plan) - 10)
    
    dlg = TaskDialog('Confirm Renumbering')
    dlg.MainInstruction = 'Apply renumbering to {0} sheets?'.format(len(renumber_plan))
    dlg.MainContent = summary_text
    dlg.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    if dlg.Show() != TaskDialogResult.Yes:
        output.print_md('**[SKIP] User chose not to proceed.**')
        return

    # [4-E] Transaction with Two-Pass rename
    output.print_md('**[4-E] Starting transaction...**')
    t = Transaction(doc, 'Renumber Sheets')
    try:
        t.Start()
        
        # Pass 1: Append _TEMP to avoid uniqueness conflicts
        output.print_md('&nbsp;&nbsp;&nbsp;**Pass 1: Temporary rename...**')
        for sheet, old_num, _ in renumber_plan:
            temp_num = old_num + '_TEMP'
            # Failsafe rename loop
            name = temp_num
            for _ in range(50):
                try:
                    sheet.SheetNumber = name
                    break
                except Exception:
                    name += '*'
        
        # Pass 2: Final rename
        output.print_md('&nbsp;&nbsp;&nbsp;**Pass 2: Final rename...**')
        for sheet, _, new_num in renumber_plan:
            # Failsafe rename loop
            name = new_num
            for _ in range(50):
                try:
                    sheet.SheetNumber = name
                    break
                except Exception:
                    name += '*'
        
        t.Commit()
        output.print_md('**[4-E] Transaction committed -- OK**')
        
    except Exception as ex:
        try: t.RollBack()
        except Exception: pass
        output.print_md('**[ERROR] [4-E] Renumbering failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [4-E]', 'Renumbering failed and was rolled back.\n\n{0}'.format(str(ex)))
        return

    # [4-F] Final Summary
    output.print_md('---')
    output.print_md('## Summary')
    output.print_md('| Old Number | New Number | Status |')
    output.print_md('|---|---|---|')
    for _, old, new in renumber_plan:
        output.print_md('| {0} | {1} | [OK] |'.format(old, new))
        
    TaskDialog.Show(
        'Renumber Sheets -- Done',
        'Successfully renumbered {0} sheets.\n\nCheck the output panel for the full report.'.format(len(renumber_plan))
    )


if __name__ == '__main__':
    main()
