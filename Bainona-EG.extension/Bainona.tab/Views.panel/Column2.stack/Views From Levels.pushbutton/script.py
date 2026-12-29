# -*- coding: utf-8 -*-
# Views From Levels -- generate plan views per level per discipline
# Author: Omar Abdelaziz

__title__  = 'Views From\nLevels'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.2.0
Date    = 14.10.2026

_____________________________________________________________________
Description:

Automates the creation of Floor Plan and Ceiling Plan views for each
level in the model. Configure a discipline table with names,
prefixes/suffixes, plan types, and separate view templates per type -- then Generate.

All views are created after the window closes, in the proper Revit
API context. Save the discipline setup as a preset to reuse on future
projects.

_____________________________________________________________________
How-To:

1. Click the button -- the Views From Levels window opens.
2. Check the levels you want views for (left panel).
3. Configure the discipline table (right panel):
   - Tick the disciplines you need.
   - Set Prefix / Suffix for the view name: {Prefix}{Level}{Suffix}
   - Tick FP / CP for Floor Plan / Ceiling Plan.
   - Assign a View Template per type (FP Template / CP Template).
4. Click Generate and confirm.
5. Views are created. Optionally save the discipline setup as a preset.

_____________________________________________________________________
TODO:
- [FEATURE] Discipline column to set view discipline per row
- [FEATURE] Phase 2: Support Area Plans & Structural Plans

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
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
- [14.11.2026] pending test -- FIX. Keep rows on invalid presets, warn about
                               missing templates and plan types, count only
                               valid tasks, and follow theme colours.
- [06.07.2026] 1.0.2.0 -- FIX (was v1.2). Audit pass: Remove Row now deletes by row identity instead
                          of a Name + Suffix match, fixing a wrong-row deletion. Dead MessageBox
                          import and load-time log noise dropped.
- [12.04.2026] 1.0.1.0 -- FIX (was v1.1). Revit writes moved to main() so they run in a proper API
                          context.
- [11.04.2026] 1.0.0.0 -- Initial release (was v1.0).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import traceback

from Autodesk.Revit.DB import Transaction, ViewFamily, ViewPlan
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons, TaskDialogResult
from pyrevit import script as pyscript

from vfl_window import OA_ViewsFromLevelsWindow, NO_TEMPLATE_LABEL, _save_preset_to_file
from oa_utils import (
    get_plan_view_types,
    get_view_templates,
    iter_with_progress,
    make_unique_view_name,
)

output = pyscript.get_output()
logger = pyscript.get_logger()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def _run_generation(tasks, plan_types, template_dict):
    """
    Creates one ViewPlan per task, each in its own Transaction.
    Runs in main() -- guaranteed proper Revit API context.
    Returns (created_count, error_count).
    """
    created = 0
    errors  = 0

    for (level, disc, family, label) in iter_with_progress(
            tasks, 'Creating views from levels'):
        vft          = plan_types[family]
        desired_name = '{0}{1}{2}'.format(disc['Prefix'], level.Name, disc['Suffix'])

        t = Transaction(doc, 'OA-Tools: Create {0}'.format(desired_name))
        try:
            t.Start()

            new_view      = ViewPlan.Create(doc, vft.Id, level.Id)
            new_view.Name = make_unique_view_name(doc, desired_name)

            if family == ViewFamily.FloorPlan:
                tmpl_name = disc['FPTemplateName']
            else:
                tmpl_name = disc['CPTemplateName']
            if tmpl_name and tmpl_name != NO_TEMPLATE_LABEL and tmpl_name in template_dict:
                new_view.ViewTemplateId = template_dict[tmpl_name]

            commit(t)
            created += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}  ({1})  {2}'.format(
                new_view.Name, label, output.linkify(new_view.Id)))

        except Exception as ex:
            safe_rollback(t)
            errors += 1
            output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} ({1}): {2}'.format(
                desired_name, label, str(ex)))

    return created, errors


# =============================================================================
# STEP 3 -- MAIN
# =============================================================================

def main():

    # [3-A] Load model data
    output.print_md('**[3-A] Loading model data...**')
    try:
        plan_types    = get_plan_view_types(doc)
        template_dict = get_view_templates(doc)
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Plan types: {1}'.format(
                len(template_dict), len(plan_types)))
    except Exception as ex:
        output.print_md('**[ERROR] [3-A] Failed to load model data:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('BEC Error [3-A]', str(ex))
        return

    # [3-B] Show window -- collects user input only, no Revit writes inside
    output.print_md('**[3-B] Launching Views From Levels...**')
    try:
        window = OA_ViewsFromLevelsWindow(plan_types, template_dict)
    except Exception as ex:
        output.print_md('**[ERROR] [3-B] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('BEC Error [3-B]', str(ex))
        return

    window.ShowDialog()

    if window.result_params is None:
        output.print_md('**[SKIP] Cancelled.**')
        return

    tasks            = window.result_params['tasks']
    disciplines_data = window.result_params['disciplines_data']

    # [3-C] Create views -- runs here in main(), proper Revit API context
    output.print_md('**[3-C] Generating {0} views...**'.format(len(tasks)))
    try:
        created, errors = _run_generation(tasks, plan_types, template_dict)
    except Exception as ex:
        output.print_md('**[ERROR] [3-C] Generation failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('BEC Error [3-C]', str(ex))
        return

    # [3-D] Summary
    output.print_md('---')
    output.print_md(
        '## Generation Summary\n| | |\n|---|---|\n'
        '| Created | {0} |\n| Errors  | {1} |'.format(created, errors))

    dlg = TaskDialog('BEC | Views From Levels')
    dlg.MainInstruction = '{0} view(s) created{1}'.format(
        created,
        ' ({0} error(s) -- see output panel)'.format(errors) if errors else '')
    dlg.MainContent     = 'Would you like to save the current discipline setup as a preset?'
    dlg.CommonButtons   = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    if dlg.Show() == TaskDialogResult.Yes:
        _save_preset_to_file(disciplines_data)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
