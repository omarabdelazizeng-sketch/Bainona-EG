<#
.SYNOPSIS
  Run a tool window's real IronPython code outside Revit and click it.

.DESCRIPTION
  Hosts pyRevit's own IronPython 2.7.12 in this process, so XAML binding, checkbox
  clicks, Shift-click and Space behave as they do in Revit. Input is fed to WPF inside
  this process: your mouse and keyboard are not touched. Needs pyRevit on this PC, so
  CI does not run it.

.EXAMPLE
  powershell -NoProfile -STA -File dev-scripts/wpf_clicks/run.ps1 -Test dev-scripts/wpf_clicks/family_purge.py
#>
param([Parameter(Mandatory = $true)][string]$Test,
      [string]$Repo = '',      # another checkout, to compare with; this one if left out
      [string]$Engine = "$env:APPDATA\pyRevit-Master\bin\netfx\engines\IPY2712PR")
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Engine)) { Write-Output 'SKIPPED: pyRevit IronPython engine not found'; exit 0 }
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml, System.IO.Compression.FileSystem
foreach ($n in 'Microsoft.Scripting', 'Microsoft.Dynamic', 'IronPython', 'IronPython.Modules', 'IronPython.Wpf') {
    [void][Reflection.Assembly]::LoadFrom("$Engine\pyRevitLabs.$n.dll")
}
# The standard library ships as a zip inside pyRevitLoader.dll.
$lib = Join-Path $env:TEMP 'bainona_ipy2712_lib'
if (-not (Test-Path "$lib\os.py")) {
    $loader = [Reflection.Assembly]::LoadFrom("$Engine\pyRevitLoader.dll")
    $zip = "$lib.zip"
    $in = $loader.GetManifestResourceStream('pyRevitLoader.python_2712pr_lib.zip')
    $out = [IO.File]::Create($zip); $in.CopyTo($out); $out.Close(); $in.Close()
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $lib)
    Remove-Item $zip
}
if (-not $Repo) { $Repo = Join-Path $PSScriptRoot '..\..' }
$repo = (Resolve-Path $Repo).Path
$opts = New-Object 'System.Collections.Generic.Dictionary[string,object]'
$opts['FullFrames'] = $true
$py = [IronPython.Hosting.Python]::CreateEngine($opts)
$paths = $py.GetSearchPaths()
foreach ($p in $lib, "$PSScriptRoot", "$PSScriptRoot\stubs", "$repo\Bainona-EG.extension\lib") { $paths.Add($p) }
$py.SetSearchPaths($paths)
$out = New-Object IO.MemoryStream
$writer = New-Object IO.StreamWriter($out, (New-Object Text.UTF8Encoding($false)))
$py.Runtime.IO.SetOutput($out, $writer); $py.Runtime.IO.SetErrorOutput($out, $writer)
# Modules written in C# (_wpf) must be registered by hand, as pyRevit's own engine does.
$context = [Microsoft.Scripting.Hosting.Providers.HostingHelpers]::GetLanguageContext($py)
$flags = [Reflection.BindingFlags]'Instance,NonPublic,Public'
$table = $context.GetType().GetProperty('BuiltinModules', $flags).GetValue($context, $null)
foreach ($n in 'IronPython.Modules', 'IronPython.Wpf') {
    $asm = [Reflection.Assembly]::LoadFrom("$Engine\pyRevitLabs.$n.dll")
    foreach ($attr in $asm.GetCustomAttributes($false)) {
        if ($attr.GetType().Name -eq 'PythonModuleAttribute') { $table[$attr.Name] = $attr.Type }
    }
}
$scope = $py.CreateScope()
$scope.SetVariable('REPO', $repo)
$scope.SetVariable('TEST', (Resolve-Path $Test).Path)
[void]$py.Execute(@'
import traceback
FAILED = 0
try:
    execfile(TEST, globals())
except Exception:
    print(traceback.format_exc())
    FAILED = 1
'@, $scope)
$code = [int]($scope.GetVariable('FAILED') -ne 0)
$writer.Flush()
[Text.Encoding]::UTF8.GetString($out.ToArray())
exit $code
