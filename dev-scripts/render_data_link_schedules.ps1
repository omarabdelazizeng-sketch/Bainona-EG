<# Populated P5 light/dark previews from production XAML and cell templates.
   Offline sample data only. Uses render_xaml.ps1; never opens Revit. #>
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
$win.FindName('UI_tabs').SelectedIndex = 2
$win.FindName('UI_element_sidebar').Visibility = 'Collapsed'
$win.FindName('UI_room_sidebar').Visibility = 'Collapsed'
$win.FindName('UI_schedule_sidebar').Visibility = 'Visible'
$win.FindName('UI_profiles_panel').Visibility = 'Collapsed'
$win.FindName('UI_columns').IsEnabled = $false
$win.FindName('UI_data_heading').Text = 'SCHEDULE ELEMENTS'
$win.FindName('UI_project').Text = 'Offline sample | Schedules P5 | No live model data'
$win.FindName('UI_empty').Visibility = 'Collapsed'
$win.FindName('UI_status').Text = '5 elements | 5 shown | 1 ticked | 2 cells staged | OFFLINE SAMPLE'
$win.FindName('UI_grid_hint').Text = 'Element view | Grouping, sorting and totals are not reproduced | Hidden fields included | Type edits affect all instances'
$win.FindName('UI_schedule_list').ItemsSource = @('L01 Door Schedule','L02 Door Schedule','Room Finish Schedule','Wall Types')
$win.FindName('UI_schedule_list').SelectedIndex = 0
$win.FindName('UI_schedule_count').Text = '4 regular schedules'
$win.FindName('UI_schedule_summary').Text = "Doors`n5 element rows loaded"
foreach ($name in @('UI_export','UI_import','UI_clear','UI_apply')) { $win.FindName($name).IsEnabled = $true }
$grid = $win.FindName('UI_elements_grid')
$python = [IO.File]::ReadAllText((Join-Path $tool 'dl_window.py'))
$templates = [regex]::Matches($python, "(?s)XamlReader.Parse\('''(.*?)'''")
if ($templates.Count -ne 2) { throw 'Expected shared production templates' }
$tick = New-Object Windows.Controls.DataGridTemplateColumn
$tick.Width = 34
$tick.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[0].Groups[1].Value)
$grid.Columns.Add($tick)
$labels = @('Element ID','Family','Type','Family : Type','Mark','Type code','Fire rating','Calculated','Count')
$widths = @(100,100,90,170,100,110,110,110,80)
for ($index = 0; $index -lt $labels.Count; $index++) {
    if ($index -lt 3) {
        $column = New-Object Windows.Controls.DataGridTextColumn
        $column.Binding = New-Object Windows.Data.Binding("C$index")
        $column.ElementStyle = $win.FindResource('CellText')
    } else {
        $column = New-Object Windows.Controls.DataGridTemplateColumn
        $column.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[1].Groups[1].Value.Replace('%d', [string]$index))
    }
    $column.Header = $labels[$index]
    $column.Width = $widths[$index]
    $grid.Columns.Add($column)
}
$table = New-Object Data.DataTable
foreach ($name in @('Ticked','CanTick')) { [void]$table.Columns.Add($name, [bool]) }
for ($index = 0; $index -lt $labels.Count; $index++) {
    foreach ($prefix in @('C','S','R')) { [void]$table.Columns.Add($prefix + $index, [string]) }
}
for ($number = 1; $number -le 5; $number++) {
    $sample = @([string](491910 + $number),'OA Door','D2','OA Door : D2',('00' + $number),'DT-01','60 min',([string][char]0x2014),([string][char]0x2014))
    $row = $table.NewRow()
    $row.Ticked = $number -eq 2
    $row.CanTick = $true
    for ($index = 0; $index -lt $labels.Count; $index++) {
        $row['C' + $index] = $sample[$index]
        $row['S' + $index] = if ($index -ge 7) { 'readonly' } elseif ($number -eq 2 -and $index -in @(4,5)) { 'staged' } else { 'value' }
        $row['R' + $index] = if ($index -eq 7) { 'Schedule-only field (Formula)' } elseif ($index -eq 8) { 'Schedule-only field (Count)' } elseif ($index -eq 5) { 'Type parameter: affects all instances' } else { '' }
    }
    [void]$table.Rows.Add($row)
}
$grid.ItemsSource = $table.DefaultView
'@
foreach ($Theme in @('light','dark')) {
    $Xaml = Join-Path $tool 'DataLinkUI.xaml'
    $Out = Join-Path $OutDir ('DataLinkUI-P5-' + $Theme + '.png')
    $SampleRows = 0
    $SampleData = $null
    $MaxWidth = 1600
    $MaxHeight = 1000
    $Tab = 2
    $source = $renderer.Replace('# --- optional sample rows', $setup + "`n# --- optional sample rows")
    & ([scriptblock]::Create($source))
    if (-not (Test-Path -LiteralPath $Out)) { throw "Render missing: $Out" }
}
