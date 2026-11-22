<# Render the production XAML with detached sample state; no Revit or Python UI.
   Uses render_xaml.ps1's real WPF loader in both themes, including minimum size.
   AST invocation matches run_checks.py and changes no execution-policy setting.
#>
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..'))
$button = Join-Path $repo 'Bainona-EG.extension/Bainona.tab/Template.panel/col2.stack/Merge & Purge Styles.pushbutton'
$source = Join-Path $button 'MergePurgeUI.xaml'
$renders = Join-Path $PSScriptRoot 'renders'
[void][IO.Directory]::CreateDirectory($renders)
$tokens = $null
$parseErrors = $null
$renderer = [System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $repo 'dev-scripts/render_xaml.ps1'), [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Renderer parse failed' }
$temporaryXaml = Join-Path $renders '.render-state.xaml'
$temporaryData = Join-Path $renders '.render-data.json'

[xml]$markup = [IO.File]::ReadAllText($source)
$namespaces = New-Object Xml.XmlNamespaceManager($markup.NameTable)
$namespaces.AddNamespace('x', 'http://schemas.microsoft.com/winfx/2006/xaml')
function Control([string]$name) {
    return $markup.SelectSingleNode("//*[@x:Name='$name']", $namespaces)
}
function Kind([string]$label) {
    $combo = Control 'UI_kind'
    while ($combo.HasChildNodes) { [void]$combo.RemoveChild($combo.FirstChild) }
    $item = $markup.CreateElement('ComboBoxItem', 'http://schemas.microsoft.com/winfx/2006/xaml/presentation')
    $item.SetAttribute('Content', $label)
    [void]$combo.AppendChild($item)
    $combo.SetAttribute('SelectedIndex', '0')
}
try {
    (Control 'UI_plan_title').SetAttribute('Text', 'STAGED PLAN  /  2 styles')
    (Control 'UI_count').SetAttribute('Text', '5 styles visible')
    Kind 'Text types'
    $markup.Save($temporaryXaml)
    foreach ($theme in @('light', 'dark')) {
        & ($renderer.GetScriptBlock()) -Xaml $temporaryXaml -Theme $theme `
            -Out (Join-Path $renders "$theme.png") -SampleData (Join-Path $PSScriptRoot 'sample-data.json')
    }

    # A second state proves the longest warning and confirmation fit at minimum size.
    $markup.DocumentElement.SetAttribute('Width', '1060')
    $markup.DocumentElement.SetAttribute('Height', '780')
    Kind 'Line patterns'
    (Control 'UI_scope').SetAttribute('Text', 'Category/subcategory Projection and Cut slots only. Counts are slots.')
    (Control 'UI_count').SetAttribute('Text', '3 styles visible')
    (Control 'UI_warning_box').SetAttribute('Visibility', 'Visible')
    (Control 'UI_warning').SetAttribute('Text', 'Usage counts cover the scan below only. View/filter graphic overrides are NOT scanned. Deleting a pattern can change those graphics. Line-pattern family-internal uses are NOT scanned. Unscanned line-pattern uses fall back to Solid when the source is deleted. Review the model after applying.')
    (Control 'UI_confirm').SetAttribute('Text', 'Confirm deletion of 1 source styles; 12 users/slots will move. Click the red button again. Close cancels.')
    (Control 'UI_merge').SetAttribute('Content', 'Delete 1 styles')
    (Control 'UI_merge').SetAttribute('Style', '{DynamicResource BrandDangerButton}')
    $markup.Save($temporaryXaml)
    $data = @{
        UI_styles = @(
            @{Name='Office Dash copy [41001]';Uses=12;Group='G01';Builtin='';CanMerge=$true;TargetId=41002;Targets=@(@{Id=41002;Label='Office Dash [41002]'});CanPurge=$false;Purge=$false},
            @{Name='Office Dash [41002]';Uses=36;Group='G01';Builtin='';CanMerge=$false;Targets=@();CanPurge=$false;Purge=$false},
            @{Name='Legacy Dash 001 [41003]';Uses=0;Group='';Builtin='';CanMerge=$false;Targets=@();CanPurge=$true;Purge=$true})
        UI_plan = @(
            @{Kind='Line patterns';Source='Office Dash copy [41001]';Target='Office Dash [41002]';Uses=12},
            @{Kind='Line patterns';Source='Legacy Dash 001 [41003]';Target='Delete unused';Uses=0})
    }
    [IO.File]::WriteAllText($temporaryData, ($data | ConvertTo-Json -Depth 8))
    foreach ($theme in @('light', 'dark')) {
        & ($renderer.GetScriptBlock()) -Xaml $temporaryXaml -Theme $theme `
            -Out (Join-Path $renders "$theme-confirm.png") -SampleData $temporaryData
    }
} finally {
    Remove-Item -LiteralPath $temporaryXaml, $temporaryData -Force -ErrorAction SilentlyContinue
}
