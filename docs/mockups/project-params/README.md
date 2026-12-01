# Project Parameters WPF renders

`renders/light.png` and `renders/dark.png` show the Categories pane. The `-shared`
and `-preview` variants show the other panes. All six were rendered with the
real shared OAStyles/theme dictionaries and visually inspected. These are
illustrative detached sample rows from `sample-data.json`, not a Revit snapshot.
Filter values, counters and preview text are populated by Python in the live
window; the standalone XAML renderer shows their initial placeholders.

Reproduce from the repo root in STA PowerShell without changing execution policy:

```powershell
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path (Get-Location) 'dev-scripts\render_xaml.ps1'),
    [ref]$tokens, [ref]$parseErrors)
& ($ast.GetScriptBlock()) `
    -Xaml 'Bainona-EG.extension/Bainona.tab/Parameters.panel/Project Parameters.pushbutton/ProjectParamsUI.xaml' `
    -Theme light -Tab 0 -SampleData 'docs/mockups/project-params/sample-data.json' `
    -Out 'docs/mockups/project-params/renders/light.png'
```

Use dark for the other theme and Tab 1/2 for the shared-file/preview pane.
