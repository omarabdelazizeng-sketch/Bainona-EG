<#
.SYNOPSIS
  Render every tracked tool XAML in light mode using render_xaml.ps1 itself.
.DESCRIPTION
  Excludes only OAStyles.xaml and lib/themes. Each render uses a fresh STA
  Windows PowerShell process so a parse failure cannot stop the remaining files.
  A few of them run at the same time (one per processor, at most 6).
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
$results = @()   # one per file: '' when it rendered, else what went wrong
$atOnce = [Math]::Max(1, [Math]::Min(6, [Environment]::ProcessorCount))
$timeLimit = 180000   # ms for one window, from its start; a hung render is a failure, not an endless wait
$running = New-Object System.Collections.ArrayList

function Stop-Render($process) {
    # It can end by itself just before Kill, which then throws.
    try { $process.Kill() } catch { Write-Verbose 'It ended just now.' }
    $process.WaitForExit()
}

function Complete-Render($job) {
    # Waits for one render and returns its result. Its output is read while it runs, so a full pipe cannot block it.
    $left = $timeLimit - ((Get-Date) - $job.Process.StartTime).TotalMilliseconds
    $ended = $job.Process.WaitForExit([int][Math]::Max(0, $left))
    if (-not $ended) { Stop-Render $job.Process }
    elseif (($job.Process.ExitTime - $job.Process.StartTime).TotalMilliseconds -gt $timeLimit) { $ended = $false }
    $output = ($job.Out.Result + $job.Err.Result).Trim()
    $code = if ($ended) { $job.Process.ExitCode } else { 'timed out' }
    $job.Process.Dispose()
    $drawn = [IO.File]::Exists($job.Png)
    if ($drawn) { Remove-Item -LiteralPath $job.Png }
    if ($code -ne 0 -or -not $drawn) { '{0} (exit {1}): {2}' -f $job.File, $code, $output } else { '' }
}

try {
    $number = 0
    foreach ($file in $files) {
        $number++
        $png = Join-Path $outputDir "window$number.png"
        $xamlPath = (Join-Path $repo $file).Replace("'", "''")
        $escapedPng = $png.Replace("'", "''")
        $command = @"
`$ErrorActionPreference = 'Stop'; `$ProgressPreference = 'SilentlyContinue'
`$tokens = `$null; `$parseErrors = `$null
`$ast = [System.Management.Automation.Language.Parser]::ParseFile('$renderer', [ref]`$tokens, [ref]`$parseErrors)
if (`$parseErrors.Count) { `$parseErrors | ForEach-Object { Write-Output `$_ }; exit 1 }
& (`$ast.GetScriptBlock()) -Xaml '$xamlPath' -Theme light -Out '$escapedPng'
"@
        $info = New-Object Diagnostics.ProcessStartInfo
        $info.FileName = $powershell
        # EncodedCommand: the command has quotes and line breaks of its own.
        $info.Arguments = '-NoProfile -NonInteractive -STA -OutputFormat Text -EncodedCommand ' +
            [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardOutput = $true
        $info.RedirectStandardError = $true
        if ($running.Count -ge $atOnce) {
            # Free the first one that is ready; none ready yet: wait for the oldest.
            $next = @($running | Where-Object { $_.Process.HasExited }) + @($running) | Select-Object -First 1
            $running.Remove($next)
            $results += Complete-Render $next
        }
        $process = [Diagnostics.Process]::Start($info)
        [void]$running.Add([pscustomobject]@{
            File = $file; Png = $png; Process = $process
            Out = $process.StandardOutput.ReadToEndAsync(); Err = $process.StandardError.ReadToEndAsync()
        })
    }
    while ($running.Count) {
        $next = $running[0]
        $running.RemoveAt(0)
        $results += Complete-Render $next
    }
} finally {
    # Only what this run started and wrote; no recursive deletion.
    foreach ($job in $running) {
        if (-not $job.Process.HasExited) { Stop-Render $job.Process }
        if ([IO.File]::Exists($job.Png)) { Remove-Item -LiteralPath $job.Png }
    }
    Remove-Item -LiteralPath $outputDir
}
if ($results.Count -ne $files.Count) { throw "$($results.Count) results for $($files.Count) files" }
$failed = @($results | Where-Object { $_ })
$passed = $results.Count - $failed.Count
if ($failed.Count) {
    Write-Output ("FAIL test_render_all_xaml.ps1: {0} loaded, {1} failed" -f $passed, $failed.Count)
    $failed | ForEach-Object { Write-Output "  $_" }
    exit 1
}
Write-Output ("PASS test_render_all_xaml.ps1: all {0} tool XAML files loaded and rendered (light)" -f $passed)
exit 0
