<# Populated P7 production-XAML preview and WPF smoke checks, no Revit.
   Uses the standard renderer; sample data is explicitly fictional. #>
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $repo 'docs\mockups\data-link\renders' }
$tool = Join-Path $repo 'Bainona-EG.extension\Bainona.tab\Parameters.panel\col1.stack\Data Link.pushbutton'
$renderer = [IO.File]::ReadAllText((Join-Path $repo 'dev-scripts\render_xaml.ps1'))
$renderer = [regex]::Replace($renderer, '(?s)\nparam\(.*?\r?\n\)', '')
$renderer = $renderer.Replace('$repo = Split-Path -Parent $PSScriptRoot', ('$repo = ''' + $repo.Replace("'", "''") + ''''))
$setup = @'
Add-Type -AssemblyName System.Data
$win.FindName('UI_tabs').SelectedIndex = 3
$win.FindName('UI_data_workspace').Visibility = 'Collapsed'
$win.FindName('UI_find_workspace').Visibility = 'Visible'
$win.FindName('UI_project').Text = 'Offline sample | Find & Replace P7 | No live model data'
$win.FindName('UI_find_source').Text = "Elements`n5 loaded rows | 2 ticked"
$win.FindName('UI_find_match').SelectedIndex = 5
$win.FindName('UI_find_text').IsEnabled = $false
$win.FindName('UI_find_action').SelectedIndex = 1
$win.FindName('UI_find_value').Text = 'OA-'
$win.FindName('UI_find_counts').Text = "5 rows | 5 matched | 3 will change | 1 skipped read-only | 1 unchanged`n0 cannot clear | 0 missing cells | 0 non-text cells skipped"
$win.FindName('UI_find_empty').Visibility = 'Collapsed'
$win.FindName('UI_find_stage').IsEnabled = $true
$win.FindName('UI_status').Text = '5 loaded rows | 2 ticked | Preview only | OFFLINE SAMPLE'
$columns = New-Object Data.DataTable
foreach ($name in @('Id','Label','Reason')) { [void]$columns.Columns.Add($name, [string]) }
[void]$columns.Columns.Add('Eligible', [bool])
[void]$columns.Rows.Add('comments','Comments','String | instance',$true)
[void]$columns.Rows.Add('mark','Mark','String | instance',$true)
[void]$columns.Rows.Add('typeComments','Type Comments','String | type',$true)
[void]$columns.Rows.Add('type','Family : Type','Excluded: ElementId; text operations require String storage',$false)
[void]$columns.Rows.Add('width','Width','Excluded: Double; text operations require String storage',$false)
[void]$columns.Rows.Add('count','Count','Excluded: Integer; text operations require String storage',$false)
[void]$columns.Rows.Add('yesno','Is external','Excluded: YesNo; text operations require String storage',$false)
$list = $win.FindName('UI_find_columns')
$list.ItemContainerStyle.BasedOn = $win.FindResource([Windows.Controls.ListBoxItem])
$list.ItemsSource = $columns.DefaultView
$list.SelectedIndex = 0
$preview = New-Object Data.DataTable
foreach ($name in @('Element','Column','Current','New','Status','Reason')) { [void]$preview.Columns.Add($name, [string]) }
$arabic = [string][char]0x0628 + [char]0x0627 + [char]0x0628
[void]$preview.Rows.Add('21474836550','Comments','001','OA-001','Will change','')
[void]$preview.Rows.Add('21474836551','Comments',($arabic + ' 002'),('OA-' + $arabic + ' 002'),'Will change','')
[void]$preview.Rows.Add('21474836552','Comments','OA-003','OA-003','Unchanged','Prefix already present')
[void]$preview.Rows.Add('21474836553','Comments','004','OA-004','Skipped read-only','Driven by global parameter')
[void]$preview.Rows.Add('21474836554','Comments','005','OA-005','Will change','')
$win.FindName('UI_find_preview').ItemsSource = $preview.DefaultView
'@
$checks = @'
# Check actual WPF container bindings, not just XML shape.
$list = $win.FindName('UI_find_columns')
if ($list.SelectionMode -ne 'Multiple') { throw 'P7 requires multi-column selection' }
for ($index = 0; $index -lt $columns.Rows.Count; $index++) {
    $container = $list.ItemContainerGenerator.ContainerFromIndex($index)
    if ($null -eq $container -or $container.IsEnabled -ne [bool]$columns.Rows[$index].Eligible) {
        throw "Excluded column enabled or missing container: $index"
    }
}
[void]$list.SelectedItems.Add($list.Items[1])
if ($list.SelectedItems.Count -ne 2) { throw 'P7 multi-column selection lost' }
[void]$list.SelectedItems.Remove($list.Items[1])
if ($win.FindName('UI_find_preview').Items.Count -ne 5) { throw 'P7 preview binding lost rows' }
foreach ($name in @('UI_find_run','UI_find_stage','UI_find_counts','UI_find_columns','UI_find_preview')) {
    $control = $win.FindName($name)
    if ($control.ActualWidth -le 0 -or $control.ActualHeight -le 0) { throw "P7 control collapsed: $name" }
}
'@
foreach ($Theme in @('light','dark')) {
    $Xaml = Join-Path $tool 'DataLinkUI.xaml'
    $Out = Join-Path $OutDir ('DataLinkUI-P7-' + $Theme + '.png')
    $SampleRows = 0
    $SampleData = $null
    $MaxWidth = 1600
    $MaxHeight = 1000
    $Tab = 3
    $source = $renderer.Replace('# --- optional sample rows', $setup + "`n# --- optional sample rows")
    $source = $source.Replace('$target = $win.Content', $checks + "`n" + '$target = $win.Content')
    & ([scriptblock]::Create($source))
    if (-not (Test-Path -LiteralPath $Out)) { throw "Render missing: $Out" }
}
