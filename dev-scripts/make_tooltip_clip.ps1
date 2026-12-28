<#
.SYNOPSIS
  Make a button's tooltip clip (tooltip.mp4) from a scene file. No Revit and
  nothing to install: WPF draws it, Windows' own H.264 encoder saves it.

.DESCRIPTION
  A scene (dev-scripts/tooltip_clips/scenes/<tool>.json) names the button, the
  things on screen and the steps. The tool's window is the real one, drawn by
  render_xaml.ps1 from its .xaml with made-up data. Rules and the scene format:
  docs/tooltip-clips.md.

  Always look at the sheet first: one picture with the end of every step.

.EXAMPLE
  powershell -NoProfile -STA -File dev-scripts/make_tooltip_clip.ps1 -Scene renumber -Sheet out.png
  powershell -NoProfile -STA -File dev-scripts/make_tooltip_clip.ps1 -Scene renumber
#>
param(
    [Parameter(Mandatory = $true)][string]$Scene,
    [string]$Sheet,
    [string]$Out,
    [int]$Quality = 60
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml

$repo = Split-Path -Parent $PSScriptRoot
$lib = Join-Path $repo 'Bainona-EG.extension\lib'
$here = Join-Path $PSScriptRoot 'tooltip_clips'
Add-Type -TypeDefinition ([IO.File]::ReadAllText((Join-Path $here 'ClipMaker.cs'))) `
    -ReferencedAssemblies PresentationFramework, PresentationCore, WindowsBase, System.Xaml

if (-not (Test-Path $Scene)) { $Scene = Join-Path $here "scenes\$Scene.json" }
$data = [IO.File]::ReadAllText((Resolve-Path $Scene).Path) | ConvertFrom-Json
$button = Join-Path $repo $data.button
if (-not (Test-Path $button)) { throw "No such button folder: $($data.button)" }

function Read-Picture([string]$path) {
    $b = New-Object Windows.Media.Imaging.BitmapImage
    $b.BeginInit()
    $b.UriSource = New-Object Uri($path, [UriKind]::Absolute)
    $b.CacheOption = [Windows.Media.Imaging.BitmapCacheOption]::OnLoad
    $b.EndInit(); $b.Freeze()
    return $b
}

$clip = New-Object Bainona.Clips.Clip
$clip.Label = $data.label
$icon = Join-Path $button 'icon.png'
if (Test-Path $icon) { $clip.Icon = Read-Picture $icon }

# colours and fonts come from the shared theme, never from the scene
$theme = [xml][IO.File]::ReadAllText((Join-Path $lib 'themes\OAColors.Light.xaml'))
foreach ($n in $theme.DocumentElement.ChildNodes) {
    if ($n.LocalName -eq 'SolidColorBrush') {
        $clip.Colors[$n.Key] = [Windows.Media.ColorConverter]::ConvertFromString($n.Color)
    }
}
$clip.Colors['CaptionBar'] = $clip.Colors['TextPrimary']
$fontDir = New-Object Uri((Join-Path $lib 'fonts\'), [UriKind]::Absolute)
$clip.Fonts['body'] = New-Object Windows.Media.FontFamily($fontDir, './#IBM Plex Sans')
$clip.Fonts['heading'] = New-Object Windows.Media.FontFamily($fontDir, './#Oxanium')
$clip.Fonts['mono'] = New-Object Windows.Media.FontFamily($fontDir, './#JetBrains Mono')

# --- the things on screen ------------------------------------------------------
$temp = Join-Path ([IO.Path]::GetTempPath()) ("bainona_clip_{0}" -f $PID)
New-Item -ItemType Directory -Path $temp | Out-Null
$words = 'id type text x y w h x2 y2 size thickness radius opacity fill stroke font align bold visible shadow'.Split(' ')
$raw = @{}; $places = @{}; $scales = @{}
try {
    foreach ($entry in $data.items) {
        # "like": start from another item, change only what is written here
        $p = @{}
        if ($entry.like) {
            if (-not $raw.ContainsKey($entry.like)) { throw "'like' names an unknown item: $($entry.like)" }
            foreach ($k in $raw[$entry.like].Keys) { if ($k -ne 'visible') { $p[$k] = $raw[$entry.like][$k] } }
        }
        foreach ($q in $entry.PSObject.Properties) { $p[$q.Name] = $q.Value }
        $raw[$entry.id] = $p

        $item = New-Object Bainona.Clips.Item
        foreach ($k in $p.Keys) {
            if (@('like', 'xaml', 'data', 'props', 'width', 'height', 'tab', 'theme', 'file') -contains $k) { continue }
            $name = $k.Substring(0, 1).ToUpper() + $k.Substring(1)
            if ($words -notcontains $k) { throw "Item '$($entry.id)': unknown word '$k'" }
            $item.$name = $p[$k]
        }
        if ($item.Type -eq 'window') {
            $png = Join-Path $temp "$($entry.id).png"; $where = Join-Path $temp "$($entry.id).bounds.json"
            $a = @{ Xaml = (Join-Path $button $p.xaml); Out = $png; Bounds = $where; Scale = 2 }
            if ($p.theme) { $a.Theme = $p.theme }
            if ($p.width) { $a.MaxWidth = $p.width }
            if ($p.height) { $a.MaxHeight = $p.height }
            if ($null -ne $p.tab) { $a.Tab = $p.tab }
            foreach ($pair in @(@('data', 'SampleData'), @('props', 'SetProps'))) {
                if (-not $p[$pair[0]]) { continue }
                $f = Join-Path $temp "$($entry.id).$($pair[0]).json"
                [IO.File]::WriteAllText($f, (ConvertTo-Json $p[$pair[0]] -Depth 8)); $a[$pair[1]] = $f
            }
            $said = & (Join-Path $PSScriptRoot 'render_xaml.ps1') @a
            if (-not (Test-Path $png)) { throw "Window '$($entry.id)' did not draw: $said" }
            $item.Image = Read-Picture $png
            if (-not $item.W) { $item.W = 608 }
            $scales[$entry.id] = $item.W / ($item.Image.PixelWidth / 2)
            $item.H = $item.Image.PixelHeight / 2 * $scales[$entry.id]
            $item.Shadow = $true
            $places[$entry.id] = [IO.File]::ReadAllText($where) | ConvertFrom-Json
        } elseif ($item.Type -eq 'image') {
            $item.Image = Read-Picture (Join-Path $button $p.file)
        }
        $clip.Items.Add($item)
    }

    # --- the steps ---------------------------------------------------------------
    foreach ($s in $data.steps) {
        $step = New-Object Bainona.Clips.Step
        foreach ($q in $s.PSObject.Properties) {
            switch ($q.Name) {
                'caption' { $step.Caption = $q.Value }
                'key' { $step.Key = $q.Value }
                'click' { $step.Click = $q.Value }
                'move' { $step.Move = $q.Value }
                'hold' { $step.Hold = $q.Value }
                'show' { foreach ($n in $q.Value) { $step.Show.Add($n) } }
                'hide' { foreach ($n in $q.Value) { $step.Hide.Add($n) } }
                'target' {
                    # "button" | [x, y] | {"in": window, "control": name} | {"in": window, "at": [x, y]}
                    $t = $q.Value; $step.HasTarget = $true
                    if ($t -is [string] -and $t -eq 'button') { $step.Target = New-Object Windows.Point(132, 24) }
                    elseif ($t -is [array]) { $step.Target = New-Object Windows.Point($t[0], $t[1]) }
                    else {
                        $w = $clip.Items | Where-Object { $_.Id -eq $t.in }
                        if ($t.control) {
                            $b = $places[$t.in].($t.control)
                            if (-not $b) { throw "Window '$($t.in)' shows no control '$($t.control)'" }
                            $x = $b[0] + $b[2] / 2; $y = $b[1] + $b[3] / 2
                        } else { $x = $t.at[0]; $y = $t.at[1] }
                        $k = $scales[$t.in]
                        $step.Target = New-Object Windows.Point(($w.X + $x * $k), ($w.Y + $y * $k))
                    }
                }
                default { throw "Step '$($s.caption)': unknown word '$($q.Name)'" }
            }
        }
        $clip.Steps.Add($step)
    }

    if ($Sheet) {
        $clip.Sheet([IO.Path]::GetFullPath($Sheet))
        Write-Output ("SHEET {0} ({1:0.0} s)" -f $Sheet, $clip.Seconds)
    } else {
        if (-not $Out) { $Out = Join-Path $button 'tooltip.mp4' }
        $Out = [IO.Path]::GetFullPath($Out)
        # to the temp folder first: a failed run must not damage the clip in the button's folder
        $made = Join-Path $temp 'tooltip.mp4'
        $clip.Encode($made, $Quality)
        Copy-Item $made $Out -Force
        Write-Output ("CLIP {0} ({1:0.0} s, {2:0} KB)" -f $Out, $clip.Seconds, ((Get-Item $Out).Length / 1KB))
    }
} finally {
    Remove-Item $temp -Recurse -Force
}
