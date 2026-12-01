<# Offline Room Views WPF layout smoke test; never loads Revit. #>
param([string]$PreviewDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml, System.Data
$repo = Split-Path -Parent $PSScriptRoot
$tool = Join-Path $repo 'Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/Room Views.pushbutton'
$lib = Join-Path $repo 'Bainona-EG.extension/lib'
function Pump {
    $frame = New-Object Windows.Threading.DispatcherFrame
    [void][Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
        [Windows.Threading.DispatcherPriority]::ApplicationIdle, [Action] { $frame.Continue = $false })
    [Windows.Threading.Dispatcher]::PushFrame($frame)
}
function Dictionary([string]$path) {
    $dict = New-Object Windows.ResourceDictionary
    [Windows.ResourceDictionary].GetProperty('Source').SetValue($dict, [Uri]$path, $null)
    return ,$dict
}
foreach ($theme in @('light','dark')) {
    $text = [IO.File]::ReadAllText((Join-Path $tool 'RoomViewsUI.xaml'))
    $text = [regex]::Replace($text, '\s+\w+="UIe_[^"]*"', '')
    $window = [Windows.Markup.XamlReader]::Parse($text)
    try {
        $window.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'OAStyles.xaml')))
        if ($theme -eq 'dark') { $window.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'themes/OAColors.Dark.xaml'))) }
        $window.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
        $window.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')
        $logo = New-Object Windows.Media.Imaging.BitmapImage
        $logo.BeginInit()
        $logo.UriSource = [Uri](Join-Path $lib $(if ($theme -eq 'dark') { 'assets/logo-white.png' } else { 'assets/logo-blue.png' }))
        $logo.EndInit()
        $window.FindName('UI_brand_logo').Source = $logo
        foreach ($kind in @('callout','elevation','section')) {
            foreach ($field in @('type','template','scale')) {
                $combo = $window.FindName("UI_${kind}_${field}")
                if ($field -eq 'scale') { [void]$combo.Items.Add('50') }
                else { $combo.DisplayMemberPath = ''; [void]$combo.Items.Add($(if ($field -eq 'type') { "Room $kind" } else { '<None>' })) }
                $combo.SelectedIndex = 0
            }
        }
        foreach ($name in @('crop','detail','align','labels')) { $window.FindName("UI_$name").SelectedIndex = 0 }
        [void]$window.FindName('UI_level').Items.Add('All levels'); $window.FindName('UI_level').SelectedIndex = 0
        $window.FindName('UI_phase').DisplayMemberPath = ''
        [void]$window.FindName('UI_phase').Items.Add('New Construction'); $window.FindName('UI_phase').SelectedIndex = 0
        $table = New-Object Data.DataTable
        foreach ($name in @('Number','Name','Level','Area','Placement','Tooltip')) { [void]$table.Columns.Add($name, [string]) }
        foreach ($name in @('CanSelect','IsSelected')) { [void]$table.Columns.Add($name, [bool]) }
        [void]$table.Rows.Add('001','Meeting Room','Level 01','24.50','Placed','',$true,$true)
        [void]$table.Rows.Add('002','Office','Level 01','18.00','Placed','',$true,$true)
        [void]$table.Rows.Add('003','Unplaced room','<Unplaced>','0.00','Unplaced','Room is not placed',$false,$false)
        $window.FindName('UI_rooms').ItemsSource = $table.DefaultView
        $planTable = New-Object Data.DataTable
        [void]$planTable.Columns.Add('label', [string])
        [void]$planTable.Rows.Add('Level 01 - General Arrangement')
        $hostTable = New-Object Data.DataTable
        [void]$hostTable.Columns.Add('label', [string])
        [void]$hostTable.Columns.Add('options', [object])
        [void]$hostTable.Columns.Add('selected', [object])
        $hostRow = $hostTable.NewRow()
        $hostRow['label'] = 'Level 01'
        $hostRow['options'] = $planTable.DefaultView
        $hostRow['selected'] = $planTable.DefaultView[0]
        [void]$hostTable.Rows.Add($hostRow)
        $window.FindName('UI_hosts').ItemsSource = $hostTable.DefaultView
        $window.FindName('UI_summary').Text = 'OFFLINE SAMPLE / Will create 14 views for 2 rooms'
        $window.FindName('UI_validation').Text = 'Layout sample only; no Revit model loaded.'
        $window.FindName('UI_preview').Text = "Callout: 001 - Meeting Room - Plan / 002 - Office - Plan`nElevation: 001 - Meeting Room - N / 001 - Meeting Room - E`nSection: 001 - Meeting Room - Section Long"
        $window.FindName('UI_create').IsEnabled = $true
        $window.FindName('UI_section_enabled').IsChecked = $true
        $window.WindowStartupLocation = 'Manual'
        $window.Left = -30000; $window.Top = -30000
        $window.ShowInTaskbar = $false; $window.ShowActivated = $false
        $window.Show(); Pump
        $grid = $window.FindName('UI_rooms')
        $row = $grid.ItemContainerGenerator.ContainerFromIndex(2)
        if ($null -eq $row -or $row.Opacity -ge 1 -or $row.ToolTip -ne 'Room is not placed') { throw 'Unplaced row appearance/tooltip did not bind.' }
        foreach ($width in @(1240,1080)) {
            $window.Width = $width
            foreach ($kind in @('callout','elevation','section')) {
                foreach ($other in @('callout','elevation','section')) { $window.FindName("UI_${other}_expander").IsExpanded = $other -eq $kind }
                $window.UpdateLayout(); Pump
                $control = $window.FindName("UI_${kind}_type")
                if ($control.ActualWidth -lt 250) { throw "$kind configuration too narrow at $width" }
                if ($window.FindName('UI_create').ActualHeight -lt 30) { throw 'Create button clipped' }
                if ($PreviewDir -and $width -eq 1240) {
                    [void][IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($PreviewDir))
                    $visual = $window.Content
                    $bitmap = New-Object Windows.Media.Imaging.RenderTargetBitmap([int]$visual.ActualWidth, [int]$visual.ActualHeight, 96,96,[Windows.Media.PixelFormats]::Pbgra32)
                    $drawing = New-Object Windows.Media.DrawingVisual
                    $context = $drawing.RenderOpen()
                    $rect = New-Object Windows.Rect(0,0,$visual.ActualWidth,$visual.ActualHeight)
                    $context.DrawRectangle($window.Background, $null, $rect)
                    $context.DrawRectangle((New-Object Windows.Media.VisualBrush($visual)), $null, $rect)
                    $context.Close()
                    $bitmap.Render($drawing)
                    $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
                    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
                    $stream = [IO.File]::Create((Join-Path ([IO.Path]::GetFullPath($PreviewDir)) "RoomViewsUI-$kind-$theme.png"))
                    try { $encoder.Save($stream) } finally { $stream.Dispose() }
                }
            }
        }
        Write-Output "PASS Room Views $theme : all expanders, disabled room bindings, normal + minimum width"
    } finally { $window.Close() }
}
Write-Output 'PASS test_room_views_wpf.ps1: offline layout in both themes'
