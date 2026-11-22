# -*- coding: utf-8 -*-
__title__ = 'Data Link'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Browse and edit element and type data in a modeless workspace.
Choose categories and columns, save profiles, and find ticked elements in Revit.

How-To:
1. Choose a scope and Instances or Types.
2. Tick categories, then click Load rows.
3. Use Columns to choose parameters; search, filter, sort and tick rows.
4. Use Select, Show, Isolate or Section Box to review the model.
5. Edit writable cells or choose Family : Type; Enter or Tab stages, Esc cancels the active cell.
6. Paste one column with Ctrl+V. Review type warnings, then Apply or Clear edits.
7. Export visible filtered rows to Excel; import to preview and stage changes, then Apply.
8. Read the Apply report in output. Restart Revit after installing shared modules.
9. Schedules: search and load a regular schedule; edit direct fields. Grouping, sorting and totals are not reproduced.
10. Find & Replace: choose text columns from the loaded source, Preview, then Stage. Return to the source to review; Apply writes to Revit.

11. Elements: Include linked models, tick top-level placements, then load. Linked rows are read-only; model actions require host rows only.

Last Updates:
- [22.11.2026] pending test -- P6: top-level linked rows, Source, read-only Excel and identity/writer guards
- [22.11.2026] pending test -- P7: Find & Replace preview and bulk text edits through shared grid staging
- [22.11.2026] pending test -- P5: regular schedule element view, direct field editing and single-sheet Excel round trip
- [22.11.2026] pending test -- P3: Family / Type selector, type-first Apply and Excel type changes
- [22.11.2026] pending test -- P2: Excel export, three-way Import Preview and staged round trip
- [21.11.2026] pending test -- P1b: staged grid edits, column paste and verified chunked Apply
- [21.11.2026] pending test -- First build: Elements tab, read-only
"""

import os


def main():
    # The actual path/version are first, before even importing UI modules.
    from pyrevit import script as _pyscript
    _pyscript.get_output().print_md(
        'Data Link | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))
    import clr
    clr.AddReference('PresentationFramework')
    from System import AppDomain
    from System.Windows.Interop import WindowInteropHelper
    from Autodesk.Revit.UI import ExternalEvent
    from pyrevit.coreutils import envvars
    from pyrevit import script
    import dl_session
    from dl_handler import DataLinkHandler
    from dl_window import DataLinkWindow

    generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
    domain = AppDomain.CurrentDomain
    old = dl_session.current(domain, generation)
    if old is not None:
        dl_session.focus(old)
        return
    uiapp = __revit__  # noqa: F821
    handler = DataLinkHandler(uiapp, script.get_output())
    event = ExternalEvent.Create(handler)
    handler.ext_event = event
    window = None
    try:
        window = DataLinkWindow(handler, generation)
        handler.window = window
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
        handler.subscribe(uiapp)
        dl_session.retain(domain, window)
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
