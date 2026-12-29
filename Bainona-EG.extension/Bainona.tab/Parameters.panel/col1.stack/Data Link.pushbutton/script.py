# -*- coding: utf-8 -*-
__title__ = 'Data Link'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Browse and edit host element, type, room, space and schedule data in one modeless workspace.
Round-trip Excel, preview bulk text changes, and review linked models read-only.

How-To:
1. Elements: choose a host scope and Instances or Types; tick categories, then Load rows.
2. For linked data, enable Include linked models and tick top-level placements before loading. Links use their whole model; linked rows stay read-only.
3. Rooms & Spaces: choose Rooms or available Spaces; filter by Status, Level and Phase, then edit writable fields.
4. Schedules: search, choose a regular schedule and Load rows; edit direct fields. Grouping, sorting and totals are not reproduced.
5. Use Columns where available to choose parameters; search, filter, sort and tick rows. Save a profile to reuse Elements settings.
6. Edit writable cells or choose Family : Type; Enter or Tab stages, Esc cancels the active cell. Ctrl+V pastes one column; type edits affect every instance of that type.
7. Export visible filtered rows to Excel, edit and save the file, then import. Review conflicts in Import Preview and Stage changes.
8. For new unplaced rooms/spaces, leave BOTH IDs blank in their Excel export and enter Number, Name and exact Phase. Import and Stage; Level stays informational until placed.
9. Find & Replace: choose text columns, match and action; Preview, then Stage. All loaded source rows are included unless ticked-only is selected; return to the source to review.
10. Use Select, Show, Isolate or Section Box with eligible host instances; all ticked rows must be host rows.
11. Review staged edits, then Apply or Clear edits. Read the Apply report in output; Apply does not save or sync. Restart Revit after installing shared modules.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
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
