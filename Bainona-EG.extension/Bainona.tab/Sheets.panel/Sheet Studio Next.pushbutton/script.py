# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.4.1.0
Date    = 02.12.2026

Sheets page in a window that stays open while you work in Revit.
Search and filter sheets, choose columns, and manage View/Sheet Sets.

How-To:
1. Type in Search sheets, or open a filter section on the left (Sets, Sheet Collection, Current revision, Title block, Checks) and tick options. A closed section with active ticks shows a count; Clear filters resets everything.
2. Right-click any column header, or click the column icon at the grid's top-right, to show or hide parameter columns. The choice is remembered.
3. Tick sheets: Shift+click selects a range, Ctrl+click adds one row, Space ticks or unticks the selected rows.
4. Sets: create a set from the ticked sheets, add or remove them from a set, or delete a set.
5. When the model changes outside this window, a banner asks you to Refresh.
The earlier tool stays available as Sheet Studio (old) until every page is rebuilt.

Last Updates:
- [02.12.2026] pending test -- Sheets page rebuilt as an open window: search, collapsible filters, column menu, Sets
"""

import os


def main():
    # Version and file path first, so the loaded code is always identifiable.
    from pyrevit import script as _pyscript
    _pyscript.get_output().print_md(
        'Sheet Studio | Version = 1.4.1.0 | `{0}`'.format(os.path.abspath(__file__)))
    import clr
    clr.AddReference('PresentationFramework')
    from System import AppDomain
    from System.Windows.Interop import WindowInteropHelper
    from Autodesk.Revit.UI import ExternalEvent
    from pyrevit.coreutils import envvars
    from pyrevit import script
    import ssn_session
    from ssn_handler import SheetStudioHandler
    from ssn_window import SheetStudioWindow

    generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
    domain = AppDomain.CurrentDomain
    old = ssn_session.current(domain, generation)
    if old is not None:
        ssn_session.focus(old)
        return
    uiapp = __revit__  # noqa: F821
    handler = SheetStudioHandler(uiapp, script.get_output())
    event = ExternalEvent.Create(handler)
    handler.ext_event = event
    window = None
    try:
        window = SheetStudioWindow(handler, generation)
        handler.window = window
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
        handler.subscribe(uiapp)
        ssn_session.retain(domain, window)
        window.Show()
        window.load()
    except Exception:
        if window is not None:
            window.Close()
        handler.dispose()
        raise


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
