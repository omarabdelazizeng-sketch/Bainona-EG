# Excel Table — Architecture & Roadmap

**Tool:** Excel Table (`Sheets.panel/Excel Table.pushbutton`)  
**Version:** `1.0.0.0` (pending test)  
**Author:** Omar Abdelaziz  
**Date:** 2026-11-21  

---

## 1. Problem & Objectives

Design and engineering documentation frequently requires large non-BIM calculation tables (general notes, code compliance matrices, structural design summaries, hydraulic calculations, cable schedules) authored in Microsoft Excel to be placed onto Revit sheets with high graphic fidelity.

Traditional approaches suffer from major limitations:
- **Pasted Images:** Become blurry or unreadable when exported to PDF/DWG, cannot be re-synced cleanly, and bloat model file sizes.
- **AutoCAD OLE Links / DXF:** Suffer from font mismatches, lost formatting, and broken cross-platform paths.
- **Native Schedule Views:** Rigid data schemas that require dummy parameter bindings or shared parameters that litter the project database.

**Bainona Excel Table** brings Excel ranges directly into native Revit drafting views as crisp, vector Text Notes and Detail Curves, keeping live link records in `%APPDATA%\Bainona\excel_table\links.json` so tables can be refreshed with one click when external spreadsheets change.

---

## 2. Architecture & Coordinate System

```
[ Excel Workbook (.xlsx) ]
           │
           ▼
[ pure-Python xlsx_core reader ]
           │
           ▼
[ excel_table_logic.py (Pure IronPython / CPython) ]
  • Range parsing (A1:F20, whole used sheet)
  • Trailing whitespace / blank trimming
  • Column widths (character count × scale mm/char, min/max bounds)
  • Row heights (line count × line spacing)
  • Text placements (row, col, x, y, bold, alignment)
  • Internal grid lines & outer bounding borders
           │
           ▼
[ WPF Modal UI (OABaseWindow, Field Atlas Blue) ]
  • Browse .xlsx (.xls/.xlsm rejected with inline guidance)
  • 30-row live preview grid
  • Text type, Line styles, Scale, Header bold, Target drafting view
  • Stashes choices into result_action / payload and closes
           │
           ▼
[ script.py (Revit Transactions outside ShowDialog) ]
  • Create / Update in a single atomic Transaction
  • Scale = 1: 1 paper mm = 1 model mm = 1 / 304.8 ft
  • Places native TextNote and DetailCurve elements
  • Tags view via BuiltInParameter.VIEW_DESCRIPTION (no LookupParameter writes)
  • Updates %APPDATA%\Bainona\excel_table\links.json
  • Reopens modal UI with inline completion status
```

### Coordinate & Unit Math
Revit internal coordinates are decimal feet ($1\text{ ft} = 304.8\text{ mm}$).
In a Drafting View with `ViewDrafting.Scale = 1`:
$$\text{Revit Model Length (ft)} = \frac{\text{Paper mm}}{304.8}$$
- **Horizontal ($+X$):** Columns progress left-to-right from $X=0.0$ to $X=\text{Total Width}$.
- **Vertical ($-Y$):** Drafting view coordinates follow Revit's $Y$-up axis; table rows start at $Y=0.0$ and cascade downwards into negative $Y$.
- **Text Anchors:** Text Note origins are placed at $(X_{\text{col}} + \text{padding}, Y_{\text{row\_top}} - \text{padding})$, respecting left, center, and right text alignments.

---

## 3. Link Record Schema v1

Link records are stored in `%APPDATA%\Bainona\excel_table\links.json`, keyed by the drafting view's `UniqueId`:

```json
{
  "f18b321a-429a-4c12-921d-720138da01e2-00049281": {
    "source_path": "C:\\Projects\\Specs\\Equipment_Summary.xlsx",
    "sheet": "Summary",
    "range": "A1:F35",
    "view_unique_id": "f18b321a-429a-4c12-921d-720138da01e2-00049281",
    "text_type": "Bainona 2.5mm",
    "line_style": "Thin Lines",
    "border_style": "Wide Lines",
    "scale": 2.5,
    "header_bold": true,
    "last_sync": "2026-11-21T23:00:00Z",
    "source_mtime": 1732230000.0
  }
}
```

### Status Logic
- **`Up to date`:** Source file exists and `os.path.getmtime(source_path) <= source_mtime + 1.0s`.
- **`Source changed`:** Source file mtime exceeds recorded mtime by $> 1.0\text{s}$.
- **`Source missing`:** `os.path.isfile(source_path)` returns `False`.
- **`View deleted`:** `doc.GetElement(view_unique_id)` returns `None` (offers Unlink).

---

## 4. Future Backlog (v1.1+)

1. **Schedule Output:**
   Support outputting tables as native Revit Schedule Views (`ViewSchedule`) using temporary or unbound parameters for offices that forbid drafting-view tables.
2. **Cell Images / Logos:**
   Extract embedded PNG/JPEG raster logos from Excel cells and place them as native `ImageData` / `ImageInstance` annotations in the header cells.
3. **Auto-Sync on Open / DocumentOpened Hook:**
   Add an opt-in project setting in `Bainona-EG.extension/hooks/document-opened.py` that silently inspects linked tables and notifies the user if external Excel files have changed since the last model session.
4. **Named Ranges & Auto-Fit:**
   Add support for Excel defined names (`Workbook.DefinedNames`) and auto-fitting text line wrapping with exact font metrics.
