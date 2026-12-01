<#
.SYNOPSIS
  Render shared buttons and detect gaps in every secondary-button outline.
.DESCRIPTION
  Tests both themes by default. -StylesPath accepts a scratch OAStyles.xaml
  (with its relative themes/fonts beside it) for the failing regression control.
  All button bounds come from FindName/TransformToAncestor, in 96-DPI pixels.
#>
param(
    [string]$StylesPath,
    [ValidateSet('all', 'light', 'dark')][string]$Theme = 'all',
    [string]$OutDirectory
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml
$lib = Join-Path (Split-Path -Parent $PSScriptRoot) 'Bainona-EG.extension\lib'
if (-not $StylesPath) { $StylesPath = Join-Path $lib 'OAStyles.xaml' }
$StylesPath = (Resolve-Path -LiteralPath $StylesPath).Path
if ($OutDirectory) {
    $OutDirectory = [IO.Path]::GetFullPath($OutDirectory)
    [void][IO.Directory]::CreateDirectory($OutDirectory)
}

# Two rows keep every label on-screen even on a small desktop. Button bounds
# are measured after layout, never inferred from label lengths or font metrics.
$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Chamfer outline regression" SizeToContent="WidthAndHeight"
        Background="{DynamicResource BgPage}" UseLayoutRounding="True">
  <Border Background="{DynamicResource BgPage}" Padding="12">
    <StackPanel>
      <StackPanel Orientation="Horizontal" Margin="0,0,0,12">
        <Button x:Name="sec_short_auto" Style="{DynamicResource BrandSecondaryButton}" Content="OK" Margin="6,0"/>
        <Button x:Name="sec_medium_auto" Style="{DynamicResource BrandSecondaryButton}" Content="Run Import" Margin="6,0"/>
        <Button x:Name="sec_long_auto" Style="{DynamicResource BrandSecondaryButton}" Content="Generate Sheets" Margin="6,0"/>
        <Button x:Name="sec_short_fixed" Style="{DynamicResource BrandSecondaryButton}" Content="OK" Width="80" Margin="6,0"/>
        <Button x:Name="sec_medium_fixed" Style="{DynamicResource BrandSecondaryButton}" Content="Run Import" Width="160" Margin="6,0"/>
        <Button x:Name="sec_long_fixed" Style="{DynamicResource BrandSecondaryButton}" Content="Generate Sheets" Width="240" Margin="6,0"/>
      </StackPanel>
      <StackPanel Orientation="Horizontal">
        <Button x:Name="pri_short_auto" Style="{DynamicResource BrandPrimaryButton}" Content="OK" Margin="6,0"/>
        <Button x:Name="pri_medium_auto" Style="{DynamicResource BrandPrimaryButton}" Content="Run Import" Margin="6,0"/>
        <Button x:Name="pri_long_auto" Style="{DynamicResource BrandPrimaryButton}" Content="Generate Sheets" Margin="6,0"/>
        <Button x:Name="pri_short_fixed" Style="{DynamicResource BrandPrimaryButton}" Content="OK" Width="80" Margin="6,0"/>
        <Button x:Name="pri_medium_fixed" Style="{DynamicResource BrandPrimaryButton}" Content="Run Import" Width="160" Margin="6,0"/>
        <Button x:Name="pri_long_fixed" Style="{DynamicResource BrandPrimaryButton}" Content="Generate Sheets" Width="240" Margin="6,0"/>
      </StackPanel>
    </StackPanel>
  </Border>
</Window>
'@

function New-SourcedDictionary([string]$path) {
    # ResourceDictionary looks like a hashtable to PowerShell: set the actual
    # CLR Source property, exactly as render_xaml.ps1 does.
    $dictionary = New-Object Windows.ResourceDictionary
    [Windows.ResourceDictionary].GetProperty('Source').SetValue(
        $dictionary, (New-Object Uri($path, [UriKind]::Absolute)), $null)
    return , $dictionary
}

function Test-OutlinePixel([int]$x, [int]$y, [bool]$horizontal) {
    # The line can straddle pixel centres. Search only its 1px normal
    # neighbourhood, never along the edge (which would conceal a real gap).
    # Match the actual themed stroke, including its antialiased blend with
    # either surface. Pbgra32 is opaque over our surface.
    foreach ($offset in -1..1) {
        $px = $x; $py = $y
        if ($horizontal) { $py += $offset } else { $px += $offset }
        if ($px -lt 0 -or $px -ge $w -or $py -lt 0 -or $py -ge $h) { continue }
        $index = $py * $stride + $px * 4
        if ($pixels[$index + 3] -ne 255) { continue }
        $b = [int]$pixels[$index]; $g = [int]$pixels[$index + 1]; $r = [int]$pixels[$index + 2]
        $isSurface = $false
        foreach ($surface in $surfaces) {
            if ([Math]::Abs($b - $surface.B) -le 3 -and
                [Math]::Abs($g - $surface.G) -le 3 -and
                [Math]::Abs($r - $surface.R) -le 3) { $isSurface = $true }
        }
        if ($isSurface) { continue }
        foreach ($surface in $surfaces) {
            $db = [int]$stroke.B - $surface.B
            $dg = [int]$stroke.G - $surface.G
            $dr = [int]$stroke.R - $surface.R
            $norm = $db * $db + $dg * $dg + $dr * $dr
            if ($norm -eq 0) { continue }
            $coverage = (($b - $surface.B) * $db + ($g - $surface.G) * $dg + ($r - $surface.R) * $dr) / $norm
            # At least 25% of a stroke; colours away from this blend line
            # (for example a label glyph) cannot satisfy the check.
            if ($coverage -ge 0.25 -and $coverage -le 1.05 -and
                [Math]::Abs($b - $surface.B - $coverage * $db) -le 3 -and
                [Math]::Abs($g - $surface.G - $coverage * $dg) -le 3 -and
                [Math]::Abs($r - $surface.R - $coverage * $dr) -le 3) { return $true }
        }
    }
    return $false
}

$failures = @()
$themes = if ($Theme -eq 'all') { @('light', 'dark') } else { @($Theme) }
foreach ($mode in $themes) {
    $win = $null
    try {
        $win = [Windows.Markup.XamlReader]::Parse($xaml)
        # Same merge order and resource references as render_xaml.ps1.
        $win.Resources.MergedDictionaries.Add((New-SourcedDictionary $StylesPath))
        if ($mode -eq 'dark') {
            $win.Resources.MergedDictionaries.Add((New-SourcedDictionary (Join-Path $lib 'themes\OAColors.Dark.xaml')))
        }
        $win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
        $win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')
        $win.WindowStartupLocation = 'Manual'
        $win.Left = -30000; $win.Top = -30000
        $win.ShowInTaskbar = $false
        $win.ShowActivated = $false
        $win.Show()
        $frame = New-Object Windows.Threading.DispatcherFrame
        [void][Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
            [Windows.Threading.DispatcherPriority]::ApplicationIdle,
            [Action] { $frame.Continue = $false })
        [Windows.Threading.Dispatcher]::PushFrame($frame)

        $target = $win.Content
        $w = [int][Math]::Ceiling($target.ActualWidth)
        $h = [int][Math]::Ceiling($target.ActualHeight)
        $bitmap = New-Object Windows.Media.Imaging.RenderTargetBitmap($w, $h, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
        $visual = New-Object Windows.Media.DrawingVisual
        $context = $visual.RenderOpen()
        $context.DrawRectangle($win.Background, $null, (New-Object Windows.Rect(0, 0, $w, $h)))
        # The root Border paints its full bounds, preserving the same coordinate
        # space as TransformToAncestor when VisualBrush renders the content.
        $context.DrawRectangle((New-Object Windows.Media.VisualBrush($target)), $null, (New-Object Windows.Rect(0, 0, $w, $h)))
        $context.Close()
        $bitmap.Render($visual)
        if ($OutDirectory) {
            $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
            $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
            $stream = [IO.File]::Create((Join-Path $OutDirectory ('buttons-{0}.png' -f $mode)))
            try { $encoder.Save($stream) } finally { $stream.Dispose() }
        }
        $stride = $w * 4
        $pixels = New-Object byte[] ($stride * $h)
        $bitmap.CopyPixels($pixels, $stride, 0)
        $before = $failures.Count

        foreach ($variant in @('sec', 'pri')) {
            foreach ($size in @('short_auto', 'medium_auto', 'long_auto', 'short_fixed', 'medium_fixed', 'long_fixed')) {
                $name = '{0}_{1}' -f $variant, $size
                $button = $win.FindName($name)
                $styleKey = if ($variant -eq 'sec') { 'BrandSecondaryButton' } else { 'BrandPrimaryButton' }
                if (-not $button -or -not $button.Template -or $button.Style -ne $win.FindResource($styleKey)) {
                    throw "$mode/$name failed to resolve $styleKey"
                }
                $point = $button.TransformToAncestor($target).Transform((New-Object Windows.Point(0, 0)))
                $left = [int][Math]::Round($point.X)
                $top = [int][Math]::Round($point.Y)
                $right = $left + [int][Math]::Round($button.ActualWidth) - 1
                $bottom = $top + [int][Math]::Round($button.ActualHeight) - 1
                if ($right - $left -lt 12 -or $bottom - $top -lt 12 -or
                    $left -lt 0 -or $top -lt 0 -or $right -ge $w -or $bottom -ge $h) {
                    throw "$mode/$name has empty or clipped bounds"
                }
                if ($variant -eq 'pri') { continue } # Filled buttons have no outline.
                $stroke = $button.BorderBrush.Color
                $surfaces = @($win.Background.Color, $button.Background.Color)
                # Top: left+6 to right. Bottom: left to right-6.
                # Left: top+6 to bottom. Right: top to bottom-6.
                foreach ($edge in @('top', 'bottom', 'left', 'right')) {
                    $horizontal = $edge -eq 'top' -or $edge -eq 'bottom'
                    switch ($edge) {
                        'top' { $start = $left + 6; $end = $right; $fixed = $top }
                        'bottom' { $start = $left; $end = $right - 6; $fixed = $bottom }
                        'left' { $start = $top + 6; $end = $bottom; $fixed = $left }
                        'right' { $start = $top; $end = $bottom - 6; $fixed = $right }
                    }
                    for ($position = $start; $position -le $end; $position++) {
                        $x = $fixed; $y = $position
                        if ($horizontal) { $x = $position; $y = $fixed }
                        if (-not (Test-OutlinePixel $x $y $horizontal)) {
                            $failures += "$mode/$name gap on $edge edge at ($x,$y)"
                            break
                        }
                    }
                }
            }
        }
        if ($failures.Count -eq $before) {
            Write-Output "PASS ${mode}: 6 secondary outlines continuous; 12 shared buttons rendered"
        }
    } catch {
        $failures += "$mode render/check error: $($_.Exception.Message)"
    } finally {
        if ($win) { $win.Close() }
    }
}
if ($failures.Count) {
    Write-Output ("FAIL test_chamfer_buttons.ps1: {0} failure(s)" -f $failures.Count)
    $failures | ForEach-Object { Write-Output "  $_" }
    exit 1
}
exit 0
