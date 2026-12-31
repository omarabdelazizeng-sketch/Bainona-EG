# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True
__doc__ = """Version = 1.14.1.0
Date    = 31.12.2026

Sheets, Revisions and Export pages in a window that stays open while you work in Revit.
Search and filter sheets, edit sheet values in the grid, create, duplicate, rename and delete sheets, and manage View/Sheet Sets.

How-To:
1. Type in Search sheets (Ctrl+F), or open a filter section on the left (Sets, Sheet Collection, a parameter you choose such as Sheet Group, Current revision, Title block, Checks) and tick options. A closed section with active ticks shows a count; Clear filters clears the search and the filters.
2. Right-click any column header, or click the column icon at the grid's top-right, to show or hide columns. Drawn By, Checked By and Appears In Sheet List are in the list. In a long menu, type a few letters to find a parameter. The choice is remembered.
3. Tick sheets: Shift+click selects a range, Ctrl+click adds one row, Space ticks or unticks the selected rows. Right-click a cell to tick, untick or invert.
4. New sheet: choose blank sheets, a template sheet, one per level, views, an Excel list or placeholders. The list on the right shows every sheet before it is made; double-click a number or name to change it. Rows with a problem say why and are left out.
   - Views: one sheet for each view, or all on one sheet. With a template sheet, views go where the template has its views; otherwise they are laid out side by side.
   - Excel list: columns Sheet Number, Sheet Name, Title Block and Views (separated by |). Save an empty list... makes the file to fill in.
   - Placeholders: once a model has some, the filter Sheets and placeholders shows them, marked Placeholder. Tick them and press Convert... to make real sheets. They cannot be exported or put in a set.
5. Excel > Link a workbook: choose it once. A TIDP is recognised by itself: tick the model names that are this model. For any other list, check the tab and the header row, and which column goes where. The link is saved in the model.
   - Sync now lists what differs. Safe rows are ticked; rows to decide on are not (same number with another name, a number that moved, a value changed in Revit too). Apply writes the ticked rows in one undo step.
   - The workbook is only read, as it was last saved. A blank cell never clears a value. A sheet that is not in Excel is listed, never deleted. Dates arrive as dd/mm/yyyy.
   - The bar says when the Excel file changed since the last sync. Relink... changes the file, the columns or the title block of new sheets, or removes the link.
   - Excel > Export writes the ticked rows, or the rows shown when none is ticked, with the columns shown. Grey cells are read-only. What you type stays as typed (001, 1-2).
   - Excel > Export ... into a template fills a copy of your own formatted .xlsx (a TIDP or any list). Add the file once and choose what goes in each column: a sheet value, a parameter, Project Information, or the formula or value of its first row. Logo, colours, drop-down lists and formulas are kept, the sample rows are replaced, and the choices are saved on this PC.
   - Excel > Import an exported list shows the cells you changed. The ticked ones go into the grid in blue; Preview changes and Apply come next. A value changed in Revit too is not ticked. New rows are listed, not made: use New sheet for those.
6. Toolbar: Duplicate, Rename selected..., Delete and Sets act on the ticked sheets (the count shows on the button; for Sets, in its menu). The toolbar is disabled while edits are waiting: apply or discard them first. New and duplicated sheets are ticked for you.
   - Duplicate: choose what happens to the views, and whether legends, schedules, revisions and sheet values are copied. Anything not copied is listed.
   - Rename selected: text before or after, find and replace, or Set to: a new value built from sheet values and a counter, e.g. {Sheet Group}-{#}. Untick a row to leave it out.
   - Delete: shows the views each sheet leaves behind; tick the box to delete those views too.
7. Edit a cell: click a selected cell again, press F2 or just type. Number, Name and writable parameters are text; Yes/No parameters are a tick box; Title block is a list of the loaded types; Revisions on sheet opens a tick list (revisions on a cloud are locked). Grey cells are read-only.
8. Several rows: select them, then edit one cell - the value goes to every selected row. In the revision list only the revisions you click change. Right-click a cell, or use the keys: Ctrl+C / Ctrl+V copy and paste a column (also from Excel), Ctrl+D fills down, Delete clears the value. Esc cancels the cell edit.
9. Edited cells turn blue and wait; red cells are blocked (duplicate or empty number, hidden or forbidden characters) - hover for the reason. The footer shows how many changes wait.
10. Preview changes (or Apply N changes) lists every change before and after. Untick one to skip it. A sheet with several title blocks changes all of them only when you tick that row. Apply writes everything in one undo step; a change Revit refuses stays red and waiting, with the reason in the footer and the output window.
11. When the model changes outside this window, a banner asks you to Refresh. Edits waiting are kept.
12. Export page (tab at the top): tick formats on the right (PDF, DWG, DGN, DWF, images, NWC, IFC, Excel), choose a folder and press Export. With Sheets chosen, the sheets ticked on either page are exported, limited to the ones the search and filters show. With Views and schedules chosen, tick them in the list that opens; NWC and IFC need a 3D view.
    - The list shows every file before it is made. Show, Search and the column headers (a third click goes back) only change what you see, never what is exported. Untick a file to leave it out; double-click a file name to type another one (right-click > Use the pattern again). Files with the same name, or a path that is too long, turn red and stop the export until fixed or unticked.
    - PDF: one file per sheet, one for all, or one per group (revision, title block or a sheet parameter); colour, Vector or Raster, image quality.
    - DWG: an export setup saved in the model, views as separate xref files, and two clean-up steps that need AutoCAD on this PC.
    - Excel: schedules in one workbook, one tab each: those placed on the ticked sheets, or the ticked ones.
    - IFC: can be checked against an IDS file when the checker is installed on this PC. Failing elements lists what failed and selects it, or shows it in a new 3D view.
    - File name: Insert value adds sheet number, revision, date or a sheet parameter. Existing files: overwrite, skip or keep both. Folders...: rename folders, choose one per format, or put single files somewhere else.
    - Record this export as an issue: the files go to a new folder of their own and are listed in Issue Register.xlsx. If that file was open, close it and press Update register.
    - Save the settings as a profile; profiles from the earlier tool work here. While exporting, everything except Cancel is locked.
13. Revisions page (tab at the top): the revisions of the model, and a table of sheets and revisions. The search, filters and ticks are the same as on the Sheets page.
    - Click a cell to put a revision on a sheet or take it off; with several rows selected, all of them change. The change waits in blue: Preview changes and Apply come next. A dot means a revision cloud puts it there; issued revisions are locked.
    - Put on ticked and Take off ticked do the same for every ticked sheet.
    - New revision...: description, date, issued to and by. It is made at once and can go on the ticked sheets, which waits for Apply.
    - Remove clouds...: choose revisions, clouds on sheets or in views, and all or only the ticked sheets. The list shows every cloud before it is deleted, with the reason when one cannot be. Keep the revisions on the sheets leaves the revision schedule as it is.

Last Updates:
- [31.12.2026] 1.14.1.0 -- A value somebody changed in Revit after the list was read is never overwritten: that cell stays blue and red with the new value in its note, the rest is applied.
- [31.12.2026] 1.14.0.0 -- Export list: show all, ticked, unticked, problems or failed files, search, sorting, Paper and Orientation columns. Tick, untick and invert in the cell menu; a search box in the column menu; the window fits the screen and opens where you left it
- [31.12.2026] 1.13.0.0 -- Revisions page: the model's revisions, a table of sheets and revisions to click in, New revision, and Remove clouds with a list of every cloud before it is deleted
- [31.12.2026] 1.13.0.0 -- Fixed (against the earlier tool): one cloud that cannot be deleted no longer stops the others; clouds in views and legends count for every sheet that shows them; tags are deleted and counted with their cloud
- [30.12.2026] 1.12.0.0 -- Excel > Export into a template: your own formatted workbook (a TIDP or any list) filled with the ticked or shown sheets, in a new file; several templates can be saved
- [30.12.2026] 1.11.0.0 -- Excel menu: export the sheet list, edit it in Excel and import it back; only the cells you changed come back, as waiting edits in the grid.
- [30.12.2026] 1.11.0.0 -- Fixed: 001 or 1-2 typed in an exported list stays text; a number with a hidden character no longer comes back as a change; a list exported last week no longer puts old values back
- [30.12.2026] 1.10.0.0 -- Link Excel: a TIDP or any sheet list; Sync now compares it with the sheets and changes only the rows you tick, in one undo step; the link is saved in the model and the workbook is never changed
- [29.12.2026] 1.9.0.0 -- New sheet menu: blank sheets, from a template sheet, one per level, from views, from an Excel list, placeholders; every number and name is shown and can be changed before anything is made
- [29.12.2026] 1.9.0.0 -- Placeholders in the grid through a filter, with Convert...; they stay out of Export and Sets
- [29.12.2026] 1.9.0.0 -- Fixed: an Excel row with an unknown title block or view is reported, not made without it; the Title block filter finds sheets with no title block or with several
- [29.12.2026] 1.8.0.0 -- Export page: views and schedules as a source, DGN, DWF, images, NWC, IFC with IDS check, schedules to Excel, export folders, issue record with register, CSV report
- [29.12.2026] 1.8.0.0 -- Fixed (also in the earlier tool): a DGN no longer fails on elements DGN cannot hold; JPG and TIFF files are found when skipping existing ones; an IDS report left open in Excel no longer fails the IFC; numbers with a decimal comma reach Excel correctly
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
        'Sheet Studio | Version = 1.14.1.0 | `{0}`'.format(os.path.abspath(__file__)))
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
