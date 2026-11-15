# -*- coding: utf-8 -*-
"""Ribbon Panels entry point. Save/apply only after the modal editor closes."""

__title__ = 'Panels'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 15.11.2026

What:
Choose which Bainona ribbon panels appear for this Windows user on this PC.

How-To:
Choose a quick pick or tick panels, organize groups, then click Apply.
Move to or drag a handle to change a panel's group. Cancel discards edits.
Apply updates the ribbon immediately; no Reload or restart is needed.

Limits:
Dev and Help cannot be hidden. Hidden panels still load their tools.
Groups organize this list; they do not reorder the Revit ribbon.
Settings are per Windows user/PC, never stored in a Revit model.

Last Updates:
- [15.11.2026] pending test -- Moved into the Dev stack; finds the extension folder by walking up.
- [15.11.2026] pending test -- Footer says "1 custom group" (singular).
- [15.11.2026] pending test -- New Ribbon Panels tool, groups and startup restore.
"""

import os

from pyrevit import script as pyscript
from bainona import panel_prefs
from bainona.ribbon_panels import apply_visibility
from pm_window import PanelManagerWindow


def main():
    output = pyscript.get_output()
    # Walk up to the .extension folder so moving the button (stack, pulldown)
    # never breaks discovery.
    ext_dir = os.path.dirname(os.path.abspath(__file__))
    while not ext_dir.lower().endswith('.extension'):
        parent = os.path.dirname(ext_dir)
        if parent == ext_dir:
            raise ValueError('Bainona-EG.extension folder not found above this button.')
        ext_dir = parent
    discovered = panel_prefs.discover_panels(ext_dir)
    if not discovered:
        raise ValueError('No panels were discovered in the Bainona tab layout.')
    prefs = panel_prefs.merge(panel_prefs.load(), discovered)
    window = PanelManagerWindow(prefs, discovered)
    window.ShowDialog()
    if window.result_prefs is None:
        return
    # If persistence fails, run_tool reports the error and the ribbon is left
    # as it was; never announce a choice as saved when the file was not written.
    panel_prefs.save(window.result_prefs)
    hidden = window.result_prefs['hidden']
    applied, not_found = apply_visibility(hidden)
    output.print_md('**Ribbon Panels 1.0.0.0:** saved {0} shown / {1} hidden; '
                    'visibility applied to {2} panels.'.format(
                        len(discovered) - len(hidden), len(hidden), len(applied)))
    if not_found:
        output.print_md('**Not found on the ribbon or could not be updated:** {0}'.format(
            ', '.join(not_found)))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
