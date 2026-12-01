<#
.SYNOPSIS
  Render the four Data Link approval views in light and dark without Revit.
.EXAMPLE
  powershell -NoProfile -STA -ExecutionPolicy Bypass -File docs/mockups/data-link/render.ps1
#>
param()
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$renderer = Join-Path $repo 'dev-scripts\render_xaml.ps1'
$samples = Join-Path $PSScriptRoot 'sample-data.json'
$renders = Join-Path $PSScriptRoot 'renders'
$states = @(
    @{ Xaml = 'DataLinkUI.xaml'; Prefix = 'data-link-elements'; Tab = 0 },
    @{ Xaml = 'DataLinkUI.xaml'; Prefix = 'data-link-rooms'; Tab = 1 },
    @{ Xaml = 'ImportPreviewUI.xaml'; Prefix = 'import-preview' },
    @{ Xaml = 'ColumnsUI.xaml'; Prefix = 'columns' }
)
foreach ($state in $states) {
    foreach ($theme in @('light', 'dark')) {
        $out = Join-Path $renders ('{0}-{1}.png' -f $state.Prefix, $theme)
        $renderArgs = @{
            Xaml = (Join-Path $PSScriptRoot $state.Xaml)
            Theme = $theme
            Out = $out
            SampleData = $samples
            MaxWidth = 1600
            MaxHeight = 1000
        }
        # Separate STA processes isolate WPF resources and dispatcher state.
        # A script-to-native-process splat must be an argument array, not a hashtable.
        $nativeArgs = @('-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', $renderer,
            '-Xaml', $renderArgs.Xaml, '-Theme', $renderArgs.Theme, '-Out', $renderArgs.Out,
            '-SampleData', $renderArgs.SampleData, '-MaxWidth', $renderArgs.MaxWidth,
            '-MaxHeight', $renderArgs.MaxHeight)
        if ($state.ContainsKey('Tab')) { $nativeArgs += @('-Tab', $state.Tab) }
        & powershell @nativeArgs
        if ($LASTEXITCODE -ne 0) { throw ('Render failed: {0} (exit {1})' -f $out, $LASTEXITCODE) }
    }
}
Write-Output 'Summary: 8 rendered, 0 failed'
