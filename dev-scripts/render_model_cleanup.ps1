<# Render the production XAML with detached sample rows; no Revit or user settings. #>
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$button = Join-Path $repo 'Bainona-EG.extension\Bainona.tab\Template.panel\col2.stack\Model Cleanup.pushbutton'
$outDir = Join-Path $repo 'docs\mockups\model-cleanup\renders'
[void][IO.Directory]::CreateDirectory($outDir)
$source = [IO.File]::ReadAllText((Join-Path $button 'ModelCleanupUI.xaml'))
$helpText = & python -c "import sys; sys.path.insert(0, sys.argv[1]); from bainona.model_cleanup_logic import HELP; print(HELP)" (Join-Path $repo 'Bainona-EG.extension\lib')
if ($LASTEXITCODE -ne 0) { throw 'Could not load runtime help text' }
$helpXml = [Security.SecurityElement]::Escape(($helpText -join ''))
$renderer = Join-Path $PSScriptRoot 'render_xaml.ps1'
$tokens = $null; $parseErrors = $null
$rendererAst = [System.Management.Automation.Language.Parser]::ParseFile($renderer, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Renderer parse failed' }
$groups = @('Empty sheets', 'Placeholder sheets', 'Views not on sheets', 'CAD imports / links',
    'Unused view filters', 'Unused view templates', 'Unused text types', 'Unused dimension types',
    'Unused filled region types', 'Unused family types', 'Unused families', 'Unused line patterns',
    'Unused fill patterns', 'Unplaced rooms', 'Zero-area rooms', 'Unplaced spaces', 'Zero-area spaces',
    'Unplaced areas', 'Zero-area areas')
$tempXaml = Join-Path $outDir '.render-input.xaml'
$tempData = Join-Path $outDir '.render-data.json'
try {
    foreach ($armed in @($false, $true)) {
        $count = if ($armed) { 1 } else { 0 }
        $nodes = foreach ($label in $groups) {
            $selected = if ($label -eq 'Unused view templates') { ' IsSelected="True"' } else { '' }
            $n = if ($label -eq 'Unused view templates') { 4 } else { 12 }
            $tick = if ($label -eq 'Unused view templates') { $count } else { 0 }
            '<TreeViewItem Header="{0}  ({1} / {2})"{3}/>' -f $label, $tick, $n, $selected
        }
        $tree = '<TreeView x:Name="UI_groups" Background="{DynamicResource BgCard}" Foreground="{DynamicResource TextPrimary}" BorderThickness="0"><TreeViewItem Header="PROJECT CLEANUP" IsExpanded="True">' + ($nodes -join '') + '</TreeViewItem></TreeView>'
        $text = [regex]::Replace($source, '<TreeView x:Name="UI_groups"[^>]*/>', $tree)
        $text = [regex]::Replace($text, '(x:Name="UI_help" Text=")[^"]*', ('$1' + $helpXml))
        $text = $text.Replace('Text="Empty sheets"', 'Text="Unused view templates"')
        $text = $text.Replace('Text="No viewports or schedule instances. Active/open sheets are protected. Title blocks and annotations are NOT allowed cascades."', 'Text="Zero ViewTemplateId assignments AND zero ViewFamilyType.DefaultTemplateId references. Used/default templates are listed locked."')
        $text = $text.Replace('Text="0 items will be deleted"', ('Text="{0} items will be deleted"' -f $count))
        $text = $text.Replace('Text="0 visible | selection includes other groups and hidden rows"', 'Text="4 visible | selection includes other groups and hidden rows"')
        if ($armed) {
            $text = $text.Replace('x:Name="UI_confirm"', 'x:Name="UI_confirm" Text="DELETE"')
            $text = $text.Replace('IsEnabled="False" Click="UIe_delete"', 'IsEnabled="True" Click="UIe_delete"')
        }
        [IO.File]::WriteAllText($tempXaml, $text, (New-Object Text.UTF8Encoding($false)))
        $data = @{ UI_items = @(
            @{ Id=101; Name='Office_001  [101]'; Detail='0 view assignments; 0 view-type defaults'; Uses=0; Reason=''; CanTick=$true; Ticked=$armed },
            @{ Id=102; Name='Default floor template  [102]'; Detail='0 view assignments; 2 view-type defaults'; Uses=2; Reason='Now in use (2 references).'; CanTick=$false; Ticked=$false },
            @{ Id=103; Name='Coordination section  [103]'; Detail='6 view assignments; 0 view-type defaults'; Uses=6; Reason='Now in use (6 references).'; CanTick=$false; Ticked=$false },
            @{ Id=104; Name='Office detail template  [104]'; Detail='0 view assignments; 0 view-type defaults'; Uses=0; Reason=''; CanTick=$true; Ticked=$false }
        ) }
        [IO.File]::WriteAllText($tempData, ($data | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))
        foreach ($theme in @('light', 'dark')) {
            $state = if ($armed) { 'delete-typed' } else { 'normal' }
            & ($rendererAst.GetScriptBlock()) -Xaml $tempXaml -Theme $theme -Out (Join-Path $outDir "$theme-$state.png") -SampleData $tempData
        }
    }
} finally {
    if (Test-Path -LiteralPath $tempXaml) { Remove-Item -LiteralPath $tempXaml }
    if (Test-Path -LiteralPath $tempData) { Remove-Item -LiteralPath $tempData }
}
