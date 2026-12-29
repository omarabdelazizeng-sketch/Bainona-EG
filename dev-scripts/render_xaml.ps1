<#
.SYNOPSIS
  Render a Bainona tool window's XAML to a PNG with the shared theme applied,
  without Revit. Used to check that every window still loads and looks right
  in the light and dark themes.

.DESCRIPTION
  Loads the XAML with the real WPF parser (PresentationFramework on this PC),
  strips the UIe_* event-handler attributes (they need the IronPython window
  class), merges lib/OAStyles.xaml exactly like OABaseWindow does (plus
  lib/themes/OAColors.Dark.xaml for -Theme dark), shows the window off-screen,
  renders it to a bitmap and closes it.

  A parse error here is a parse error in Revit too, so a non-zero exit code
  means the window would fail to open.

  Optional -SampleRows fills every DataGrid with that many placeholder rows
  (each column bound to a property gets "Sample N") so row styles are visible.
  Optional -SampleData <path.json> maps DataGrid / ItemsControl x:Name values
  to arrays of row objects. Columns are the union of their properties; boolean
  columns stay boolean. Named JSON controls take precedence over -SampleRows,
  which still fills DataGrids not named in the JSON (including hidden tabs).
  Optional -Tab <int> selects that index on every TabControl named UI_tabs*.
  Without -Tab, each TabControl keeps the selection defined in its XAML.
  Optional -SetProps <path.json> sets properties of named controls after the
  sample data: {"UI_status": {"Text": "3 selected"}, "UI_x": {"Visibility": "Collapsed"}}.
  Optional -Bounds <out.json> writes where every named, visible control landed:
  {"UI_btn_ok": [x, y, width, height]}, in window pixels. -Scale 2 draws a
  sharper picture. -Width / -Height open the window at that size (its own
  minimum still applies). The tooltip clips use these (docs/tooltip-clips.md).

.EXAMPLE
  powershell -NoProfile -STA -File dev-scripts/render_xaml.ps1 `
      -Xaml "Bainona-EG.extension/Bainona.tab/.../LinkManagerUI.xaml" `
      -Theme dark -Out out.png -SampleRows 6
#>
param(
    [Parameter(Mandatory = $true)][string]$Xaml,
    [ValidateSet('light', 'dark')][string]$Theme = 'light',
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$SampleRows = 0,
    [int]$MaxWidth = 1600,
    [int]$MaxHeight = 1000,
    [string]$SampleData,
    [int]$Tab,
    [string]$SetProps,
    [string]$Bounds,
    [double]$Scale = 1,
    [double]$Width,
    [double]$Height
)

$ErrorActionPreference = 'Stop'
# render_data_link_*.ps1 and render_model_cleanup.ps1 run this text without its param block
if (-not $Scale) { $Scale = 1 }
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml

$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension\lib'
$xamlPath = (Resolve-Path $Xaml).Path

# --- load the XAML, minus event handlers -----------------------------------
$text = [IO.File]::ReadAllText($xamlPath)
$text = [regex]::Replace($text, '\s+x:Class="[^"]*"', '')
# Event attributes point at Python methods (UIe_* by convention, plus a few
# others); the WPF parser would look for them on a code-behind class.
$events = 'Click|Checked|Unchecked|Loaded|Closing|Closed|SelectionChanged|TextChanged|' +
          'MouseLeftButtonDown|MouseLeftButtonUp|MouseDoubleClick|PreviewMouseLeftButtonDown|' +
          'PreviewKeyDown|KeyDown|KeyUp|LostFocus|GotFocus|DropDownClosed|DropDownOpened|' +
          'CellEditEnding|BeginningEdit|PreparingCellForEdit|CurrentCellChanged|Sorting|PreviewTextInput|' +
          'Drop|DragOver|DragEnter|DragLeave|PreviewMouseMove|MouseMove|SizeChanged|' +
          'ValueChanged|Expanded|Collapsed|ContextMenuOpening|Opened|PreviewMouseRightButtonDown|' +
          'MouseRightButtonUp|PreviewMouseWheel|ScrollChanged|AutoGeneratingColumn|LoadingRow|' +
          'SelectedCellsChanged|CellEditEnded|RowEditEnding|MouseEnter|MouseLeave|Unloaded|' +
          'PreviewMouseDown|MouseDown|MouseUp|DragStarted|DragCompleted|DragDelta|' +
          'IsVisibleChanged|SelectedItemChanged|PreviewDragOver|PreviewDrop|GiveFeedback'
$text = [regex]::Replace($text, "\s+($events)=""[^""]*""", '')

try {
    $win = [Windows.Markup.XamlReader]::Parse($text)
} catch {
    Write-Output ("PARSE-ERROR {0}: {1}" -f $xamlPath, $_.Exception.InnerException.Message + ' ' + $_.Exception.Message)
    exit 2
}

# A page (UserControl) is drawn inside a plain window, with its own names.
if ($win -isnot [Windows.Window]) {
    $page = $win
    $win = New-Object Windows.Window
    $win.Width = 1140; $win.Height = 1000
    $win.SetResourceReference([Windows.Controls.Control]::BackgroundProperty, 'BgPage')
    [Windows.NameScope]::SetNameScope($win, [Windows.NameScope]::GetNameScope($page))
    $win.Content = $page
}

# --- theme, exactly as OABaseWindow applies it --------------------------------
# PowerShell treats a ResourceDictionary as a hashtable, so "$d.Source = x"
# would add a KEY named Source. Set the CLR property through reflection.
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

# header logo, as OABaseWindow._set_brand_logo does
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

# --- optional sample rows -----------------------------------------------------
function Get-Descendants($node) {
    $kids = @()
    if ($node -is [Windows.DependencyObject]) {
        foreach ($c in [Windows.LogicalTreeHelper]::GetChildren($node)) {
            if ($c -is [Windows.DependencyObject]) { $kids += $c; $kids += Get-Descendants $c }
        }
    }
    return $kids
}
$sampleNames = @{}
if ($SampleData) {
    $samples = [IO.File]::ReadAllText((Resolve-Path $SampleData).Path) | ConvertFrom-Json
    foreach ($entry in $samples.PSObject.Properties) {
        $sampleNames[$entry.Name] = $true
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
if ($PSBoundParameters.ContainsKey('Tab')) {
    foreach ($tabs in (Get-Descendants $win | Where-Object {
        $_ -is [Windows.Controls.TabControl] -and $_.Name -like 'UI_tabs*'
    })) {
        $tabs.SelectedIndex = $Tab
    }
}
if ($SampleRows -gt 0) {
    foreach ($grid in (Get-Descendants $win | Where-Object { $_ -is [Windows.Controls.DataGrid] })) {
        if ($sampleNames.ContainsKey($grid.Name)) { continue }
        $props = @()
        foreach ($col in $grid.Columns) {
            $b = $null
            if ($col -is [Windows.Controls.DataGridBoundColumn]) { $b = $col.Binding }
            if ($b -and $b.Path -and $b.Path.Path -and $b.Path.Path -notmatch '[\[\.]') { $props += $b.Path.Path }
        }
        if ($props.Count -eq 0) { continue }
        $table = New-Object Data.DataTable
        foreach ($p in ($props | Select-Object -Unique)) { [void]$table.Columns.Add($p, [object]) }
        for ($i = 1; $i -le $SampleRows; $i++) {
            $row = $table.NewRow()
            foreach ($p in ($props | Select-Object -Unique)) {
                $row[$p] = if ($p -match '^(Is|Has)') { ($i % 2 -eq 0) } else { "Sample $i" }
            }
            [void]$table.Rows.Add($row)
        }
        $grid.ItemsSource = $table.DefaultView
        if ($grid.Items.Count -gt 1) { $grid.SelectedIndex = 1 }
    }
}

if ($SetProps) {
    $wanted = [IO.File]::ReadAllText((Resolve-Path $SetProps).Path) | ConvertFrom-Json
    foreach ($entry in $wanted.PSObject.Properties) {
        $control = $win.FindName($entry.Name)
        if ($null -eq $control) { Write-Output ("NO-CONTROL {0}" -f $entry.Name); exit 3 }
        foreach ($p in $entry.Value.PSObject.Properties) {
            # "Items": ["a", "b"] fills a combo box or list
            if ($p.Name -eq 'Items') { $control.Items.Clear(); foreach ($v in $p.Value) { [void]$control.Items.Add($v) } }
            else { $control.($p.Name) = $p.Value }
        }
    }
}

# --- show off-screen, render, close --------------------------------------------
$win.WindowStartupLocation = 'Manual'
$win.Left = -30000; $win.Top = -30000
$win.ShowInTaskbar = $false
$win.ShowActivated = $false
if ($Width) { $win.Width = $Width; $MaxWidth = [Math]::Max($MaxWidth, $Width) }
if ($Height) { $win.Height = $Height; $MaxHeight = [Math]::Max($MaxHeight, $Height) }
if ($win.Width -gt $MaxWidth -or [double]::IsNaN($win.Width)) { $win.Width = [Math]::Min($MaxWidth, 1400) }
if ($win.Height -gt $MaxHeight -or [double]::IsNaN($win.Height)) { $win.Height = [Math]::Min($MaxHeight, 800) }
$win.Show()
$frame = New-Object Windows.Threading.DispatcherFrame
[Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
    [Windows.Threading.DispatcherPriority]::ApplicationIdle,
    [Action] { $frame.Continue = $false }) | Out-Null
[Windows.Threading.Dispatcher]::PushFrame($frame)

$target = $win.Content
$w = [int][Math]::Ceiling($target.ActualWidth); $h = [int][Math]::Ceiling($target.ActualHeight)
$bmp = New-Object Windows.Media.Imaging.RenderTargetBitmap(
    [int]($w * $Scale), [int]($h * $Scale), (96 * $Scale), (96 * $Scale), [Windows.Media.PixelFormats]::Pbgra32)
if ($Bounds) {
    $places = [ordered]@{}
    foreach ($node in (@($target) + @(Get-Descendants $target))) {
        if ($node -isnot [Windows.FrameworkElement] -or -not $node.Name -or -not $node.IsVisible) { continue }
        try { $at = $node.TransformToAncestor($target).Transform((New-Object Windows.Point(0, 0))) } catch { continue }
        $places[$node.Name] = @([Math]::Round($at.X, 1), [Math]::Round($at.Y, 1),
                                [Math]::Round($node.ActualWidth, 1), [Math]::Round($node.ActualHeight, 1))
    }
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($Bounds), ($places | ConvertTo-Json))
}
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
