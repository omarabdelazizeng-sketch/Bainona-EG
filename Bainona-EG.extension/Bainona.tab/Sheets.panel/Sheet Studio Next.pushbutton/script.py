# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.7.0.0
Date    = 29.12.2026

Sheets and Export pages in a window that stays open while you work in Revit.
Search and filter sheets, edit sheet values in the grid, create, duplicate, rename and delete sheets, and manage View/Sheet Sets.

How-To:
1. Type in Search sheets (Ctrl+F), or open a filter section on the left (Sets, Sheet Collection, a parameter you choose such as Sheet Group, Current revision, Title block, Checks) and tick options. A closed section with active ticks shows a count; Clear filters resets everything.
2. Right-click any column header, or click the column icon at the grid's top-right, to show or hide columns. Drawn By, Checked By and Appears In Sheet List are in the list. The choice is remembered.
3. Tick sheets: Shift+click selects a range, Ctrl+click adds one row, Space ticks or unticks the selected rows.
4. Toolbar: New sheet, Duplicate, Rename selected..., Delete and Sets act on the ticked sheets (the count shows on the button). They are disabled while edits are waiting: apply or discard them first. New and duplicated sheets are ticked for you.
   - Duplicate: choose what happens to the views, and whether legends, schedules, revisions and sheet values are copied. Anything not copied is listed.
   - Rename selected: text before or after, find and replace, or a new value built from sheet values and a counter, e.g. {Sheet Group}-{#}. Untick a row to leave it out.
   - Delete: shows the views each sheet leaves behind; tick the box to delete those views too.
5. Edit a cell: click a selected cell again, press F2 or just type. Number, Name and writable parameters are text; Yes/No parameters are a tick box; Title block is a list of the loaded types; Revisions on sheet opens a tick list (revisions on a cloud are locked). Grey cells are read-only.
6. Several rows: select them, then edit one cell - the value goes to every selected row. In the revision list only the revisions you click change. Right-click a cell, or use the keys: Ctrl+C / Ctrl+V copy and paste a column (also from Excel), Ctrl+D fills down, Delete clears the value. Esc cancels the cell edit.
7. Edited cells turn blue and wait; red cells are blocked (duplicate or empty number, hidden or forbidden characters) - hover for the reason. The footer shows how many changes wait.
8. Preview changes (or Apply N changes) lists every change before and after. Untick one to skip it. A sheet with several title blocks changes all of them only when you tick that row. Apply writes everything in one undo step; a change Revit refuses stays red and waiting, with the reason in the footer and the output window.
9. When the model changes outside this window, a banner asks you to Refresh. Edits waiting are kept.
10. Export page (tab at the top): the sheets ticked on either page, limited to the ones the search and filters show, are exported. Tick PDF and/or DWG on the right, choose a folder and press Export.
    - The list shows every file before it is made. Untick a file to leave it out; double-click a file name to type another one (right-click > Use the pattern again). Files with the same name, or a path that is too long, turn red and stop the export until fixed or unticked.
    - PDF: one file per sheet, one for all, or one per group (revision, title block or a sheet parameter); colour, Vector or Raster, image quality.
    - DWG: an export setup saved in the model, views as separate xref files, and two clean-up steps that need AutoCAD on this PC.
    - File name: Insert value adds sheet number, revision, date or a sheet parameter. Existing files: overwrite, skip or keep both.
    - Save the settings as a profile; profiles from the earlier tool work here. While exporting, everything except Cancel is locked.
Views, other formats (DGN, DWF, images, NWC, IFC, schedules) and the issue record are still in Sheet Studio (old), which stays until every page is rebuilt.

Last Updates:
- [29.12.2026] 1.7.0.0 -- Export page: PDF and DWG with a file list, file name patterns, saved profiles, combined and grouped PDF, AutoCAD clean-up, progress with Cancel
- [29.12.2026] 1.7.0.0 -- Fixed (also in the earlier tool): one open file no longer stops the whole export; skipped DWG files no longer get new xrefs; the clean-up says when a sheet has no title block
- [29.12.2026] 1.6.1.0 -- Fixed: Apply and Preview changes work while the first value is still being typed; they stayed grey until Enter was pressed
- [29.12.2026] 1.6.0.0 -- Sheets page completed: parameter filter, Drawn By / Checked By / Appears In Sheet List, Revision date and Views columns, copy / paste / clear / fill of a column, Ctrl+F; Rename with sheet values and a counter; Duplicate with choices and all title block values; Delete shows and can delete the views left without a sheet
- [29.12.2026] 1.6.0.0 -- Fixed: rename can shift numbers (A-101 to A-102 while A-102 moves on), same number allowed in another Sheet Collection, borrowed sheets are refused before Duplicate and Delete, a value still being typed is never lost, revisions on other selected sheets are never removed by accident
- [02.12.2026] 1.5.0.0 -- Sheets page rebuilt as an open window: search, collapsible filters, column menu, Sets
- [02.12.2026] 1.5.0.0 -- Editing in the grid (text, Yes/No, Title block, Revisions on sheet), multi-row edit and Ctrl+D, Preview changes and Apply in one undo step; toolbar New sheet / Duplicate / Rename selected / Delete
"""

import os

import clr
clr.AddReference('PresentationFramework')


def main():
    # Version and file path first, so the loaded code is always identifiable.
    from pyrevit import script as _pyscript
    _pyscript.get_output().print_md(
        'Sheet Studio | Version = 1.7.0.0 | `{0}`'.format(os.path.abspath(__file__)))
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
