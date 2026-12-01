<#
.SYNOPSIS
  Render every tracked tool XAML in light mode using render_xaml.ps1 itself.
.DESCRIPTION
  Excludes only OAStyles.xaml and lib/themes. Each render uses a fresh STA
  Windows PowerShell process so a parse failure cannot stop the remaining files.
  Script blocks retain PSScriptRoot and work when -File is disabled by policy;
  no execution-policy setting is changed. Temporary PNGs are removed afterwards.
#>
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$powershell = Join-Path $PSHOME 'powershell.exe'
$renderer = (Join-Path $PSScriptRoot 'render_xaml.ps1').Replace("'", "''")
$files = @(git -C $repo ls-files --cached --others --exclude-standard 'Bainona-EG.extension/*.xaml' | Sort-Object -Unique)
if ($LASTEXITCODE -ne 0) { throw 'git ls-files failed' }
$files = @($files | Where-Object {
    $_ -ne 'Bainona-EG.extension/lib/OAStyles.xaml' -and
    $_ -notlike 'Bainona-EG.extension/lib/themes/*'
})
if (-not $files.Count) { throw 'No tool XAML files found' }

$outputDir = Join-Path ([IO.Path]::GetTempPath()) ('bainona-xaml-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($outputDir)
$failed = @()
$passed = 0
try {
    foreach ($file in $files) {
        $png = Join-Path $outputDir 'window.png'
        $xamlPath = (Join-Path $repo $file).Replace("'", "''")
        $escapedPng = $png.Replace("'", "''")
        $command = @"
`$ErrorActionPreference = 'Stop'
`$tokens = `$null; `$parseErrors = `$null
`$ast = [System.Management.Automation.Language.Parser]::ParseFile('$renderer', [ref]`$tokens, [ref]`$parseErrors)
if (`$parseErrors.Count) { `$parseErrors | ForEach-Object { Write-Output `$_ }; exit 1 }
& (`$ast.GetScriptBlock()) -Xaml '$xamlPath' -Theme light -Out '$escapedPng'
"@
        # Native stderr must be captured as evidence rather than terminating
        # this parent on the first failing window.
        $ErrorActionPreference = 'Continue'
        try {
            $output = @(& $powershell -NoProfile -NonInteractive -STA -Command $command 2>&1)
            $code = $LASTEXITCODE
        } finally { $ErrorActionPreference = 'Stop' }
        if ($code -ne 0 -or -not [IO.File]::Exists($png)) {
            $failed += ('{0} (exit {1}): {2}' -f $file, $code, ($output -join [Environment]::NewLine))
        } else { $passed++ }
        if ([IO.File]::Exists($png)) { Remove-Item -LiteralPath $png }
    }
} finally {
    # Only this run's known file and empty directory; no recursive deletion.
    $png = Join-Path $outputDir 'window.png'
    if ([IO.File]::Exists($png)) { Remove-Item -LiteralPath $png }
    Remove-Item -LiteralPath $outputDir
}
if ($failed.Count) {
    Write-Output ("FAIL test_render_all_xaml.ps1: {0} loaded, {1} failed" -f $passed, $failed.Count)
    $failed | ForEach-Object { Write-Output "  $_" }
    exit 1
}
Write-Output ("PASS test_render_all_xaml.ps1: all {0} tool XAML files loaded and rendered (light)" -f $passed)
exit 0
