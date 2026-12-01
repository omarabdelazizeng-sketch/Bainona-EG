# -*- coding: utf-8 -*-
# Level Elevation -- append or strip a level's elevation on its name.
# Author: Omar Abdelaziz

__title__  = 'Level Elevation'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Add or remove the elevation value on level names, with a chosen
separator, unit (mm / cm / m) and decimal precision.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Limit decimal precision to whole numbers from 0 to 6 with a validation message.
- [16.06.2026] 1.0.0.0 -- Initial release (was v1.0). Adds or removes the elevation value on level
                          names.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import re
import sys
import os
import traceback

_lib = os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from Autodesk.Revit.DB import Transaction, FilteredElementCollector, Level
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from _window import OA_LevelElevationWindow

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document

# Internal Revit length unit is decimal feet.
_UNIT_FACTORS = {'mm': 304.8, 'cm': 30.48, 'm': 0.3048}


# =============================================================================
# HELPERS
# =============================================================================

def _format_value(feet, unit, decimals):
    """Convert an internal-feet length to the chosen unit and format it."""
    value = feet * _UNIT_FACTORS.get(unit, 304.8)
    fmt = "{0:." + str(decimals) + "f}"
    return fmt.format(value)


def _strip_suffix(name, separator):
    """Remove a trailing 'separator + number' from name (idempotent)."""
    pattern = re.escape(separator) + r'[-+]?\d[\d.,]*\s*$'
    return re.sub(pattern, '', name)


def _new_name(name, feet, params):
    """Compute the new level name, or None if unchanged."""
    sep      = params['separator']
    action   = params['action']
    base     = _strip_suffix(name, sep)
    if action == 'remove':
        new = base
    else:  # add -- re-strip any existing suffix first, then append fresh
        new = base + sep + _format_value(feet, params['unit'], params['decimals'])
    return new if new != name else None


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('# Level Elevation')

    # [1] Show window -- collect user input only, NO Revit writes inside
    try:
        window = OA_LevelElevationWindow()
    except Exception as ex:
        output.print_md('**[ERROR] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Level Elevation', str(ex))
        return

    window.ShowDialog()

    if window.result_params is None:
        output.print_md('**[SKIP] Cancelled.**')
        return

    params = window.result_params

    # [2] Build the rename plan (still no Revit writes)
    levels = list(FilteredElementCollector(doc).OfClass(Level))
    plan = []   # (level, current, new)
    for lvl in levels:
        try:
            current = lvl.Name
            new = _new_name(current, lvl.Elevation, params)
            if new:
                plan.append((lvl, current, new))
        except Exception:
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    if not plan:
        output.print_md('**No level names needed changing.**')
        return

    # [3] Do Revit work here (proper API context, outside ShowDialog)
    errors = 0
    t = Transaction(doc, 'Level Elevation -- {0}'.format(params['action']))
    success_messages = []
    try:
        t.Start()
        for lvl, current, new in plan:
            try:
                lvl.Name = new
                success_messages.append(u'✓ {0} → {1}'.format(current, new))
            except Exception as ex:
                output.print_md(u'ERR: {0} → {1} | {2}'.format(
                    current, new, str(ex)))
                errors += 1
        commit(t)
        for message in success_messages:
            output.print_md(message)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR]** {0}'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Level Elevation', str(ex))
        return

    # [4] Report
    if errors == 0:
        output.print_md('**Done -- {0} level(s) updated, 0 errors.**'.format(len(plan)))
    else:
        output.print_md('**Done -- {0} updated, {1} error(s).**'.format(
            len(plan) - errors, errors))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
