# -*- coding: utf-8 -*-
__title__ = 'Smart Filter'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Rule-based element filtering across categories and parameters.
Filter with nested logic, then Select, Show, Isolate, Section Box, Hide in Views, or Save Selection Sets.
Visualize elements by parameter with drafting legends, and filter by Room, Space, Area, or Scope Box containment.

How-To:
1. Choose a scope (Whole model, Active view, or Current selection).
2. Tick categories on the left.
3. Build rules by selecting columns, operators, and values. Add groups for nested logic.
4. Click Run to filter matching elements.
5. Use Select, Show, Isolate, Section Box, Hide in Views, or Save selection set.
6. Switch to Visualize to colour-code views and create legends, or Contains to filter by spatial boundaries.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [21.11.2026] pending test -- Phase 2: Visualize by parameter with legend, and Contains by room, space, area or scope box
- [21.11.2026] pending test -- First build: rule-based element filter
"""

import os


def main():
    from pyrevit import script as _pyscript
    _pyscript.get_output().print_md(
        'Smart Filter | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))
    import clr
    clr.AddReference('PresentationFramework')
    from System import AppDomain
    from System.Windows.Interop import WindowInteropHelper
    from Autodesk.Revit.UI import ExternalEvent
    from pyrevit.coreutils import envvars
    from pyrevit import script
    import sf_session
    from sf_handler import SmartFilterHandler
    from sf_window import SmartFilterWindow

    generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
    domain = AppDomain.CurrentDomain
    old = sf_session.current(domain, generation)
    if old is not None:
        sf_session.focus(old)
        return
    uiapp = __revit__  # noqa: F821
    handler = SmartFilterHandler(uiapp, script.get_output())
    event = ExternalEvent.Create(handler)
    handler.ext_event = event
    window = None
    try:
        window = SmartFilterWindow(handler, generation)
        handler.window = window
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
        handler.subscribe(uiapp)
        sf_session.retain(domain, window)
        window.Show()
        window.load_counts()
    except Exception:
        if window is not None:
            window.Close()
        handler.dispose()
        raise


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
