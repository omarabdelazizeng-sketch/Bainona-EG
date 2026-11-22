<# Populated P4 previews from production XAML/templates, using render_xaml.ps1.
   Offline sample data only. Does not launch Revit or alter user settings. #>
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $repo 'docs\mockups\data-link\renders' }
$tool = Join-Path $repo 'Bainona-EG.extension\Bainona.tab\Parameters.panel\col1.stack\Data Link.pushbutton'
$renderer = [IO.File]::ReadAllText((Join-Path $repo 'dev-scripts\render_xaml.ps1'))
$renderer = [regex]::Replace($renderer, '(?s)\nparam\(.*?\r?\n\)', '')
$renderer = $renderer.Replace('$repo = Split-Path -Parent $PSScriptRoot', ('$repo = ''' + $repo.Replace("'", "''") + ''''))
$roomSetup = @'
$win.FindName('UI_tabs').SelectedIndex = 1
$win.FindName('UI_element_sidebar').Visibility = 'Collapsed'
$win.FindName('UI_room_sidebar').Visibility = 'Visible'
$win.FindName('UI_profiles_panel').Visibility = 'Collapsed'
$win.FindName('UI_data_heading').Text = 'ROOMS'
$win.FindName('UI_project').Text = 'Offline sample | Rooms & Spaces P4 | No live model data'
$win.FindName('UI_empty').Visibility = 'Collapsed'
$win.FindName('UI_status').Text = '6 rooms | 1 new unplaced row staged | OFFLINE SAMPLE'
$win.FindName('UI_grid_hint').Text = 'Edit Number / Name and added parameters | Phase, Level and Area are read-only | New rows are reviewed before Apply'
$win.FindName('UI_room_status').ItemsSource = @('All statuses','Placed','Unplaced','Not enclosed','Redundant')
$win.FindName('UI_room_level').ItemsSource = @('All levels','Level 01','Level 02')
$win.FindName('UI_room_phase').ItemsSource = @('All phases','New Construction')
foreach ($name in @('UI_room_status','UI_room_level','UI_room_phase')) { $win.FindName($name).SelectedIndex = 0 }
$win.FindName('UI_rooms_spaces').IsEnabled = $true
foreach ($name in @('UI_columns','UI_import','UI_clear','UI_apply')) { $win.FindName($name).IsEnabled = $true }
$grid = $win.FindName('UI_elements_grid')
$python = [IO.File]::ReadAllText((Join-Path $tool 'dl_window.py'))
$templates = [regex]::Matches($python, "(?s)XamlReader.Parse\('''(.*?)'''")
if ($templates.Count -ne 2) { throw 'Expected shared production templates' }
$tick = New-Object Windows.Controls.DataGridTemplateColumn
$tick.Width = 34
$tick.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[0].Groups[1].Value)
$grid.Columns.Add($tick)
$labels = @('Element ID','Status','Number','Name','Level','Phase','Area','Department')
for ($index = 0; $index -lt $labels.Count; $index++) {
    if ($index -lt 2) {
        $column = New-Object Windows.Controls.DataGridTextColumn
        $column.Binding = New-Object Windows.Data.Binding("C$index")
        $column.ElementStyle = $win.FindResource('CellText')
    } else {
        $column = New-Object Windows.Controls.DataGridTemplateColumn
        $column.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[1].Groups[1].Value.Replace('%d', [string]$index))
    }
    $column.Header = $labels[$index]
    $column.Width = if ($index -eq 0) { 100 } elseif ($index -eq 3) { 170 } else { 135 }
    $grid.Columns.Add($column)
}
$table = New-Object Data.DataTable
foreach ($name in @('Ticked','CanTick')) { [void]$table.Columns.Add($name, [bool]) }
for ($index = 0; $index -lt $labels.Count; $index++) {
    foreach ($prefix in @('C','S','R')) { [void]$table.Columns.Add($prefix + $index, [string]) }
}
$roomSamples = @(
    @('491913','Placed','001','Meeting room','Level 01','New Construction','24.50 m2','Administration'),
    @('491914','Placed','002','Office','Level 01','New Construction','16.20 m2','Design'),
    @('491915','Unplaced','003','Store','','New Construction','0.00 m2','Operations'),
    @('491916','Not enclosed','004','Lobby','Level 02','New Construction','0.00 m2','Common'),
    @('491917','Redundant','005','Office duplicate','Level 02','New Construction','0.00 m2','Design'),
    @('','New (unplaced)','006','New meeting room','','New Construction','','Administration')
)
foreach ($sample in $roomSamples) {
    $row = $table.NewRow()
    $row.Ticked = $false
    $row.CanTick = $true
    for ($index = 0; $index -lt $labels.Count; $index++) {
        $row['C' + $index] = $sample[$index]
        $row['S' + $index] = if ($sample[1] -eq 'New (unplaced)') { 'staged' } elseif ($index -in @(4,5,6)) { 'readonly' } else { 'value' }
        $row['R' + $index] = if ($index -in @(4,5,6)) { 'Read-only spatial information' } else { '' }
    }
    $table.Rows.Add($row)
}
$grid.ItemsSource = $table.DefaultView
'@
$previewSetup = @'
$win.FindName('UI_file').Text = 'Rooms P4.xlsx | OFFLINE SAMPLE'
$win.FindName('UI_count_new_unplaced').Text = '3'
$win.FindName('UI_count_rows_matched').Text = '12'
$win.FindName('UI_count_change').Text = '2'
$win.FindName('UI_count_problem').Text = '1'
$win.FindName('UI_stage_summary').Text = '2 cells / 3 new unplaced rows | then press Apply'
$win.FindName('UI_skipped').Text = 'Level is information only; new unplaced rooms/spaces have no level until placed in Revit.'
$table = New-Object Data.DataTable
foreach ($name in @('Element','Category','Parameter','RevitValue','FileValue','Status','Detail','Resolution')) { [void]$table.Columns.Add($name, [string]) }
[void]$table.Rows.Add('(new)','Rooms','Create unplaced room','','006 | Meeting room | New Construction','New (unplaced)','Level is information only until placed in Revit.','Keep Revit')
[void]$table.Rows.Add('(new)','Rooms','Create unplaced room','','007 | Office | New Construction','New (unplaced)','Level is information only until placed in Revit.','Keep Revit')
[void]$table.Rows.Add('(new)','Rooms','Create unplaced room','','008 | Store | New Construction','New (unplaced)','Level is information only until placed in Revit.','Keep Revit')
[void]$table.Rows.Add('(new)','Rooms','Create unplaced room','','001 | Meeting room | New Construction','Problem','Number + Name already exists in this phase.','Keep Revit')
$win.FindName('UI_import_grid').ItemsSource = $table.DefaultView
'@
foreach ($Theme in @('light','dark')) {
    foreach ($name in @('DataLinkUI','ImportPreviewUI')) {
        $Xaml = Join-Path $tool ($name + '.xaml')
        $Out = Join-Path $OutDir ($name + '-P4-' + $Theme + '.png')
        $SampleRows = 0
        $SampleData = $null
        $MaxWidth = 1600
        $MaxHeight = 1000
        $Tab = if ($name -eq 'DataLinkUI') { 1 } else { 0 }
        $setup = if ($name -eq 'DataLinkUI') { $roomSetup } else { $previewSetup }
        $source = $renderer.Replace('# --- optional sample rows', $setup + "`n# --- optional sample rows")
        & ([scriptblock]::Create($source))
        if (-not (Test-Path -LiteralPath $Out)) { throw "Render missing: $Out" }
    }
}
