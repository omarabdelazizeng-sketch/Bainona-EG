@echo off
setlocal enabledelayedexpansion
title Bainona-EG - Update Plugin

rem ---------------------------------------------------------------------------
rem One double-click: pull the latest code from GitHub into THIS repo, then show
rem every copy of the extension pyRevit could possibly load, with its version.
rem
rem Exists because "I pulled and restarted Revit but it still says the old
rem version" is not answerable from GitHub Desktop. pyRevit can have more than
rem one extension path registered -- a local clone AND the office server copy
rem from install-extension-local.bat -- and it silently loads one of them. The
rem ribbon tooltip is a cached string and survives a full restart, so it cannot
rem tell you which. This lists them all side by side.
rem ---------------------------------------------------------------------------

echo.
echo  ================================================
echo   Bainona-EG - Update Plugin
echo  ================================================
echo.
echo  This updates your copy of the plugin from GitHub.
echo  You do not need to open GitHub Desktop.
echo.
echo  Close Revit first if it is open.
echo.
pause

set "REPO=%~dp0"
if "%REPO:~-1%"=="\" set "REPO=%REPO:~0,-1%"

if not exist "%REPO%\Bainona-EG.extension\Bainona.tab\" goto :not_repo

rem ---------------------------------------------------------------------------
rem Find git. GitHub Desktop bundles its own copy and usually does NOT put it
rem on PATH, so a plain "git" can fail on a machine that clearly has git.
rem ---------------------------------------------------------------------------
set "GIT="
where git >nul 2>&1
if %ERRORLEVEL% EQU 0 set "GIT=git"
if defined GIT goto :got_git

for /d %%D in ("%LOCALAPPDATA%\GitHubDesktop\app-*") do (
    if exist "%%D\resources\app\git\cmd\git.exe" set "GIT=%%D\resources\app\git\cmd\git.exe"
)
if defined GIT goto :got_git

for %%P in (
    "C:\Program Files\Git\cmd\git.exe"
    "C:\Program Files (x86)\Git\cmd\git.exe"
    "%LOCALAPPDATA%\Programs\Git\cmd\git.exe"
) do (
    if exist %%P set "GIT=%%~P"
)
if not defined GIT goto :no_git

:got_git
echo.
echo  Using git:  !GIT!
echo.

pushd "%REPO%"

rem ---------------------------------------------------------------------------
rem Park any uncommitted edits so nothing is lost and nothing blocks the update.
rem ---------------------------------------------------------------------------
set "STASHED=no"
for /f "delims=" %%S in ('"!GIT!" status --porcelain 2^>nul') do set "STASHED=yes"
if "!STASHED!"=="no" goto :no_stash
echo  You had unsaved edits in this folder. Parking them safely...
"!GIT!" stash push -u -m "update-plugin.bat auto-park" >nul 2>&1
echo  Parked. Get them back any time with:  git stash pop
echo.
:no_stash

echo  Downloading the latest code from GitHub...
"!GIT!" fetch origin main
if %ERRORLEVEL% NEQ 0 goto :fetch_failed

"!GIT!" checkout main >nul 2>&1

rem Fast-forward if we can. If the local branch has drifted -- which is what
rem GitHub Desktop leaves behind when it merges instead of pulling -- keep a
rem full backup branch, then force this folder to match GitHub exactly.
"!GIT!" merge --ff-only origin/main >nul 2>&1
if %ERRORLEVEL% EQU 0 goto :updated

echo.
echo  Your copy had drifted from GitHub. Saving a backup first...
for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%T"
"!GIT!" branch "backup-!STAMP!" >nul 2>&1
echo  Backup saved as branch:  backup-!STAMP!
echo  Nothing was deleted - it is all still there under that name.
echo.
"!GIT!" reset --hard origin/main >nul 2>&1
if %ERRORLEVEL% NEQ 0 goto :reset_failed

:updated
echo.
echo  ================================================
echo   Your repo folder is now up to date.
echo  ================================================
echo.

popd

rem ---------------------------------------------------------------------------
rem The part that answers "why does Revit still show the old version".
rem ---------------------------------------------------------------------------
echo.
echo  ================================================
echo   Every copy Revit could be loading
echo  ================================================
echo.
echo  Revit reads ONE of these. If the one it reads is not
echo  the first line below, that is your problem.
echo.

call :show_version "%REPO%\Bainona-EG.extension"                              "THIS REPO - the one you just updated"
call :show_version "%APPDATA%\pyRevit\Extensions\Bainona-EG.extension"        "pyRevit Extensions folder"
call :show_version "%APPDATA%\pyRevit-Master\Extensions\Bainona-EG.extension" "pyRevit-Master Extensions folder"
call :show_version "%LOCALAPPDATA%\pyRevit\Extensions\Bainona-EG.extension"   "pyRevit local Extensions folder"
if defined BAINONA_SERVER_ROOT call :show_server_version

echo.
echo  ------------------------------------------------
echo   Folders pyRevit is set to search
echo  ------------------------------------------------
echo.

set "PYREVIT_CLI="
where pyrevit >nul 2>&1
if %ERRORLEVEL% EQU 0 set "PYREVIT_CLI=pyrevit"
if defined PYREVIT_CLI goto :got_cli

for %%P in (
    "%APPDATA%\pyRevit\bin\pyrevit.exe"
    "%APPDATA%\pyRevit-Master\bin\pyrevit.exe"
    "%LOCALAPPDATA%\pyRevit\bin\pyrevit.exe"
    "%LOCALAPPDATA%\Programs\pyRevit\bin\pyrevit.exe"
    "C:\pyRevit\bin\pyrevit.exe"
    "C:\Program Files\pyRevit\bin\pyrevit.exe"
) do (
    if exist %%P set "PYREVIT_CLI=%%~P"
)
if not defined PYREVIT_CLI goto :no_cli

:got_cli
"!PYREVIT_CLI!" extensions paths
goto :wrap_up

:no_cli
echo  Could not find the pyRevit command line, so this list
echo  cannot be shown automatically.
echo.
echo  Check it by hand instead:
echo    pyRevit tab  -^>  Settings  -^>  Custom Extension Directories
echo.

:wrap_up
echo.
echo  ================================================
echo   What to do next
echo  ================================================
echo.
echo  1. Open Revit.
echo  2. pyRevit tab  -^>  Reload
echo  3. Click  Link to All Sites
echo  4. Read the FIRST TWO LINES of the output panel.
echo     They name the version and the exact file Revit ran.
echo.
echo  If that path is not the repo folder shown at the top
echo  of this window, Revit is loading a different copy.
echo  Send Omar a photo of this window and of those two lines.
echo.
pause
goto :end

rem ---------------------------------------------------------------------------
:show_version
rem Not named WHERE -- that is also a command name, and reads badly here.
set "EXTDIR=%~1"
set "LABEL=%~2"
if not exist "!EXTDIR!\" goto :sv_missing
set "VER=no VERSION.md"
if not exist "!EXTDIR!\VERSION.md" goto :sv_print
for /f "usebackq delims=" %%V in ("!EXTDIR!\VERSION.md") do (
    set "VER=%%V"
    goto :sv_print
)
:sv_print
echo    [FOUND]  version !VER!
echo             !LABEL!
echo             !EXTDIR!
echo.
goto :eof
:sv_missing
echo    [absent] !LABEL!
echo             !EXTDIR!
echo.
goto :eof

rem ---------------------------------------------------------------------------
:show_server_version
rem Same report for the office server copy. The path comes from the user's
rem BAINONA_SERVER_ROOT and may contain "!", so read it with delayed
rem expansion off instead of passing it through :show_version.
setlocal DisableDelayedExpansion
set "SRVDIR=%BAINONA_SERVER_ROOT%\Bainona-EG.extension"
if not exist "%SRVDIR%\" goto :ssv_missing
set "SRVVER=no VERSION.md"
if exist "%SRVDIR%\VERSION.md" set /p SRVVER=<"%SRVDIR%\VERSION.md"
echo    [FOUND]  version %SRVVER%
echo             OFFICE SERVER (BAINONA_SERVER_ROOT)
echo             "%SRVDIR%"
echo.
endlocal
goto :eof
:ssv_missing
echo    [absent] OFFICE SERVER (BAINONA_SERVER_ROOT)
echo             "%SRVDIR%"
echo.
endlocal
goto :eof

rem ---------------------------------------------------------------------------
:not_repo
echo.
echo  [ERROR] This script is not sitting inside your Bainona-EG repo.
echo.
echo  Expected to find this next to it:
echo    %REPO%\Bainona-EG.extension\Bainona.tab
echo.
echo  Move update-plugin.bat into the Bainona-EG folder and
echo  double-click it there.
echo.
pause
goto :end

:no_git
echo.
echo  [ERROR] Could not find git on this computer.
echo.
echo  Install GitHub Desktop or Git for Windows, then run this again:
echo    https://desktop.github.com
echo.
pause
goto :end

:fetch_failed
echo.
echo  [ERROR] Could not reach GitHub.
echo.
echo  Check your internet connection and try again.
echo  Nothing on your computer was changed.
echo.
popd
pause
goto :end

:reset_failed
echo.
echo  [ERROR] Could not update the folder.
echo.
echo  Your backup branch is safe. Send Omar a photo of this window.
echo.
popd
pause
goto :end

:end
endlocal
