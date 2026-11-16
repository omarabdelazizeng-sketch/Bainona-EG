<#
.SYNOPSIS
  Render the twelve Sheet Studio approval views without loading pyRevit.
.EXAMPLE
  powershell -NoProfile -STA -ExecutionPolicy Bypass -File docs/mockups/sheet-studio/render.ps1
#>
param()
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$renderer = Join-Path $repo 'dev-scripts\render_xaml.ps1'
$samples = Join-Path $PSScriptRoot 'sample-data.json'
$renders = Join-Path $PSScriptRoot 'renders'
$states = @(
    @{ Xaml = 'SheetStudioUI.xaml'; Prefix = 'sheet-studio'; Names = @('sheets', 'placeholders', 'revisions', 'export') },
    @{ Xaml = 'NewSheetsUI.xaml'; Prefix = 'new-sheets'; Names = @('template', 'views') }
)
foreach ($state in $states) {
    for ($index = 0; $index -lt $state.Names.Count; $index++) {
        foreach ($theme in @('light', 'dark')) {
            $out = Join-Path $renders ('{0}-{1}-{2}.png' -f $state.Prefix, $state.Names[$index], $theme)
            # Separate STA processes isolate WPF resources and dispatcher state.
            & powershell -NoProfile -STA -ExecutionPolicy Bypass -File $renderer `
                -Xaml (Join-Path $PSScriptRoot $state.Xaml) -Theme $theme -Out $out `
                -SampleData $samples -Tab $index -MaxWidth 1600 -MaxHeight 1000
            if ($LASTEXITCODE -ne 0) { throw ('Render failed: {0} (exit {1})' -f $out, $LASTEXITCODE) }
        }
    }
}

$dialogs = @(
    @{ Xaml = 'ExportProgressUI.xaml'; Prefix = 'export-progress'; MaxWidth = 800; MaxHeight = 600 },
    @{ Xaml = 'FolderTreeUI.xaml'; Prefix = 'folder-tree'; MaxWidth = 1000; MaxHeight = 700 }
)
foreach ($dlg in $dialogs) {
    foreach ($theme in @('light', 'dark')) {
        $out = Join-Path $renders ('{0}-{1}.png' -f $dlg.Prefix, $theme)
        & powershell -NoProfile -STA -ExecutionPolicy Bypass -File $renderer `
            -Xaml (Join-Path $PSScriptRoot $dlg.Xaml) -Theme $theme -Out $out `
            -SampleData $samples -MaxWidth $dlg.MaxWidth -MaxHeight $dlg.MaxHeight
        if ($LASTEXITCODE -ne 0) { throw ('Render failed: {0} (exit {1})' -f $out, $LASTEXITCODE) }
    }
}

# Scrolled Export tab settings panel renders (E4)
$scroller = Join-Path $PSScriptRoot 'render_scrolled.ps1'
foreach ($theme in @('light', 'dark')) {
    $out = Join-Path $renders ('sheet-studio-export-settings-{0}.png' -f $theme)
    & powershell -NoProfile -STA -ExecutionPolicy Bypass -File $scroller `
        -Xaml (Join-Path $PSScriptRoot 'SheetStudioUI.xaml') -Theme $theme -Out $out `
        -SampleData $samples -Tab 3 -ScrollControlName 'UI_export_settings_scroll' `
        -Width 1500 -Height 880
    if ($LASTEXITCODE -ne 0) { throw ('Render failed: {0} (exit {1})' -f $out, $LASTEXITCODE) }
}
