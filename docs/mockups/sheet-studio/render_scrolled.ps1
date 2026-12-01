param(
    [Parameter(Mandatory = $true)][string]$Xaml,
    [ValidateSet('light', 'dark')][string]$Theme = 'light',
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$SampleData,
    [int]$Tab = 3,
    [string]$ScrollControlName = 'UI_export_settings_scroll',
    [int]$Width = 1500,
    [int]$Height = 880
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml

$repo = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$lib = Join-Path $repo 'Bainona-EG.extension\lib'
$xamlPath = (Resolve-Path $Xaml).Path

# Load XAML, strip class and events
$text = [IO.File]::ReadAllText($xamlPath)
$text = [regex]::Replace($text, '\s+x:Class="[^"]*"', '')
$events = 'Click|Checked|Unchecked|Loaded|Closing|Closed|SelectionChanged|TextChanged|' +
          'MouseLeftButtonDown|MouseLeftButtonUp|MouseDoubleClick|PreviewMouseLeftButtonDown|' +
          'PreviewKeyDown|KeyDown|KeyUp|LostFocus|GotFocus|DropDownClosed|DropDownOpened|' +
          'CellEditEnding|BeginningEdit|CurrentCellChanged|Sorting|PreviewTextInput|' +
          'Drop|DragOver|DragEnter|DragLeave|PreviewMouseMove|MouseMove|SizeChanged|' +
          'ValueChanged|Expanded|Collapsed|ContextMenuOpening|Opened|PreviewMouseRightButtonDown|' +
          'MouseRightButtonUp|PreviewMouseWheel|ScrollChanged|AutoGeneratingColumn|LoadingRow|' +
          'SelectedCellsChanged|CellEditEnded|RowEditEnding|MouseEnter|MouseLeave|Unloaded|' +
          'PreviewMouseDown|MouseDown|MouseUp|DragStarted|DragCompleted|DragDelta|' +
          'IsVisibleChanged|SelectedItemChanged|PreviewDragOver|PreviewDrop|GiveFeedback'
$text = [regex]::Replace($text, "\s+($events)=""[^""]*""", '')

$win = [Windows.Markup.XamlReader]::Parse($text)

function New-SourcedDictionary([string]$path) {
    $d = New-Object Windows.ResourceDictionary
    $prop = [Windows.ResourceDictionary].GetProperty('Source')
    $prop.SetValue($d, (New-Object Uri($path, [UriKind]::Absolute)), $null)
    return , $d
}
$win.Resources.MergedDictionaries.Add((New-SourcedDictionary (Join-Path $lib 'OAStyles.xaml')))
if ($Theme -eq 'dark') {
    $win.Resources.MergedDictionaries.Add((New-SourcedDictionary (Join-Path $lib 'themes\OAColors.Dark.xaml')))
}
$win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
$win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')

$logo = $win.FindName('UI_brand_logo')
if ($logo) {
    $name = if ($Theme -eq 'dark') { 'logo-white.png' } else { 'logo-blue.png' }
    $bmp = New-Object Windows.Media.Imaging.BitmapImage
    $bmp.BeginInit()
    $bmp.UriSource = New-Object Uri((Join-Path $lib "assets\$name"), [UriKind]::Absolute)
    $bmp.CacheOption = [Windows.Media.Imaging.BitmapCacheOption]::OnLoad
    $bmp.EndInit()
    $logo.Source = $bmp
}

if ($SampleData) {
    $samples = [IO.File]::ReadAllText((Resolve-Path $SampleData).Path) | ConvertFrom-Json
    foreach ($entry in $samples.PSObject.Properties) {
        $control = $win.FindName($entry.Name)
        if ($control -isnot [Windows.Controls.ItemsControl]) { continue }
        $rows = @($entry.Value)
        $props = @($rows | ForEach-Object { $_.PSObject.Properties.Name } | Select-Object -Unique)
        $table = New-Object Data.DataTable
        foreach ($p in $props) {
            $values = @($rows | ForEach-Object { $_.$p } | Where-Object { $null -ne $_ })
            $type = if ($values.Count -gt 0 -and @($values | Where-Object { $_ -isnot [bool] }).Count -eq 0) {
                [bool]
            } else { [object] }
            [void]$table.Columns.Add($p, $type)
        }
        foreach ($item in $rows) {
            $row = $table.NewRow()
            foreach ($p in $props) {
                $value = $item.$p
                $row[$p] = if ($null -eq $value) { [DBNull]::Value } else { $value }
            }
            [void]$table.Rows.Add($row)
        }
        if ($null -eq $control.ItemsSource) { $control.Items.Clear() }
        $control.ItemsSource = $table.DefaultView
    }
}

function Get-Descendants($node) {
    $kids = @()
    if ($node -is [Windows.DependencyObject]) {
        foreach ($c in [Windows.LogicalTreeHelper]::GetChildren($node)) {
            if ($c -is [Windows.DependencyObject]) { $kids += $c; $kids += Get-Descendants $c }
        }
    }
    return $kids
}

foreach ($tabs in (Get-Descendants $win | Where-Object {
    $_ -is [Windows.Controls.TabControl] -and $_.Name -like 'UI_tabs*'
})) {
    $tabs.SelectedIndex = $Tab
}

$win.WindowStartupLocation = 'Manual'
$win.Left = -30000; $win.Top = -30000
$win.ShowInTaskbar = $false
$win.ShowActivated = $false
$win.Width = $Width; $win.Height = $Height
$win.Show()

if ($ScrollControlName) {
    $scroll = $win.FindName($ScrollControlName)
    if ($scroll -is [Windows.Controls.ScrollViewer]) {
        $scroll.ScrollToEnd()
    }
}

$frame = New-Object Windows.Threading.DispatcherFrame
[Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
    [Windows.Threading.DispatcherPriority]::ApplicationIdle,
    [Action] { $frame.Continue = $false }) | Out-Null
[Windows.Threading.Dispatcher]::PushFrame($frame)

$target = $win.Content
$w = [int][Math]::Ceiling($target.ActualWidth); $h = [int][Math]::Ceiling($target.ActualHeight)
$bmp = New-Object Windows.Media.Imaging.RenderTargetBitmap($w, $h, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
$visual = New-Object Windows.Media.DrawingVisual
$ctx = $visual.RenderOpen()
$bg = $win.Background
if (-not $bg) { $bg = [Windows.Media.Brushes]::White }
$ctx.DrawRectangle($bg, $null, (New-Object Windows.Rect(0, 0, $w, $h)))
$ctx.DrawRectangle((New-Object Windows.Media.VisualBrush($target)), $null, (New-Object Windows.Rect(0, 0, $w, $h)))
$ctx.Close()
$bmp.Render($visual)
$enc = New-Object Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bmp))
$outDir = Split-Path -Parent ([IO.Path]::GetFullPath($Out))
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
$fs = [IO.File]::Create([IO.Path]::GetFullPath($Out))
$enc.Save($fs); $fs.Close()
$win.Close()
Write-Output ("OK {0} -> {1} ({2}x{3})" -f (Split-Path -Leaf $xamlPath), $Out, $w, $h)
