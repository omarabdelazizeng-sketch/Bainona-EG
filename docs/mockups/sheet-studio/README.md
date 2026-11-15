# Sheet Studio visual mockups

Static WPF approval windows for the four Sheet Studio tabs and the four New Sheets sources, using the repository's shared styles and light/dark theme tokens. Nothing here is loaded by pyRevit. No model, export, filtering, drag-and-drop, file import, or creation actions are implemented; `UIe_*` attributes only describe future event hooks and are stripped by the renderer.

Re-render on Windows with WPF and Windows PowerShell:

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File docs/mockups/sheet-studio/render.ps1
```

The script writes 12 PNGs to `renders/`: four main tabs and the Template / Views sources in both themes. `sample-data.json` populates every named grid, list and sheet-card ItemsControl. The renderer's `-Tab` selects any `UI_tabs*` control; use indices 2 and 3 manually to inspect the Excel / CSV and Placeholders source pages.

The settings panel scrolls to the naming, output and profile sections; the export button remains fixed. Search prompts are static text. View cards illustrate a potential drag layout. The shared pending preview is a separate, fixed example across sources. Numbering previews are illustrative and do not check uniqueness against the sample project. The export queue shows 12 representative rows from a 24-sheet selection; all data and project counts are fictional.
