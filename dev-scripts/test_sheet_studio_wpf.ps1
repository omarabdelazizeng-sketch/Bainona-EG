<# Real WPF layout/hit tests, without Revit or synthetic mouse clicks. #>
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml
$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension/lib'
$bundle = Join-Path $repo 'Bainona-EG.extension/Bainona.tab/Sheets.panel/col1.stack/Sheet Studio.pushbutton'

function Assert($condition, [string]$message) { if (-not $condition) { throw $message } }
function Dictionary([string]$path) {
    $d = New-Object Windows.ResourceDictionary
    [Windows.ResourceDictionary].GetProperty('Source').SetValue($d, [Uri]$path, $null)
    return ,$d
}
function Descendants($node) {
    for ($i = 0; $i -lt [Windows.Media.VisualTreeHelper]::GetChildrenCount($node); $i++) {
        $child = [Windows.Media.VisualTreeHelper]::GetChild($node, $i)
        $child
        Descendants $child
    }
}
function Pump {
    $frame = New-Object Windows.Threading.DispatcherFrame
    [void][Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
        [Windows.Threading.DispatcherPriority]::ApplicationIdle, [Action] { $frame.Continue = $false })
    [Windows.Threading.Dispatcher]::PushFrame($frame)
}
function Save-Png($visual, [string]$path) {
    $bmp = New-Object Windows.Media.Imaging.RenderTargetBitmap(
        [int][Math]::Ceiling($visual.ActualWidth), [int][Math]::Ceiling($visual.ActualHeight),
        96, 96, [Windows.Media.PixelFormats]::Pbgra32)
    $bmp.Render($visual)
    $enc = New-Object Windows.Media.Imaging.PngBitmapEncoder
    $enc.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bmp))
    $stream = [IO.File]::Create($path)
    try { $enc.Save($stream) } finally { $stream.Dispose() }
}
if ($OutDir) { [void][IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($OutDir)) }
$checks = 0
foreach ($theme in @('light', 'dark')) {
    foreach ($file in @('ColumnsUI.xaml', 'ModifyNamesUI.xaml', 'DeleteSheetsUI.xaml', 'DuplicateUI.xaml', 'DiscardEditsUI.xaml', 'ImportSummaryUI.xaml', 'SheetStudioUI.xaml', 'ExportProgressUI.xaml', 'FolderTreeUI.xaml', 'ExportProfileUI.xaml', 'NewSheetsUI.xaml', 'ConvertPlaceholdersUI.xaml', 'NewRevisionUI.xaml', 'RemoveCloudsUI.xaml', 'SaveSetUI.xaml', 'PickSetUI.xaml')) {
        $text = [IO.File]::ReadAllText((Join-Path $bundle $file))
        $text = [regex]::Replace($text, '\s+[A-Za-z]+="UIe_[^"]*"', '')
        $win = [Windows.Markup.XamlReader]::Parse($text)
        try {
            $win.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'OAStyles.xaml')))
            if ($theme -eq 'dark') { $win.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'themes/OAColors.Dark.xaml'))) }
            $win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
            $win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')
            $logo = $win.FindName('UI_brand_logo')
            if ($logo) {
                $logoName = if ($theme -eq 'dark') { 'logo-white.png' } else { 'logo-blue.png' }
                $bitmap = New-Object Windows.Media.Imaging.BitmapImage
                $bitmap.BeginInit()
                $bitmap.UriSource = [Uri](Join-Path $lib "assets/$logoName")
                $bitmap.CacheOption = [Windows.Media.Imaging.BitmapCacheOption]::OnLoad
                $bitmap.EndInit()
                $logo.Source = $bitmap
            }
            $win.WindowStartupLocation = 'Manual'
            $win.Left = -30000; $win.Top = -30000
            $win.ShowInTaskbar = $false; $win.ShowActivated = $false
            $preview = $win.FindName('UI_preview')
            if ($preview) {
                $table = New-Object Data.DataTable
                foreach ($p in @('Old', 'New', 'Error', 'Sheet', 'Contents')) { [void]$table.Columns.Add($p, [string]) }
                for ($i = 1; $i -le 12; $i++) {
                    $r = $table.NewRow()
                    $r.Old = "A-$i"; $r.New = "B-$i"; $r.Error = ''
                    $r.Sheet = "A-$i - Floor plan"; $r.Contents = "Will become unplaced: View: Floor plan $i"
                    [void]$table.Rows.Add($r)
                }
                $preview.ItemsSource = $table.DefaultView
            }
            $scope = $win.FindName('UI_scope')
            if ($scope) { $scope.Text = 'Review the selected sheets before continuing.' }
            if ($file -eq 'DeleteSheetsUI.xaml') {
                Assert (-not $win.FindName('UI_delete_views').IsChecked) 'View deletion must default OFF'
                $win.FindName('UI_delete_views_label').Text = 'Also delete the 12 views that will be left unplaced and are not placed on any other sheet'
                $win.FindName('UI_view_list').Text = (1..12 | ForEach-Object { "View: Floor plan $_" }) -join "`n"
            }
            if ($file -eq 'SheetStudioUI.xaml') {
                $win.FindName('UI_result_strip').Visibility = 'Visible'
                $win.FindName('UI_result_summary').Text = '1 sheet deleted - 1 view kept'
                $win.FindName('UI_result_details').Text = 'A view is still placed on another sheet.'
            }
            if ($file -eq 'FolderTreeUI.xaml') {
                $win.FindName('UI_root_label').Text = 'Issue root: D:\Issues\2026-11-16 Tender'
                $rootNode = New-Object Windows.Controls.TreeViewItem
                $rootText = New-Object Windows.Controls.TextBlock
                $rootText.Text = 'D:\Issues\2026-11-16 Tender'; $rootNode.Header = $rootText
                $rootNode.IsExpanded = $true
                foreach ($path in @('01 CAD', '02 PDF', '03 Reports', '{Sheet Group}')) {
                    $node = New-Object Windows.Controls.TreeViewItem
                    $label = New-Object Windows.Controls.TextBlock; $label.Text = $path
                    $node.Header = $label; $node.IsExpanded = $true
                    [void]$rootNode.Items.Add($node)
                    if ($path -eq '01 CAD') {
                        $plans = New-Object Windows.Controls.TreeViewItem
                        $label = New-Object Windows.Controls.TextBlock; $label.Text = 'Plans'
                        $plans.Header = $label; $plans.IsSelected = $true
                        [void]$node.Items.Add($plans)
                    }
                }
                [void]$win.FindName('UI_folder_tree').Items.Add($rootNode)
                foreach ($fmt in @('DWG', 'PDF')) {
                    $panel = New-Object Windows.Controls.DockPanel; $panel.Margin = '0,0,0,5'
                    $label = New-Object Windows.Controls.TextBlock; $label.Text = "$fmt ->"; $label.Width = 56
                    [Windows.Controls.DockPanel]::SetDock($label, 'Left'); [void]$panel.Children.Add($label)
                    $combo = New-Object Windows.Controls.ComboBox; $combo.Height = 28
                    foreach ($folder in @('(Issue root)', '01 CAD', '01 CAD/Plans', '02 PDF', '03 Reports', '{Sheet Group}')) { [void]$combo.Items.Add($folder) }
                    $combo.SelectedIndex = if ($fmt -eq 'PDF') { 3 } else { 1 }
                    [void]$panel.Children.Add($combo); [void]$win.FindName('UI_format_defaults').Children.Add($panel)
                }
                $emptyRule = $win.FindName('UI_empty_rule')
                foreach ($rule in @('Omit empty segment', 'Use fallback', 'Report an error')) { [void]$emptyRule.Items.Add($rule) }
                $emptyRule.SelectedIndex = 0
                $win.FindName('UI_empty_fallback').Text = 'Unassigned'
                $win.FindName('UI_empty_fallback').IsEnabled = $false
                $table = New-Object Data.DataTable
                foreach ($p in @('Key', 'Number', 'Name', 'Format', 'FileName', 'Folder', 'Rule')) { [void]$table.Columns.Add($p, [string]) }
                [void]$table.Columns.Add('IsSelected', [bool])
                for ($i = 1; $i -le 8; $i++) {
                    $r = $table.NewRow(); $r.Key = "uid-$i|dwg"; $r.Number = "A-10$i"
                    $r.Name = if ($i -eq 1) { [regex]::Unescape('\u0645\u062e\u0637\u0637 \u0627\u0644\u062f\u0648\u0631') } else { "Level 0$i - Floor Plan" }
                    $r.Format = 'DWG'; $r.FileName = "A-10$i - $($r.Name).dwg"; $r.Folder = '01 CAD/Plans'
                    $r.Rule = if ($i -lt 3) { 'Override' } else { 'Format default' }; $r.IsSelected = $i -lt 3
                    [void]$table.Rows.Add($r)
                }
                $win.FindName('UI_folder_files_grid').ItemsSource = $table.DefaultView
                $win.FindName('UI_folder_scope').Text = '8 files assigned to 01 CAD/Plans'
            }
            if ($file -eq 'ExportProfileUI.xaml') {
                $win.FindName('UI_name').Text = 'Tender_BIM_A'
                $win.FindName('UI_title').Text = 'Save export profile as'
            }
            if ($file -eq 'NewSheetsUI.xaml') {
                $win.FindName('UI_btn_create_sheets').IsEnabled = $true
                $win.FindName('UI_btn_create_sheets').Content = 'Create 4 Sheets'
                $table = New-Object Data.DataTable
                foreach ($p in @('Number', 'Name', 'TitleBlock', 'Views', 'Problems', 'Tooltip')) { [void]$table.Columns.Add($p, [string]) }
                [void]$table.Columns.Add('HasProblems', [bool])
                for ($i = 1; $i -le 4; $i++) {
                    $r = $table.NewRow()
                    $r.Number = "A-10$i"; $r.Name = "Floor Plan $i"; $r.TitleBlock = "Office_A1"; $r.Views = "Level $i"
                    $r.Problems = ""; $r.Tooltip = ""; $r.HasProblems = $false
                    [void]$table.Rows.Add($r)
                }
                $win.FindName('UI_pending_grid').ItemsSource = $table.DefaultView
            }
            if ($file -eq 'ConvertPlaceholdersUI.xaml') {
                $win.FindName('UI_btn_convert').IsEnabled = $true
            }
            if ($file -eq 'SaveSetUI.xaml') {
                $win.FindName('UI_set_name').Text = 'Package A'
                $win.FindName('UI_btn_save').IsEnabled = $true
            }
            if ($file -eq 'PickSetUI.xaml') {
                $win.FindName('UI_btn_action').IsEnabled = $true
            }
            $win.Show(); Pump
            if ($file -eq 'SheetStudioUI.xaml') {
                $expander = $win.FindName('UI_result_expander')
                Assert ($expander.ActualHeight -ge 25) "Details header is not visible ($theme): height=$($expander.ActualHeight), visible=$($expander.IsVisible)"
                $expander.IsExpanded = $true
                Pump
                Assert ($win.FindName('UI_result_details').IsVisible) "Details content is hidden ($theme)"
                $checks += 2
                $expander.IsExpanded = $false
                $win.FindName('UI_result_strip').Visibility = 'Collapsed'
                $win.FindName('UI_tabs').SelectedIndex = 3
                $win.FindName('UI_export_pending').Visibility = 'Visible'
                # Python toggles these in _update_status; this is a XAML-only
                # harness with event handlers removed.
                $win.FindName('UI_export_button').Visibility = 'Visible'
                $win.FindName('UI_export_footer').Visibility = 'Visible'
                $win.FindName('UI_status').Visibility = 'Collapsed'
                # This fixture exercises real template bindings, including the
                # format chip, filename editor and red problem row. It is never
                # included in the production window or its source snapshot.
                $arabic = [regex]::Unescape('\u0645\u062e\u0637\u0637 \u0627\u0644\u062f\u0648\u0631 \u0627\u0644\u0623\u0631\u0636\u064a')
                $exportTable = New-Object Data.DataTable
                foreach ($p in @('Key', 'Number', 'Name', 'Format', 'FileName', 'Folder', 'Paper', 'Orientation', 'Status', 'Problem', 'Companions')) {
                    [void]$exportTable.Columns.Add($p, [string])
                }
                foreach ($p in @('IsSelected', 'HasProblem')) { [void]$exportTable.Columns.Add($p, [bool]) }
                for ($i = 0; $i -lt 8; $i++) {
                    $row = $exportTable.NewRow()
                    $sheet = [int][Math]::Floor($i / 2) + 101
                    $fmt = if ($i % 2) { 'DWG' } else { 'PDF' }
                    $title = if ($sheet -eq 101) { $arabic } elseif ($sheet -eq 102) { 'Level 01 - Floor Plan' } else { 'Building Elevations' }
                    $row.Key = "fixture-$i"; $row.Number = "A-$sheet"; $row.Name = $title
                    $row.Format = $fmt; $row.FileName = "A-$sheet - $title.$($fmt.ToLower())"
                    $row.Folder = if ($fmt -eq 'PDF') { '02 PDF' } else { '01 CAD' }
                    $row.Paper = 'A1'; $row.Orientation = 'Landscape'; $row.Status = 'Ready'
                    $row.IsSelected = $true; $row.HasProblem = $false; $row.Problem = ''; $row.Companions = ''
                    if ($i -eq 1) { $row.Status = 'Exported'; $row.Companions = '+2 xrefs, +5 files' }
                    if ($i -eq 4 -or $i -eq 6) {
                        $row.FileName = 'Building Elevations.pdf'; $row.Status = 'Duplicate name'; $row.HasProblem = $true
                        $row.Problem = 'Two output files share the destination 02 PDF/Building Elevations.pdf. Rename one file before exporting.'
                    }
                    [void]$exportTable.Rows.Add($row)
                }
                $exportGrid = $win.FindName('UI_export_grid')
                $exportGrid.ItemsSource = $exportTable.DefaultView
                $win.FindName('UI_export_empty').Visibility = 'Collapsed'
                $win.FindName('UI_export_scope').Text = '8 files from 4 ticked sheets'
                $win.FindName('UI_export_footer').Text = '8 files ready to export - 2 name clashes - Resolve duplicate names before exporting'
                $win.FindName('UI_export_button_label').Text = 'Export 8 files'
                $win.FindName('UI_export_pending_text').Text = '3 sheet edits are not applied yet'
                $win.FindName('UI_export_filter_count').Text = '4 of 46 sheets'
                $win.FindName('UI_source_sheets_label').Text = 'Sheets (46)'
                $win.FindName('UI_source_views_label').Text = 'Views (112)'
                $win.FindName('UI_name_preview').Text = "A-101 - $arabic.pdf"
                $win.FindName('UI_output_folder').Text = 'D:\Issues\{yyyy}-{MM}-{dd} Tender'
                foreach ($entry in @(
                    @('UI_pdf_group', 'Current Revision'), @('UI_pdf_colour', 'Color'),
                    @('UI_pdf_processing', 'Vector'),
                    @('UI_pdf_quality', 'High (300 DPI)'), @('UI_dwg_setup', '<Revit default>'),
                    @('UI_name_separator', ' - '), @('UI_existing_policy', 'Overwrite'),
                    @('UI_export_profile', 'Office default'), @('UI_export_group_by', 'Discipline'))) {
                    $combo = $win.FindName($entry[0]); [void]$combo.Items.Add($entry[1]); $combo.SelectedIndex = 0
                }
                $win.FindName('UI_format_pdf').IsChecked = $true
                $win.FindName('UI_format_dwg').IsChecked = $true
                $win.FindName('UI_profile_delete').IsEnabled = $false
                foreach ($entry in @(@('UI_export_filter_sets', 'Tender Package A'), @('UI_export_filter_group', 'Architecture'),
                                     @('UI_export_filter_revision', 'C02'), @('UI_export_filter_title_block', 'Office_A1'))) {
                    $box = New-Object Windows.Controls.CheckBox; $label = New-Object Windows.Controls.TextBlock
                    $label.Text = $entry[1]; $box.Content = $label; $box.IsChecked = $true; $box.Margin = '0,0,0,8'
                    [void]$win.FindName($entry[0]).Children.Add($box)
                }
                Pump
                foreach ($width in @(1250, 1500)) {
                    $win.Width = $width
                    $win.Height = $win.MinHeight
                    Pump
                    foreach ($name in @('UI_export_grid', 'UI_export_button', 'UI_export_settings_scroll', 'UI_export_pending')) {
                        $control = $win.FindName($name)
                        Assert ($null -ne $control) "Missing Export control $name"
                        Assert ($control.IsVisible -and $control.ActualHeight -gt 0 -and $control.ActualWidth -gt 0) "Export control hidden or collapsed: $name ($theme, width=$width)"
                        $checks++
                    }
                    $button = $win.FindName('UI_export_button')
                    $point = $button.TranslatePoint((New-Object Windows.Point(($button.ActualWidth/2), ($button.ActualHeight/2))), $win)
                    $hit = $win.InputHitTest($point)
                    while ($hit -and $hit -isnot [Windows.Controls.Button]) { $hit = [Windows.Media.VisualTreeHelper]::GetParent($hit) }
                    Assert ([Object]::ReferenceEquals($hit, $button)) "Export button centre misses ($theme, width=$width)"
                    Assert ($point.Y -lt $win.ActualHeight) "Export button outside window ($theme, width=$width)"
                    $checks += 2
                    if ($OutDir) { Save-Png $win.Content (Join-Path $OutDir ("SheetStudio-Export-$width-$theme.png")) }
                }
                # Exercise the actual DataGridTemplateColumn edit template.
                $filenameColumn = @($exportGrid.Columns | Where-Object { $_.Header -eq 'File Name' })[0]
                $firstRow = $exportGrid.Items[0]
                $exportGrid.CurrentCell = New-Object Windows.Controls.DataGridCellInfo($firstRow, $filenameColumn)
                $exportGrid.ScrollIntoView($firstRow, $filenameColumn); Pump
                Assert ($exportGrid.BeginEdit()) "Filename template did not enter edit mode ($theme)"
                Pump
                $editors = @(Descendants $exportGrid | Where-Object { $_ -is [Windows.Controls.TextBox] -and $_.IsVisible })
                Assert ($editors.Count -gt 0 -and $editors[0].Text -eq $firstRow.FileName) "Filename editor binding failed ($theme)"
                [void]$exportGrid.CancelEdit(); Pump
                $chipTexts = @(Descendants $exportGrid | Where-Object { $_ -is [Windows.Controls.TextBlock] -and $_.Text -in @('PDF', 'DWG') })
                Assert ($chipTexts.Count -ge 2) "Format chip template did not render ($theme)"
                $checks += 3
                $statusColumn = @($exportGrid.Columns | Where-Object { $_.Header -eq 'Status' })[0]
                $exportGrid.ScrollIntoView($firstRow, $statusColumn); Pump
                $statusTexts = @(Descendants $exportGrid | Where-Object { $_ -is [Windows.Controls.TextBlock] -and $_.Text -eq 'Ready' -and $_.IsVisible })
                Assert ($statusTexts.Count -gt 0) "Ready status did not render ($theme)"
                $statusText = $statusTexts[0]
                $cell = [Windows.Media.VisualTreeHelper]::GetParent($statusText)
                while ($cell -and $cell -isnot [Windows.Controls.DataGridCell]) { $cell = [Windows.Media.VisualTreeHelper]::GetParent($cell) }
                $centre = $statusText.TranslatePoint((New-Object Windows.Point(0, ($statusText.ActualHeight / 2))), $cell)
                Assert ([Math]::Abs($centre.Y - $cell.ActualHeight / 2) -lt 3) "Status label is not vertically centred ($theme)"
                $orientationTexts = @(Descendants $exportGrid | Where-Object { $_ -is [Windows.Controls.TextBlock] -and $_.Text -eq 'Landscape' -and $_.IsVisible })
                Assert ($orientationTexts.Count -gt 0 -and $orientationTexts[0].ActualWidth -ge 65) "Landscape orientation is clipped ($theme)"
                $checks += 3
                # T5: each format's settings card is visible only while its format is ticked.
                $formatKeys = @('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')
                function Assert-Cards([string[]]$visible, [string]$when) {
                    foreach ($key in $formatKeys) {
                        $card = $win.FindName("UI_options_$key")
                        Assert ($null -ne $card) "Missing settings card UI_options_$key ($theme)"
                        $want = if ($visible -contains $key) { 'Visible' } else { 'Collapsed' }
                        Assert ("$($card.Visibility)" -eq $want) "UI_options_$key should be $want $when ($theme), is $($card.Visibility)"
                    }
                }
                function Assert-Hint([string]$want, [string]$when) {
                    $hint = $win.FindName('UI_options_hint')
                    Assert ($null -ne $hint) "Missing UI_options_hint ($theme)"
                    Assert ("$($hint.Visibility)" -eq $want) "UI_options_hint should be $want $when ($theme), is $($hint.Visibility)"
                }
                Pump
                Assert-Cards @('pdf', 'dwg') 'with only PDF + DWG ticked'
                Assert-Hint 'Collapsed' 'with PDF + DWG ticked'
                $checks += 10
                foreach ($key in @('dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')) {
                    $win.FindName("UI_format_$key").IsChecked = $true; Pump
                    Assert-Cards (@('pdf', 'dwg', $key)) "after ticking $key"
                    $win.FindName("UI_format_$key").IsChecked = $false; Pump
                    Assert-Cards @('pdf', 'dwg') "after unticking $key"
                    $checks += 2
                }
                # A value set in a hidden card survives hide / show.
                $dgnTick = $win.FindName('UI_format_dgn'); $dgnXrefs = $win.FindName('UI_dgn_xrefs')
                $dgnTick.IsChecked = $true; Pump
                $dgnXrefs.IsChecked = $false
                $dgnTick.IsChecked = $false; Pump
                Assert ($dgnXrefs.IsChecked -eq $false) "Hidden DGN value was reset ($theme)"
                $dgnTick.IsChecked = $true; Pump
                Assert ($dgnXrefs.IsChecked -eq $false) "DGN value changed after hide/show ($theme)"
                $dgnTick.IsChecked = $false; $dgnXrefs.IsChecked = $true; Pump
                $checks += 2
                # No format ticked: all cards hidden and the hint appears.
                $win.FindName('UI_format_pdf').IsChecked = $false
                $win.FindName('UI_format_dwg').IsChecked = $false; Pump
                Assert-Cards @() 'with no format ticked'
                Assert-Hint 'Visible' 'with no format ticked'
                $win.FindName('UI_format_pdf').IsChecked = $true; Pump
                Assert-Hint 'Collapsed' 'after re-ticking PDF'
                Assert-Cards @('pdf') 'after re-ticking PDF'
                # Restore PDF + DWG so later checks are unaffected.
                $win.FindName('UI_format_dwg').IsChecked = $true; Pump
                Assert-Cards @('pdf', 'dwg') 'after restoring PDF + DWG'
                $checks += 6
                if ($OutDir) {
                    $settingsScroll = $win.FindName('UI_export_settings_scroll')
                    $settingsScroll.ScrollToTop(); $exportGrid.ScrollIntoView($firstRow, $exportGrid.Columns[0]); Pump
                    $win.FindName('UI_export_button').IsEnabled = $false
                    Save-Png $win.Content (Join-Path $OutDir ("Export-tab-$theme.png"))
                    $settingsScroll.ScrollToBottom(); Pump
                    Save-Png $win.Content (Join-Path $OutDir ("Export-settings-$theme.png"))
                    $exportGrid.ScrollIntoView($firstRow, $exportGrid.Columns[$exportGrid.Columns.Count - 1]); Pump
                    Save-Png $win.Content (Join-Path $OutDir ("Export-status-$theme.png"))
                    $exportGrid.ScrollIntoView($firstRow, $exportGrid.Columns[0]); Pump
                    $settingsScroll.ScrollToTop(); Pump
                    $win.FindName('UI_export_button').IsEnabled = $true
                    # Detached Views fixture; Python filter/selection behavior is
                    # tested separately, these renders check the actual XAML.
                    $win.FindName('UI_source_views').IsChecked = $true
                    $win.FindName('UI_export_sheet_filters').Visibility = 'Collapsed'
                    $win.FindName('UI_export_view_placement').Visibility = 'Visible'
                    $win.FindName('UI_export_filter_count').Text = '112 of 112 views'
                    $win.FindName('UI_export_search_hint').Text = 'Search view name or type'
                    $win.FindName('UI_export_group_by').Items.Clear()
                    [void]$win.FindName('UI_export_group_by').Items.Add('View Type')
                    $win.FindName('UI_export_group_by').SelectedIndex = 0
                    foreach ($panel in @('UI_export_filter_sets', 'UI_export_filter_group', 'UI_export_filter_placement')) { $win.FindName($panel).Children.Clear() }
                    foreach ($entry in @(@('UI_export_filter_sets', 'Tender Views'), @('UI_export_filter_group', 'FloorPlan'), @('UI_export_filter_group', 'CeilingPlan'), @('UI_export_filter_placement', 'Placed on a sheet'), @('UI_export_filter_placement', 'Not placed'))) {
                        $box = New-Object Windows.Controls.CheckBox; $label = New-Object Windows.Controls.TextBlock
                        $label.Text = $entry[1]; $box.Content = $label; $box.Margin = '0,0,0,8'
                        [void]$win.FindName($entry[0]).Children.Add($box)
                    }
                    $exportTable.Rows.Clear()
                    foreach ($viewType in @('FloorPlan', 'CeilingPlan')) {
                        $r = $exportTable.NewRow(); $r.Key = $viewType; $r.Number = ''; $r.Name = '00 - Zero Level'
                        $r.Format = 'PDF'; $r.FileName = "$viewType - 00 - Zero Level.pdf"; $r.Folder = '02 PDF'
                        $r.Paper = 'Auto'; $r.Orientation = 'Auto'; $r.Status = 'Ready'; $r.Problem = ''; $r.Companions = ''
                        $r.IsSelected = $false; $r.HasProblem = $false; [void]$exportTable.Rows.Add($r)
                    }
                    $win.FindName('UI_name_template').Text = '{View Type} - {View Name}'
                    $win.FindName('UI_name_preview').Text = 'FloorPlan - 00 - Zero Level.pdf'
                    $win.FindName('UI_export_scope').Text = 'Tick views to export'
                    $win.FindName('UI_export_footer').Text = '0 files ready to export - 0 name clashes'
                    $win.FindName('UI_export_button_label').Text = 'Export 0 files'
                    $win.FindName('UI_export_button').IsEnabled = $false
                    Pump
                    Save-Png $win.Content (Join-Path $OutDir ("Export-views-$theme.png"))
                }
            } else {
                # Hit-test centres, including after changing size/focus. These
                # are layout tests; native button press/release remains live QA.
                foreach ($small in @($false, $true)) {
                    if ($small) { $win.Height = $win.MinHeight; $win.Width = $win.MinWidth; Pump }
                    $buttons = @(Descendants $win | Where-Object { $_ -is [Windows.Controls.Button] -and $_.IsVisible })
                    if ($file -eq 'FolderTreeUI.xaml') {
                        foreach ($name in @('UI_folder_tree', 'UI_folder_files_grid', 'UI_format_defaults', 'UI_empty_rule')) {
                            $control = $win.FindName($name)
                            Assert ($control.IsVisible -and $control.ActualHeight -ge 28) "Folder control clipped: $name ($theme, min=$small)"
                            $checks++
                        }
                        foreach ($text in @(Descendants $win | Where-Object { $_ -is [Windows.Controls.TextBlock] -and $_.IsVisible -and $_.Text -in @('New Folder...', ('New Folder' + [char]0x2026), 'Put selected here', 'Save Tree', 'DEFAULT FOLDER BY FORMAT') })) {
                            Assert ($text.ActualWidth + 1 -ge $text.DesiredSize.Width) "Folder label clipped: $($text.Text) ($theme, min=$small)"
                            $checks++
                        }
                    }
                    foreach ($button in $buttons) {
                        [void]$button.Focus(); Pump
                        $point = $button.TranslatePoint((New-Object Windows.Point(($button.ActualWidth/2), ($button.ActualHeight/2))), $win)
                        $hit = $win.InputHitTest($point)
                        while ($hit -and $hit -isnot [Windows.Controls.Button]) { $hit = [Windows.Media.VisualTreeHelper]::GetParent($hit) }
                        Assert ([Object]::ReferenceEquals($hit, $button)) "Button centre misses in $file ($theme, min=$small)"
                        Assert ($point.Y -lt $win.ActualHeight) "Button outside client area in $file ($theme, min=$small)"
                        $checks++
                    }
                }
            }
            if ($OutDir) { Save-Png $win.Content (Join-Path $OutDir ($file.Replace('.xaml', '') + '-' + $theme + '.png')) }
            if ($file -eq 'ExportProfileUI.xaml') {
                Assert ($null -ne $win.Content.Background -and $win.Content.Background.Color.A -eq 255) "Profile dialog body must be opaque ($theme)"
                $checks++
                $win.FindName('UI_title').Text = 'Unsaved export profile'
                $win.FindName('UI_prompt').Text = 'Save changes to "Tender_BIM_A" before switching profiles?'
                $win.FindName('UI_name').Visibility = 'Collapsed'
                $win.FindName('UI_discard').Visibility = 'Visible'; Pump
                foreach ($name in @('UI_cancel', 'UI_discard', 'UI_ok')) {
                    $button = $win.FindName($name)
                    $point = $button.TranslatePoint((New-Object Windows.Point(($button.ActualWidth/2), ($button.ActualHeight/2))), $win)
                    $hit = $win.InputHitTest($point)
                    while ($hit -and $hit -isnot [Windows.Controls.Button]) { $hit = [Windows.Media.VisualTreeHelper]::GetParent($hit) }
                    Assert ([Object]::ReferenceEquals($hit, $button)) "Profile confirmation button misses ($theme): $name"
                    $checks++
                }
                if ($OutDir) { Save-Png $win.Content (Join-Path $OutDir ("ExportProfile-Unsaved-$theme.png")) }
            }
        } finally { $win.Close() }
    }
}
Write-Output "PASS Sheet Studio WPF: $checks button hit/layout, Export and Details checks, both themes"
