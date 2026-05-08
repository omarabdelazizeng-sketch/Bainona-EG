# -*- coding: ascii -*-
# Ramp Builder & Checker
# Author: Omar Abdelaziz

__title__  = 'Ramp\nBuilder'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 02.05.2026

_____________________________________________________________________
Description:

Creates ramps using Sloped Floors based on user-selected lines.
Allows checking the generated ramp against a design standard (JSON).
_____________________________________________________________________
"""

import sys
import os
import traceback

lib_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if lib_path not in sys.path:
    sys.path.append(lib_path)

from pyrevit import script as pyscript
from Autodesk.Revit.UI import TaskDialog

import ramp_logic
from ramp_window import RampBuilderWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


def main():
    output.print_md('## Ramp Builder')

    # [1] Show UI
    output.print_md('**[1] Opening UI...**')
    import datetime
    with open(os.path.join(os.path.dirname(__file__), 'ramp_log.txt'), 'w') as f:
        f.write("=== LOG START {} ===\n".format(datetime.datetime.now()))
    try:
        import System
        window = RampBuilderWindow(doc, uidoc)
        with open(os.path.join(os.path.dirname(__file__), 'ramp_log.txt'), 'a') as f:
            f.write("Calling ShowDialog...\n")
        
        result = window.ShowDialog()
        
        with open(os.path.join(os.path.dirname(__file__), 'ramp_log.txt'), 'a') as f:
            f.write("ShowDialog returned: {}\n".format(result))
    except Exception as e:
        output.print_md('**[ERROR] Python UI failed to load:** {}'.format(e))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Ramp Builder', 'UI failed to load. See output for details.')
        return
    except System.Exception as e:
        output.print_md('**[ERROR] .NET UI failed to load:** {}'.format(e))
        TaskDialog.Show('Ramp Builder', '.NET UI failed to load. See output for details.')
        return

    if window.result_action != 'create':
        with open(os.path.join(os.path.dirname(__file__), 'ramp_log.txt'), 'a') as f:
            f.write("Validation failed: result_action is {}\n".format(window.result_action))
        output.print_md('**[SKIP] Cancelled.**')
        return

    # [2] Validate what the window collected
    if not window.result_lines:
        msg = 'No lines were selected. Click "Pick Lines" in the window first.'
        with open(os.path.join(os.path.dirname(__file__), 'ramp_log.txt'), 'a') as f:
            f.write("Validation failed: " + msg + "\n")
        output.print_md('**[ERROR]** ' + msg)
        TaskDialog.Show('Ramp Builder', msg)
        return
    if not window.result_floor_type_id:
        msg = 'No Ramp Type (Floor Type) selected.'
        output.print_md('**[ERROR]** ' + msg)
        TaskDialog.Show('Ramp Builder', msg)
        return
    if not window.result_base_level_id:
        msg = 'No Base Level selected. The document may have no levels.'
        output.print_md('**[ERROR]** ' + msg)
        TaskDialog.Show('Ramp Builder', msg)
        return
    if not window.result_top_level_id:
        msg = 'No Top Level selected.'
        output.print_md('**[ERROR]** ' + msg)
        TaskDialog.Show('Ramp Builder', msg)
        return

    # [4] Resolve absolute elevations: level.Elevation (internal feet) + offset (display units)
    try:
        base_lv = doc.GetElement(window.result_base_level_id)
        top_lv  = doc.GetElement(window.result_top_level_id)

        # level.Elevation is in internal units (feet); convert to display then add user offset
        base_elev_display = (ramp_logic.from_internal(doc, base_lv.Elevation)
                             + window.result_base_offset)
        top_elev_display  = (ramp_logic.from_internal(doc, top_lv.Elevation)
                             + window.result_top_offset)

        output.print_md('&nbsp;&nbsp;&nbsp;Base: {0} ({1:+.3f} offset) = **{2:.3f}**'.format(
            base_lv.Name, window.result_base_offset, base_elev_display))
        output.print_md('&nbsp;&nbsp;&nbsp;Top:  {0} ({1:+.3f} offset) = **{2:.3f}**'.format(
            top_lv.Name, window.result_top_offset, top_elev_display))
    except Exception:
        output.print_md('**[ERROR] Failed to resolve levels:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Ramp Builder', 'Failed to resolve levels. See output for details.')
        return

    # [5] Create ramp (all Revit API work happens here, outside ShowDialog)
    output.print_md('**[2] Creating ramp...**')
    try:
        floor, total_length, err_msg = ramp_logic.create_ramp(
            doc,
            window.result_lines,
            window.result_width,
            base_elev_display,
            top_elev_display,
            window.result_align,
            window.result_floor_type_id,
            window.result_base_level_id,
        )
    except Exception:
        output.print_md('**[ERROR] create_ramp raised an exception:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Ramp Builder', 'Ramp creation failed. See output for details.')
        return

    if not floor:
        output.print_md('**[ERROR] Ramp creation failed:** {0}'.format(err_msg))
        TaskDialog.Show('Ramp Builder', 'Ramp creation failed:\n' + err_msg)
        return

    output.print_md('&nbsp;&nbsp;&nbsp;[OK] Floor element created.')

    # [6] Standards check
    standard = window.result_standard
    if standard:
        height_diff = abs(top_elev_display - base_elev_display)
        passed, report = standard.check_ramp(total_length, height_diff, window.result_width)
        title = 'Design Standard Check: ' + ('PASSED' if passed else 'FAILED')
        output.print_md('**[3] Standard check -- {0}**'.format(title))
        output.print_md('```\n{0}\n```'.format(report))
        TaskDialog.Show(title, report)
    else:
        TaskDialog.Show('Ramp Builder', 'Ramp created successfully.\nNo standard selected for checking.')

    output.print_md('---\n**Done.**')


if __name__ == '__main__':
    main()
