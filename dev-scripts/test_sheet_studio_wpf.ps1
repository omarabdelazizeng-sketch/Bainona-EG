<# Real WPF layout/hit tests for Sheet Studio's windows, without Revit or synthetic mouse clicks.

Until 1.77.0 this ran the retired button's windows (now in archive/sheet-studio-old/).
It now loads every Window XAML of the new button; its page UserControls
(ExportPageUI, ExportViewsUI, RevisionsPageUI) are hosted by the main window and
rendered by test_render_all_xaml.ps1. #>
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml
$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension/lib'
$bundle = Join-Path $repo 'Bainona-EG.extension/Bainona.tab/Sheets.panel/Sheet Studio Next.pushbutton'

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

# Every XAML whose root element is a Window (an <?xml ...?> line or comments may come first).
$files = @(Get-ChildItem -LiteralPath $bundle -Filter '*.xaml' | Sort-Object Name | Where-Object {
    [IO.File]::ReadAllText($_.FullName) -match '^\s*(<\?xml[^>]*\?>\s*)?(<!--[\s\S]*?-->\s*)*<Window\b' } | ForEach-Object { $_.Name })
Assert ($files.Count -ge 10) "Expected the Sheet Studio windows in $bundle, found $($files.Count)"
Assert ($files -contains 'SheetStudioNextUI.xaml') 'The main Sheet Studio window was not found'
Assert ($files -contains 'DeleteNextUI.xaml') 'The Delete window was not found'

$checks = 0
foreach ($theme in @('light', 'dark')) {
    foreach ($file in $files) {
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
            if ($file -eq 'DeleteNextUI.xaml') {
                Assert (-not $win.FindName('UI_delete_views').IsChecked) "View deletion must default OFF ($theme)"
                $win.FindName('UI_view_list').Text = (1..12 | ForEach-Object { "View: Floor plan $_" }) -join "`n"
                $checks++
            }
            $win.Show(); Pump
            # Hit-test the centre of every visible button, at the opened size and, when the
            # window sets a minimum size, at that size. Layout tests only: a real press and
            # release stays live QA in Revit.
            $sizes = @($false)
            if ($win.MinWidth -gt 0 -and $win.MinHeight -gt 0) { $sizes += $true }
            foreach ($small in $sizes) {
                if ($small) { $win.Height = $win.MinHeight; $win.Width = $win.MinWidth; Pump }
                $buttons = @(Descendants $win | Where-Object { $_ -is [Windows.Controls.Button] -and $_.IsVisible })
                foreach ($button in $buttons) {
                    # A disabled button is not hit-testable; Python enables it once the input is valid.
                    if (-not $button.IsEnabled) { $button.IsEnabled = $true; Pump }
                    [void]$button.Focus(); Pump
                    $point = $button.TranslatePoint((New-Object Windows.Point(($button.ActualWidth/2), ($button.ActualHeight/2))), $win)
                    $hit = $win.InputHitTest($point)
                    while ($hit -and $hit -isnot [Windows.Controls.Button]) { $hit = [Windows.Media.VisualTreeHelper]::GetParent($hit) }
                    $label = if ($button.Name) { $button.Name } else { "$($button.Content)" }
                    Assert ([Object]::ReferenceEquals($hit, $button)) "Button centre misses in $file ($theme, min=$small): $label"
                    Assert ($point.Y -lt $win.ActualHeight) "Button outside client area in $file ($theme, min=$small): $label"
                    $checks++
                }
            }
            if ($OutDir) { Save-Png $win.Content (Join-Path $OutDir ($file.Replace('.xaml', '') + '-' + $theme + '.png')) }
        } finally { $win.Close() }
    }
}
Write-Output "PASS Sheet Studio WPF: $checks button hit/layout checks in $($files.Count) windows, both themes"
