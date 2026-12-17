@echo off
setlocal
title Bainona-EG - Sync to Server

echo.
echo  ================================================
echo   Bainona-EG - Sync to Office Server
echo  ================================================
echo.
echo  Pushes your local extension to the office server
echo  so colleagues get the update.
echo.
echo  IMPORTANT: close Revit first. While it is open it
echo  can lock the bundled family .rfa files and make the
echo  sync fail halfway.
echo.
pause

rem SOURCE self-locates from this script's own folder, so it works on
rem any machine / username. %~dp0 ends with a backslash.
set "SOURCE=%~dp0Bainona-EG.extension"

rem SERVER_ROOT comes from the BAINONA_SERVER_ROOT environment variable, so
rem the office server path is not stored in the repository. Set it once with
rem     setx BAINONA_SERVER_ROOT "\\server\share\Extensions"
rem Use the UNC path, not a mapped drive letter: a mapped drive often shows
rem as disconnected to a freshly launched cmd window, which made the old
rem check fail with "cannot reach the server" even when the share was fine.
rem SERVER_ROOT must already exist; robocopy creates the
rem Bainona-EG.extension leaf itself.
set "SERVER_ROOT=%BAINONA_SERVER_ROOT%"
if not defined SERVER_ROOT set /p "SERVER_ROOT=Office server folder (UNC path): "
if not defined SERVER_ROOT goto :no_server
set "TARGET=%SERVER_ROOT%\Bainona-EG.extension"

rem SAFETY GUARDS (goto-based, so no parentheses-in-echo parsing traps):
rem source must exist AND contain Bainona.tab, or /MIR could purge the
rem server to match an empty folder.
if not exist "%SOURCE%\" goto :no_source
if not exist "%SOURCE%\Bainona.tab\" goto :bad_source
if not exist "%SERVER_ROOT%\" goto :no_server
rem The target must be a new folder or an existing Bainona copy, so a wrong
rem server path cannot mirror over some other folder.
if exist "%TARGET%\" if not exist "%TARGET%\Bainona.tab\" goto :bad_target

rem BRANCH GUARD: /MIR copies whatever this checkout holds right now. The
rem server is for confirmed work only, so warn when the checkout is not on
rem main or the extension folder has uncommitted or untracked changes.
set "BRANCH="
set "DIRTY="
for /f "delims=" %%B in ('git -C "%~dp0." rev-parse --abbrev-ref HEAD 2^>nul') do set "BRANCH=%%B"
for /f "delims=" %%D in ('git -C "%~dp0." status --porcelain -- Bainona-EG.extension 2^>nul') do set "DIRTY=1"
if not defined BRANCH goto :no_git
if /i not "%BRANCH%"=="main" goto :branch_warn
if defined DIRTY goto :branch_warn
goto :branch_ok

:no_git
echo  [WARNING] Could not read the git branch - check by hand that this
echo  checkout is on an up-to-date main before going on.
echo.
pause
goto :branch_ok

:branch_warn
echo.
echo  [WARNING] This checkout is on branch "%BRANCH%".
if defined DIRTY echo  The extension folder also has uncommitted or untracked changes.
echo  The server should only get confirmed work from main. Run
echo  "git switch main" and "git pull" first, unless you mean it.
echo.
choice /c YN /n /m "  Sync this checkout anyway? [Y/N] "
if errorlevel 2 goto :cancelled

:branch_ok
echo.
echo  About to MIRROR (files on the server that are not here get deleted):
echo    FROM  "%SOURCE%"
echo    TO    "%TARGET%"
echo.
set "CONFIRM="
set /p "CONFIRM=Type Y and press Enter to continue: "
if /i not "%CONFIRM%"=="Y" goto :cancelled
echo.
echo  Syncing...
echo.

rem /MIR mirror, short retries so a locked file fails fast with a clear
rem message instead of hanging, skip OS junk files.
robocopy "%SOURCE%" "%TARGET%" /MIR /NP /R:2 /W:3 /XF Thumbs.db desktop.ini
set "RC=%ERRORLEVEL%"

rem robocopy exit codes: 0-7 = success, 8 or higher = a real failure.
if %RC% GEQ 8 goto :failed

rem VERIFY: a list-only pass with the same options must find nothing left
rem to copy or delete. Catches a copy that skipped files (a server copy that
rem had Data Link's button but not its lib\bainona modules broke the tool).
echo.
echo  Verifying the server copy...
robocopy "%SOURCE%" "%TARGET%" /MIR /L /NJH /NJS /NDL /NP /R:0 /W:0 /XF Thumbs.db desktop.ini
set "VC=%ERRORLEVEL%"
if %VC% NEQ 0 goto :not_verified

echo.
echo  ================================================
echo   Sync complete.   robocopy code %RC%
echo  ================================================
echo.
echo  Tell colleagues to CLOSE AND REOPEN Revit.
echo.
echo  A pyRevit Reload is NOT always enough. Shared modules
echo  under lib\ are cached by IronPython for the whole Revit
echo  session, so a Reload keeps running the OLD copy of them.
echo  A tool importing a new helper from a stale cached module
echo  fails with ImportError. A full restart is the only
echo  instruction that is always correct.
echo.
pause
goto :end

:no_source
echo.
echo  [ERROR] Source folder not found next to this script:
echo    "%SOURCE%"
echo  Run this .bat from inside your Bainona-EG repo.
echo.
pause
goto :end

:bad_source
echo.
echo  [ERROR] Source looks empty or invalid - no Bainona.tab:
echo    "%SOURCE%"
echo  Aborting so /MIR cannot wipe the server.
echo.
pause
goto :end

:no_server
echo.
echo  [ERROR] Cannot reach the server share:
echo    "%SERVER_ROOT%"
echo  Check your network / VPN, and that you can open that
echo  path in File Explorer, then try again.
echo.
pause
goto :end

:bad_target
echo.
echo  [ERROR] The target exists but is not a Bainona copy - no Bainona.tab:
echo    "%TARGET%"
echo  Check BAINONA_SERVER_ROOT. Aborting so /MIR cannot overwrite it.
echo.
pause
goto :end

:cancelled
echo.
echo  Cancelled. Nothing was copied.
echo.
pause
goto :end

:failed
echo.
echo  ================================================
echo   [ERROR] Sync FAILED.   robocopy code %RC%
echo  ================================================
echo.
echo  Most common cause: Revit was open and locked a bundled
echo  family .rfa file. Close Revit and run this again.
echo  The server may be only partially updated.
echo.
pause
goto :end

:not_verified
echo.
echo  ================================================
echo   [ERROR] Server copy does NOT match.   code %VC%
echo  ================================================
echo.
echo  The files listed above are still different on the
echo  server. Colleagues may get tools without the shared
echo  lib\ modules they need. Close Revit and run this again.
echo.
pause
goto :end

:cancelled
echo.
echo  Cancelled. Nothing was copied.
echo.
pause
goto :end

:end
endlocal
