<#
.SYNOPSIS
  Verify that every tool XAML file in Bainona-EG parses and renders in the light theme.

.DESCRIPTION
  Discovers every tool XAML via git ls-files "Bainona-EG.extension/*.xaml", excluding
  lib/OAStyles.xaml and lib/themes/*. Renders each one using PresentationFramework
  with the shared OAStyles theme merged (the exact same pipeline as render_xaml.ps1).
  Fails with exit code 1 if any window fails to parse or render, listing each error.
#>

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml

$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension\lib'

# git ls-files for extension XAML files minus shared styles and theme colors
Push-Location $repo
try {
    $files = git ls-files "Bainona-EG.extension/*.xaml" | Where-Object {
        $_ -notmatch 'lib[/\\]OAStyles\.xaml$' -and $_ -notmatch 'lib[/\\]themes[/\\]'
    }
} finally {
    Pop-Location
}

if (-not $files -or $files.Count -eq 0) {
    Write-Output "FAIL test_render_all_xaml.ps1: no XAML files found"
    exit 1
}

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

function New-SourcedDictionary([string]$path) {
    $d = New-Object Windows.ResourceDictionary
    $prop = [Windows.ResourceDictionary].GetProperty('Source')
    $prop.SetValue($d, (New-Object Uri($path, [UriKind]::Absolute)), $null)
    return , $d
}

$failed = @()
$passedCount = 0

foreach ($relPath in $files) {
    $fullPath = Join-Path $repo $relPath
    if (-not (Test-Path $fullPath)) {
        $failed += @{ File = $relPath; Error = "File not found" }
        continue
    }

    $win = $null
    try {
        $text = [IO.File]::ReadAllText($fullPath)
        $text = [regex]::Replace($text, '\s+x:Class="[^"]*"', '')
        $text = [regex]::Replace($text, "\s+($events)=""[^""]*""", '')

        $win = [Windows.Markup.XamlReader]::Parse($text)

        # Merge OAStyles
        $win.Resources.MergedDictionaries.Add((New-SourcedDictionary (Join-Path $lib 'OAStyles.xaml')))
        $win.SetResourceReference([Windows.Controls.Control]::ForegroundProperty, 'TextPrimary')
        $win.SetResourceReference([Windows.Controls.Control]::FontFamilyProperty, 'FontBody')

        # Header logo
        $logo = $win.FindName('UI_brand_logo')
        if ($logo) {
            $bmpImg = New-Object Windows.Media.Imaging.BitmapImage
            $bmpImg.BeginInit()
            $bmpImg.UriSource = New-Object Uri((Join-Path $lib "assets\logo-blue.png"), [UriKind]::Absolute)
            $bmpImg.CacheOption = [Windows.Media.Imaging.BitmapCacheOption]::OnLoad
            $bmpImg.EndInit()
            $logo.Source = $bmpImg
        }

        # Show off-screen to measure and arrange
        $win.WindowStartupLocation = 'Manual'
        $win.Left = -30000; $win.Top = -30000
        $win.ShowInTaskbar = $false
        $win.ShowActivated = $false
        if ($win.Width -gt 1400 -or [double]::IsNaN($win.Width)) { $win.Width = 1400 }
        if ($win.Height -gt 800 -or [double]::IsNaN($win.Height)) { $win.Height = 800 }
        $win.Show()

        $frame = New-Object Windows.Threading.DispatcherFrame
        [Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
            [Windows.Threading.DispatcherPriority]::ApplicationIdle,
            [Action] { $frame.Continue = $false }) | Out-Null
        [Windows.Threading.Dispatcher]::PushFrame($frame)

        # Render to RenderTargetBitmap
        $target = $win.Content
        $w = [int][Math]::Ceiling($target.ActualWidth)
        $h = [int][Math]::Ceiling($target.ActualHeight)
        if ($w -lt 1) { $w = 100 }
        if ($h -lt 1) { $h = 100 }

        $bmp = New-Object Windows.Media.Imaging.RenderTargetBitmap($w, $h, 96, 96, [Windows.Media.PixelFormats]::Pbgra32)
        $visual = New-Object Windows.Media.DrawingVisual
        $ctx = $visual.RenderOpen()
        $bg = $win.Background
        if (-not $bg) { $bg = [Windows.Media.Brushes]::White }
        $ctx.DrawRectangle($bg, $null, (New-Object Windows.Rect(0, 0, $w, $h)))
        $ctx.DrawRectangle((New-Object Windows.Media.VisualBrush($target)), $null, (New-Object Windows.Rect(0, 0, $w, $h)))
        $ctx.Close()
        $bmp.Render($visual)

        $win.Close()
        $win = $null
        $passedCount++
    } catch {
        if ($win) {
            try { $win.Close() } catch { }
            $win = $null
        }
        $errMsg = $_.Exception.Message
        if ($_.Exception.InnerException) {
            $errMsg += " Inner: " + $_.Exception.InnerException.Message
        }
        $failed += @{ File = $relPath; Error = $errMsg }
    }
}

if ($failed.Count -gt 0) {
    Write-Output ("FAIL test_render_all_xaml.ps1: {0} file(s) failed to parse/render:" -f $failed.Count)
    foreach ($item in $failed) {
        Write-Output ("  [ERROR] {0}: {1}" -f $item.File, $item.Error)
    }
    exit 1
}

Write-Output ("PASS test_render_all_xaml.ps1: all {0} tool XAML files parsed and rendered successfully" -f $passedCount)
exit 0
