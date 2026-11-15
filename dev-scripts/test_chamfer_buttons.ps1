<#
.SYNOPSIS
  Regression test for chamfer button outline continuity on auto-width and fixed-width buttons.

.DESCRIPTION
  Builds a fixture XAML with a row of BrandSecondaryButton and BrandPrimaryButton
  buttons of several label lengths (without Width and with Width set), renders it
  through the same theme merge as render_xaml.ps1, locates each secondary button
  via FindName and TransformToAncestor, and verifies that its outline is continuous:
    - Top edge: continuous from the end of the top-left diagonal (x = left + 6) to right edge
    - Bottom edge: continuous from left edge to start of bottom-right diagonal (x = right - 6)
    - Left edge: continuous from y = top + 6 to bottom edge
    - Right edge: continuous from y = top to bottom - 6
  Exits with code 1 naming any failing button if a background-coloured gap is found.
#>
param(
    [string]$StylesPath
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml

$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension\lib'
if (-not $StylesPath) {
    $StylesPath = Join-Path $lib 'OAStyles.xaml'
} else {
    $StylesPath = (Resolve-Path $StylesPath).Path
}

$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Chamfer Button Outline Test"
        Background="{DynamicResource BgPage}"
        SizeToContent="WidthAndHeight">
    <StackPanel x:Name="UI_root" Orientation="Horizontal" Margin="0">
        <Button x:Name="btn_sec_short_auto" Style="{DynamicResource BrandSecondaryButton}" Content="OK" Margin="10,0"/>
        <Button x:Name="btn_sec_med_auto" Style="{DynamicResource BrandSecondaryButton}" Content="Run Import" Margin="10,0"/>
        <Button x:Name="btn_sec_long_auto" Style="{DynamicResource BrandSecondaryButton}" Content="Generate Sheets from Selected Views" Margin="10,0"/>
        <Button x:Name="btn_sec_short_fixed" Style="{DynamicResource BrandSecondaryButton}" Width="80" Content="OK" Margin="10,0"/>
        <Button x:Name="btn_sec_med_fixed" Style="{DynamicResource BrandSecondaryButton}" Width="160" Content="Run Import" Margin="10,0"/>
        <Button x:Name="btn_sec_long_fixed" Style="{DynamicResource BrandSecondaryButton}" Width="300" Content="Generate Sheets from Selected Views" Margin="10,0"/>
        <Button x:Name="btn_pri_short_auto" Style="{DynamicResource BrandPrimaryButton}" Content="OK" Margin="10,0"/>
        <Button x:Name="btn_pri_med_auto" Style="{DynamicResource BrandPrimaryButton}" Content="Run Import" Margin="10,0"/>
        <Button x:Name="btn_pri_long_auto" Style="{DynamicResource BrandPrimaryButton}" Content="Generate Sheets from Selected Views" Margin="10,0"/>
        <Button x:Name="btn_pri_short_fixed" Style="{DynamicResource BrandPrimaryButton}" Width="80" Content="OK" Margin="10,0"/>
        <Button x:Name="btn_pri_med_fixed" Style="{DynamicResource BrandPrimaryButton}" Width="160" Content="Run Import" Margin="10,0"/>
        <Button x:Name="btn_pri_long_fixed" Style="{DynamicResource BrandPrimaryButton}" Width="300" Content="Generate Sheets from Selected Views" Margin="10,0"/>
    </StackPanel>
</Window>
'@

$win = [Windows.Markup.XamlReader]::Parse($xaml)

function New-SourcedDictionary([string]$path) {
    $d = New-Object Windows.ResourceDictionary
    $prop = [Windows.ResourceDictionary].GetProperty('Source')
    $prop.SetValue($d, (New-Object Uri($path, [UriKind]::Absolute)), $null)
    return , $d
}

$win.Resources.MergedDictionaries.Add((New-SourcedDictionary $StylesPath))
$win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
$win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')

$win.WindowStartupLocation = 'Manual'
$win.Left = -30000; $win.Top = -30000
$win.ShowInTaskbar = $false
$win.ShowActivated = $false
$win.Show()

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

$vb = New-Object Windows.Media.VisualBrush($target)
$vb.Stretch = [Windows.Media.Stretch]::None
$vb.Viewbox = New-Object Windows.Rect(0, 0, $w, $h)
$vb.ViewboxUnits = [Windows.Media.BrushMappingMode]::Absolute
$vb.Viewport = New-Object Windows.Rect(0, 0, $w, $h)
$vb.ViewportUnits = [Windows.Media.BrushMappingMode]::Absolute
$ctx.DrawRectangle($vb, $null, (New-Object Windows.Rect(0, 0, $w, $h)))
$ctx.Close()
$bmp.Render($visual)

$stride = $w * 4
$pixels = New-Object byte[] ($stride * $h)
$bmp.CopyPixels($pixels, $stride, 0)

function Get-Pixel([int]$x, [int]$y) {
    if ($x -lt 0 -or $x -ge $w -or $y -lt 0 -or $y -ge $h) { return $null }
    $idx = $y * $stride + $x * 4
    return @{
        B = $pixels[$idx]
        G = $pixels[$idx + 1]
        R = $pixels[$idx + 2]
        A = $pixels[$idx + 3]
    }
}

function Is-BackgroundPixel($p) {
    if (-not $p) { return $true }
    # Background in light theme: BgPage (238, 242, 247), BgCard (252, 253, 254), or White.
    # BorderMedium stroke is approx (168-180, 184-195, 203-215).
    # Background pixels have R >= 230 and G >= 230 and B >= 230.
    return ($p.R -ge 230 -and $p.G -ge 230 -and $p.B -ge 230)
}

function Has-BorderPixel([int]$x, [int]$y, [string]$axis) {
    # Check (x, y) and +/- 1px along the normal axis to account for subpixel antialiasing
    $coords = @()
    if ($axis -eq 'horizontal') {
        $coords += @{ X = $x; Y = $y }
        $coords += @{ X = $x; Y = $y - 1 }
        $coords += @{ X = $x; Y = $y + 1 }
    } else {
        $coords += @{ X = $x; Y = $y }
        $coords += @{ X = $x - 1; Y = $y }
        $coords += @{ X = $x + 1; Y = $y }
    }

    foreach ($c in $coords) {
        $p = Get-Pixel $c.X $c.Y
        if ($p -and -not (Is-BackgroundPixel $p)) {
            return $true
        }
    }
    return $false
}

$secButtons = @(
    'btn_sec_short_auto',
    'btn_sec_med_auto',
    'btn_sec_long_auto',
    'btn_sec_short_fixed',
    'btn_sec_med_fixed',
    'btn_sec_long_fixed'
)

$failures = @()

foreach ($name in $secButtons) {
    $btn = $win.FindName($name)
    if (-not $btn) {
        $failures += "Button $name not found in visual tree."
        continue
    }

    $transform = $btn.TransformToAncestor($target)
    $pt = $transform.Transform((New-Object Windows.Point(0, 0)))
    $left = [int][Math]::Round($pt.X)
    $top = [int][Math]::Round($pt.Y)
    $bw = [int][Math]::Round($btn.ActualWidth)
    $bh = [int][Math]::Round($btn.ActualHeight)
    $right = $left + $bw - 1
    $bottom = $top + $bh - 1

    # 1. Top edge: continuous from end of top-left diagonal (x = left + 6) to right edge (x = right)
    for ($x = $left + 6; $x -le $right; $x++) {
        if (-not (Has-BorderPixel $x $top 'horizontal')) {
            $p = Get-Pixel $x $top
            $failures += ("{0}: gap on top edge at x={1}, y={2} (RGB: {3},{4},{5})" -f $name, $x, $top, $p.R, $p.G, $p.B)
            break
        }
    }

    # 2. Bottom edge: continuous from left edge (x = left) to start of bottom-right diagonal (x = right - 6)
    for ($x = $left; $x -le ($right - 6); $x++) {
        if (-not (Has-BorderPixel $x $bottom 'horizontal')) {
            $p = Get-Pixel $x $bottom
            $failures += ("{0}: gap on bottom edge at x={1}, y={2} (RGB: {3},{4},{5})" -f $name, $x, $bottom, $p.R, $p.G, $p.B)
            break
        }
    }

    # 3. Left edge: continuous from y = top + 6 to bottom edge
    for ($y = $top + 6; $y -le $bottom; $y++) {
        if (-not (Has-BorderPixel $left $y 'vertical')) {
            $p = Get-Pixel $left $y
            $failures += ("{0}: gap on left edge at x={1}, y={2} (RGB: {3},{4},{5})" -f $name, $left, $y, $p.R, $p.G, $p.B)
            break
        }
    }

    # 4. Right edge: continuous from y = top to bottom - 6
    for ($y = $top; $y -le ($bottom - 6); $y++) {
        if (-not (Has-BorderPixel $right $y 'vertical')) {
            $p = Get-Pixel $right $y
            $failures += ("{0}: gap on right edge at x={1}, y={2} (RGB: {3},{4},{5})" -f $name, $right, $y, $p.R, $p.G, $p.B)
            break
        }
    }
}

$win.Close()

if ($failures.Count -gt 0) {
    Write-Output ("FAIL test_chamfer_buttons.ps1: {0} outline gap(s) detected:" -f $failures.Count)
    foreach ($f in $failures) {
        Write-Output ("  " + $f)
    }
    exit 1
}

Write-Output "PASS test_chamfer_buttons.ps1: all secondary buttons have continuous outlines"
exit 0
