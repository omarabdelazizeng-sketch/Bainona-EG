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

rem TARGET uses the UNC path, not the mapped W: drive. A mapped drive
rem often shows as disconnected to a freshly launched cmd window, which
rem made the old check fail with "cannot reach the server" even when the
rem share was fine. SERVER_ROOT must already exist; robocopy creates the
rem Bainona-EG.extension leaf itself. Edit SERVER_ROOT only if the office
rem server path changes.
set "SERVER_ROOT=\\10.10.10.100\Work\0000-BIM\06-Extension"
set "TARGET=%SERVER_ROOT%\Bainona-EG.extension"

rem SAFETY GUARDS (goto-based, so no parentheses-in-echo parsing traps):
rem source must exist AND contain Bainona.tab, or /MIR could purge the
rem server to match an empty folder.
if not exist "%SOURCE%\" goto :no_source
if not exist "%SOURCE%\Bainona.tab\" goto :bad_source
if not exist "%SERVER_ROOT%\" goto :no_server

echo.
echo  Syncing...
echo    FROM  %SOURCE%
echo    TO    %TARGET%
echo.

rem /MIR mirror, short retries so a locked file fails fast with a clear
rem message instead of hanging, skip OS junk files.
robocopy "%SOURCE%" "%TARGET%" /MIR /NP /R:2 /W:3 /XF Thumbs.db desktop.ini
set "RC=%ERRORLEVEL%"

rem robocopy exit codes: 0-7 = success, 8 or higher = a real failure.
if %RC% GEQ 8 goto :failed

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
echo    %SOURCE%
echo  Run this .bat from inside your Bainona-EG repo.
echo.
pause
goto :end

:bad_source
echo.
echo  [ERROR] Source looks empty or invalid - no Bainona.tab:
echo    %SOURCE%
echo  Aborting so /MIR cannot wipe the server.
echo.
pause
goto :end

:no_server
echo.
echo  [ERROR] Cannot reach the server share:
echo    %SERVER_ROOT%
echo  Check your network / VPN, and that you can open that
echo  path in File Explorer, then try again.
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

:end
endlocal
