<# Real WPF layout/hit tests, without Revit or synthetic mouse clicks. #>
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml
$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension/lib'
$bundle = Join-Path $repo 'Bainona-EG.extension/Bainona.tab/Sheets.panel/Sheet Studio.pushbutton'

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
    foreach ($file in @('ColumnsUI.xaml', 'ModifyNamesUI.xaml', 'DeleteSheetsUI.xaml', 'DuplicateUI.xaml', 'DiscardEditsUI.xaml', 'SheetStudioUI.xaml')) {
        $text = [IO.File]::ReadAllText((Join-Path $bundle $file))
        $text = [regex]::Replace($text, '\s+[A-Za-z]+="UIe_[^"]*"', '')
        $win = [Windows.Markup.XamlReader]::Parse($text)
        try {
            $win.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'OAStyles.xaml')))
            if ($theme -eq 'dark') { $win.Resources.MergedDictionaries.Add((Dictionary (Join-Path $lib 'themes/OAColors.Dark.xaml'))) }
            $win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
            $win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')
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
            $win.Show(); Pump
            if ($file -eq 'SheetStudioUI.xaml') {
                $expander = $win.FindName('UI_result_expander')
                Assert ($expander.ActualHeight -ge 25) "Details header is not visible ($theme): height=$($expander.ActualHeight), visible=$($expander.IsVisible)"
                $expander.IsExpanded = $true
                Pump
                Assert ($win.FindName('UI_result_details').IsVisible) "Details content is hidden ($theme)"
                $checks += 2
            } else {
                # Hit-test centres, including after changing size/focus. These
                # are layout tests; native button press/release remains live QA.
                foreach ($small in @($false, $true)) {
                    if ($small) { $win.Height = $win.MinHeight; $win.Width = $win.MinWidth; Pump }
                    $buttons = @(Descendants $win | Where-Object { $_ -is [Windows.Controls.Button] -and $_.IsVisible })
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
        } finally { $win.Close() }
    }
}
Write-Output "PASS Sheet Studio WPF: $checks button hit/layout and Details checks, both themes"
