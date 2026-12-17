<# P6 populated previews using production XAML and the shared cell templates.
   Fixture data only. Calls render_xaml.ps1; does not load Revit. #>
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
$win.FindName('UI_project').Text = 'Offline sample | Linked models P6 | No live model data'
$win.FindName('UI_empty').Visibility = 'Collapsed'
$win.FindName('UI_status').Text = '6 rows | 2 linked rows ticked | 0 cells staged | OFFLINE SAMPLE'
$win.FindName('UI_include_links').IsChecked = $true
$win.FindName('UI_link_list').Visibility = 'Visible'
foreach ($name in @('Architecture : 001','MEP : 001')) {
    $box = New-Object Windows.Controls.CheckBox
    $text = New-Object Windows.Controls.TextBlock
    $text.Text = if ($name.StartsWith('Architecture')) { "$name`nInstances: 1 | Loaded" } else { "$name`nInstances: 1 | Not loaded | Unloaded link" }
    $text.TextWrapping = 'Wrap'
    $box.Content = $text
    $box.IsChecked = $name.StartsWith('Architecture')
    $box.IsEnabled = $box.IsChecked
    $box.Margin = '0,5,0,5'
    $box.ToolTip = if ($box.IsEnabled) { 'Linked rows are read-only' } else { 'Unloaded link' }
    [Windows.Controls.ToolTipService]::SetShowOnDisabled($box, $true)
    [void]$win.FindName('UI_link_list').Items.Add($box)
}
foreach ($name in @('Doors (6)','Walls (14)')) {
    $item = New-Object Windows.Controls.TreeViewItem
    $box = New-Object Windows.Controls.CheckBox
    $box.Content = $name
    $box.IsChecked = $name.StartsWith('Doors')
    $item.Header = $box
    [void]$win.FindName('UI_categories_tree').Items.Add($item)
}
$win.FindName('UI_category_count').Text = '1 checked'
$win.FindName('UI_scope_summary').Text = '20 instances in scope'
foreach ($name in @('UI_select','UI_show','UI_isolate','UI_section_box')) {
    $button = $win.FindName($name)
    $button.IsEnabled = $false
    $button.ToolTip = 'Linked element: model actions are unavailable in v1; untick linked rows'
}
$win.FindName('UI_export').IsEnabled = $true
$win.FindName('UI_import').IsEnabled = $true
$grid = $win.FindName('UI_elements_grid')
$python = [IO.File]::ReadAllText((Join-Path $tool 'dl_window.py'))
$templates = [regex]::Matches($python, "(?s)XamlReader.Parse\('''(.*?)'''")
if ($templates.Count -ne 2) { throw 'Expected the two production grid templates' }
$tick = New-Object Windows.Controls.DataGridTemplateColumn
$tick.Width = [Windows.Controls.DataGridLength]::new(34)
$tick.IsReadOnly = $true
$tick.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[0].Groups[1].Value)
$grid.Columns.Add($tick)
$labels = @('Element ID','Source','Category','Family','Type','Family : Type','Comments')
$widths = @(100,205,90,110,80,175,160)
for ($index = 0; $index -lt $labels.Count; $index++) {
    $column = New-Object Windows.Controls.DataGridTemplateColumn
    $column.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[1].Groups[1].Value.Replace('%d', [string]$index))
    $column.Header = $labels[$index]
    $column.IsReadOnly = $index -lt 5
    $column.Width = [Windows.Controls.DataGridLength]::new($widths[$index])
    $grid.Columns.Add($column)
}
$table = New-Object Data.DataTable
foreach ($name in @('Ticked','CanTick')) { [void]$table.Columns.Add($name, [bool]) }
for ($index = 0; $index -lt $labels.Count; $index++) {
    foreach ($prefix in @('C','S','R')) { [void]$table.Columns.Add($prefix + $index, [string]) }
}
for ($number = 1; $number -le 6; $number++) {
    $linked = $number -gt 2
    $sourceName = if ($linked) { 'Architecture : 001' } else { 'This model' }
    $sample = @([string](491910 + $number),$sourceName,'Doors','OA Door','D2','OA Door : D2',('Door 00' + $number))
    $row = $table.NewRow()
    $row.Ticked = $number -in @(3,4)
    $row.CanTick = $true
    for ($index = 0; $index -lt $labels.Count; $index++) {
        $row['C' + $index] = $sample[$index]
        $row['S' + $index] = if ($linked) { 'readonly' } else { 'value' }
        $row['R' + $index] = if ($linked) { 'Linked element' } else { '' }
    }
    [void]$table.Rows.Add($row)
}
$grid.ItemsSource = $table.DefaultView
'@
foreach ($Theme in @('light','dark')) {
    $Xaml = Join-Path $tool 'DataLinkUI.xaml'
    $Out = Join-Path $OutDir ('DataLinkUI-P6-' + $Theme + '.png')
    $SampleRows = 0
    $SampleData = $null
    $MaxWidth = 1600
    $MaxHeight = 1000
    $Tab = 0
    $source = $renderer.Replace('# --- optional sample rows', $setup + "`n# --- optional sample rows")
    & ([scriptblock]::Create($source))
    if (-not (Test-Path -LiteralPath $Out)) { throw "Render missing: $Out" }
}
