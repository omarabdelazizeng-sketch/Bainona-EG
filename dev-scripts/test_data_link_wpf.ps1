<# Runtime check of the production templates, binding and 20k-row virtualization.
   No Revit is loaded. Optional PreviewDir saves populated light/dark PNGs. #>
param([string]$PreviewDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml, System.Data
$repo = Split-Path -Parent $PSScriptRoot
$tool = Join-Path $repo 'Bainona-EG.extension\Bainona.tab\Parameters.panel\col1.stack\Data Link.pushbutton'
$lib = Join-Path $repo 'Bainona-EG.extension\lib'
$source = [IO.File]::ReadAllText((Join-Path $tool 'dl_window.py'))
$templates = [regex]::Matches($source, "(?s)XamlReader.Parse\('''(.*?)'''")
if ($templates.Count -ne 2) { throw 'Expected the two production grid templates' }
$cell = $templates[1].Groups[1].Value.Replace('%d', '4')

function Load-Window([string]$name, [string]$theme) {
    $text = [IO.File]::ReadAllText((Join-Path $tool $name))
    $text = [regex]::Replace($text, '\s+\w+="UIe_[^"]*"', '')
    $window = [Windows.Markup.XamlReader]::Parse($text)
    foreach ($path in @('OAStyles.xaml', $(if ($theme -eq 'dark') { 'themes\OAColors.Dark.xaml' }))) {
        if (-not $path) { continue }
        $dict = New-Object Windows.ResourceDictionary
        [Windows.ResourceDictionary].GetProperty('Source').SetValue($dict, [Uri](Join-Path $lib $path), $null)
        $window.Resources.MergedDictionaries.Add($dict)
    }
    $window.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
    $window.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')
    $logo = New-Object Windows.Media.Imaging.BitmapImage
    $logo.BeginInit()
    $logo.UriSource = [Uri](Join-Path $lib $(if ($theme -eq 'dark') { 'assets\logo-white.png' } else { 'assets\logo-blue.png' }))
    $logo.EndInit()
    $window.FindName('UI_brand_logo').Source = $logo
    $window.WindowStartupLocation = 'Manual'
    $window.Left = -20000
    $window.Top = -20000
    return $window
}
function Save-Preview($window, [string]$name) {
    if (-not $PreviewDir) { return }
    $image = New-Object Windows.Media.Imaging.RenderTargetBitmap([int]$window.ActualWidth, [int]$window.ActualHeight, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
    $image.Render($window)
    $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($image))
    $path = Join-Path $PreviewDir $name
    $stream = [IO.File]::Create($path)
    try { $encoder.Save($stream) } finally { $stream.Dispose() }
}
if ($PreviewDir) { [void][IO.Directory]::CreateDirectory($PreviewDir) }
foreach ($theme in @('light', 'dark')) {
    $window = Load-Window 'DataLinkUI.xaml' $theme
    try {
        $grid = $window.FindName('UI_elements_grid')
        $tick = New-Object Windows.Controls.DataGridTemplateColumn
        $tick.Header = New-Object Windows.Controls.CheckBox
        $tick.Width = 34
        $tick.CellTemplate = [Windows.Markup.XamlReader]::Parse($templates[0].Groups[1].Value)
        $grid.Columns.Add($tick)
        $labels = @('Element ID', 'Category', 'Family', 'Type')
        for ($i = 0; $i -lt 4; $i++) {
            $column = New-Object Windows.Controls.DataGridTextColumn
            $column.Header = $labels[$i]
            $column.Binding = New-Object Windows.Data.Binding("C$i")
            $column.Width = if ($i -eq 0) { 100 } else { 170 }
            $column.ElementStyle = $window.FindResource('CellText')
            $grid.Columns.Add($column)
        }
        $column = New-Object Windows.Controls.DataGridTemplateColumn
        $column.Header = 'Comments'
        $column.Width = 320
        $column.CellTemplate = [Windows.Markup.XamlReader]::Parse($cell)
        $grid.Columns.Add($column)
        $table = New-Object Data.DataTable
        [void]$table.Columns.Add('Ticked', [bool])
        [void]$table.Columns.Add('CanTick', [bool])
        foreach ($name in @('C0','C1','C2','C3','C4','S4','R4')) { [void]$table.Columns.Add($name, [string]) }
        $table.BeginLoadData()
        for ($i = 0; $i -lt 20000; $i++) {
            $row = $table.NewRow()
            $row.Ticked = $i -lt 3
            $row.CanTick = $true
            $row.C0 = [string](491913 + $i)
            $row.C1 = 'Doors'
            $row.C2 = 'OA_Door_Single'
            $row.C3 = 'D' + ($i + 1)
            $row.C4 = if ($i % 3 -eq 0) { [string][char]0x2014 } elseif ($i % 3 -eq 1) { 'Read-only value' } else { '001 | ' + [char]0x0628 + [char]0x0627 + [char]0x0628 }
            $row.S4 = if ($i % 3 -eq 0) { 'absent' } elseif ($i % 3 -eq 1) { 'readonly' } else { 'value' }
            $row.R4 = if ($i % 3 -eq 0) { 'Not on this element' } elseif ($i % 3 -eq 1) { 'Read-only in Revit' } else { 'Editing arrives in the next update' }
            $table.Rows.Add($row)
        }
        $table.EndLoadData()
        $grid.ItemsSource = $table.DefaultView
        $window.FindName('UI_empty').Visibility = 'Collapsed'
        $window.FindName('UI_status').Text = 'OFFLINE SAMPLE: 20,000 rows | 3 ticked | absent, read-only and text cells'
        $window.FindName('UI_project').Text = 'Offline sample | Data Link P1a'
        foreach ($label in @('Doors (20,000)', 'Walls (1,056)')) {
            $item = New-Object Windows.Controls.TreeViewItem
            $box = New-Object Windows.Controls.CheckBox
            $box.Content = $label
            $box.IsChecked = $label.StartsWith('Doors')
            $item.Header = $box
            [void]$window.FindName('UI_categories_tree').Items.Add($item)
        }
        $window.Show()
        $window.UpdateLayout()
        $realized = 0
        for ($i = 0; $i -lt 20000; $i++) { if ($null -ne $grid.ItemContainerGenerator.ContainerFromIndex($i)) { $realized++ } }
        if ($realized -gt 200 -or $realized -eq 0) { throw "Row virtualization failed: $realized containers" }
        Save-Preview $window "DataLinkUI-populated-$theme.png"
        $grid.ScrollIntoView($grid.Items[19999])
        $window.UpdateLayout()
        if ($null -eq $grid.ItemContainerGenerator.ContainerFromIndex(19999)) { throw 'Last row did not realize after scrolling' }
        $table.Rows[19999].Ticked = $true
        $window.UpdateLayout()
        if (-not $grid.Items[19999]['Ticked']) { throw 'Checkbox data binding lost state' }
        Write-Output "PASS Data Link $theme : 20,000 rows, $realized realized, last row reached"
    } finally { $window.Close() }
    $picker = Load-Window 'ColumnsUI.xaml' $theme
    try {
        $table = New-Object Data.DataTable
        foreach ($name in @('Name','OwnerScope')) { [void]$table.Columns.Add($name, [string]) }
        [void]$table.Columns.Add('IsSelected', [bool])
        [void]$table.Rows.Add('Mark', 'Instance', $true)
        [void]$table.Rows.Add('Width', 'Type', $true)
        [void]$table.Rows.Add('Fire Rating', 'Type', $true)
        [void]$table.Rows.Add('001 | ' + [char]0x0628 + [char]0x0627 + [char]0x0628, 'Instance', $false)
        $picker.FindName('UI_parameters_list').ItemsSource = $table.DefaultView
        $picker.FindName('UI_checked_count').Text = '3 checked'
        $picker.Show()
        $picker.UpdateLayout()
        Save-Preview $picker "ColumnsUI-populated-$theme.png"
    } finally { $picker.Close() }
}
Write-Output 'PASS test_data_link_wpf.ps1: production templates, binding and 20k virtualization in both themes'
