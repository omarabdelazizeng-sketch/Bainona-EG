@echo off
setlocal DisableDelayedExpansion
title Bainona-EG Extension Installer (Local Network)

echo.
echo  ================================================
echo   Bainona-EG PyRevit Extension Installer
echo   (Local Network Version)
echo  ================================================
echo.
echo  This will connect PyRevit to the Bainona-EG
echo  extension on the office server.
echo.
echo  You must be connected to the office network
echo  (or VPN) for this to work.
echo.
pause

:: --------------------------------------------------------
:: Verify the server folder is reachable
:: --------------------------------------------------------
:: The office server folder comes from BAINONA_SERVER_ROOT, or is typed in
:: when asked, so the server path is not stored in the repository.
set "EXTENSION_DIR=%BAINONA_SERVER_ROOT%"
if not defined EXTENSION_DIR set /p "EXTENSION_DIR=Office server folder (ask Omar for the path): "
if not defined EXTENSION_DIR set "EXTENSION_DIR=(not set)"
set "EXTENSION_FOLDER=%EXTENSION_DIR%\Bainona-EG.extension"

if not exist "%EXTENSION_DIR%" (
    echo.
    echo  [ERROR] Cannot reach the server folder:
    echo.
    echo    "%EXTENSION_DIR%"
    echo.
    echo  Make sure:
    echo    - You are connected to the office network or VPN
    echo    - The server folder path is right
    echo.
    echo  If you are working remotely without VPN, use
    echo  the other installer:  install-extension.bat
    echo.
    pause
    exit /b 1
)

if not exist "%EXTENSION_FOLDER%" (
    echo.
    echo  [ERROR] Extension folder not found on the server:
    echo.
    echo    "%EXTENSION_FOLDER%"
    echo.
    echo  Contact Omar Abdelaziz to check the server setup.
    echo.
    pause
    exit /b 1
)

echo.
echo  [OK] Server is reachable.
echo.

:: --------------------------------------------------------
:: Find the PyRevit CLI (pyrevit.exe)
:: --------------------------------------------------------
set "PYREVIT_CLI="

where pyrevit >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    set "PYREVIT_CLI=pyrevit"
    goto :found_cli
)

for %%P in (
    "%APPDATA%\pyRevit\bin\pyrevit.exe"
    "%APPDATA%\pyRevit-Master\bin\pyrevit.exe"
    "%LOCALAPPDATA%\pyRevit\bin\pyrevit.exe"
    "%LOCALAPPDATA%\Programs\pyRevit\bin\pyrevit.exe"
    "C:\pyRevit\bin\pyrevit.exe"
    "C:\Program Files\pyRevit\bin\pyrevit.exe"
    "C:\Program Files (x86)\pyRevit\bin\pyrevit.exe"
) do (
    if exist %%P (
        set "PYREVIT_CLI=%%~P"
        goto :found_cli
    )
)

echo.
echo  [ERROR] PyRevit does not appear to be installed.
echo.
echo  Please install PyRevit first, then run this
echo  installer again:
echo.
echo    https://github.com/pyrevitlabs/pyRevit/releases
echo.
pause
exit /b 1

:found_cli
echo  [OK] Found PyRevit CLI at:
echo       %PYREVIT_CLI%
echo.

:: --------------------------------------------------------
:: Register the server folder as a PyRevit extension path
:: --------------------------------------------------------
echo  Connecting to server extension folder...
echo.

"%PYREVIT_CLI%" extensions paths add "%EXTENSION_DIR%"

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Could not register the extension path.
    echo  Contact Omar Abdelaziz for help.
    echo.
    pause
    exit /b 1
)

:: Remember the server folder for update-plugin.bat and the next run.
setx BAINONA_SERVER_ROOT "%EXTENSION_DIR%" >nul
if errorlevel 1 echo  [WARN] Could not save BAINONA_SERVER_ROOT. update-plugin.bat will not show the server copy.

echo.
echo  ================================================
echo   Installation complete!
echo  ================================================
echo.
echo  Next steps:
echo    1. Close and reopen Revit
echo    2. Look for the "Bainona" tab in the ribbon
echo.
echo  Updates are automatic -- whenever Omar saves a
echo  change on the server, you will see it the next
echo  time you restart Revit. No action needed from you.
echo.
echo  IMPORTANT: You must be on the office network
echo  (or VPN) each time you open Revit for the
echo  extension to load.
echo.
pause
