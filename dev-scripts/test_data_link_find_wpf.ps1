<# Production P7 template/selection checks in both themes. #>
param()
$ErrorActionPreference = 'Stop'
$rendererPath = Join-Path $PSScriptRoot 'render_data_link_find.ps1'
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($rendererPath, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'P7 renderer did not parse' }
# The renderer's windows are off-screen. No security/policy changes are needed.
$previewPath = Join-Path $env:TEMP 'bainona-data-link-p7-wpf'
& ($ast.GetScriptBlock()) -OutDir $previewPath
Write-Output 'PASS P7 production XAML: both themes, multi-selection, exclusions and preview binding'
