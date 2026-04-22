@echo off
setlocal enabledelayedexpansion
title Bainona-EG Extension Installer

echo.
echo  ================================================
echo   Bainona-EG PyRevit Extension Installer
echo  ================================================
echo.
echo  This will install the Bainona-EG extension and
echo  enable automatic updates whenever Revit opens.
echo.
pause

:: --------------------------------------------------------
:: Find the PyRevit CLI (pyrevit.exe)
:: PyRevit is often installed but NOT added to PATH,
:: so we check all known install locations.
:: --------------------------------------------------------
set "PYREVIT_CLI="

:: 1. Check if it's already in PATH
where pyrevit >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    set "PYREVIT_CLI=pyrevit"
    goto :found_cli
)

:: 2. Check common per-user install locations
for %%P in (
    "%APPDATA%\pyRevit\bin\pyrevit.exe"
    "%APPDATA%\pyRevit-Master\bin\pyrevit.exe"
    "%LOCALAPPDATA%\pyRevit\bin\pyrevit.exe"
    "%LOCALAPPDATA%\Programs\pyRevit\bin\pyrevit.exe"
) do (
    if exist %%P (
        set "PYREVIT_CLI=%%~P"
        goto :found_cli
    )
)

:: 3. Check common machine-wide install locations
for %%P in (
    "C:\pyRevit\bin\pyrevit.exe"
    "C:\Program Files\pyRevit\bin\pyrevit.exe"
    "C:\Program Files (x86)\pyRevit\bin\pyrevit.exe"
) do (
    if exist %%P (
        set "PYREVIT_CLI=%%~P"
        goto :found_cli
    )
)

:: Not found anywhere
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
echo.
echo  [OK] Found PyRevit CLI at:
echo       %PYREVIT_CLI%
echo.

:: --------------------------------------------------------
:: Install the extension from GitHub
:: --------------------------------------------------------
echo  Installing Bainona-EG extension...
echo.

"%PYREVIT_CLI%" extend https://raw.githubusercontent.com/omarabdelazizeng-sketch/Bainona-EG/main/extensions.json

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Installation failed.
    echo.
    echo  Common causes:
    echo    - No internet connection
    echo    - Extension was already installed (that is fine,
    echo      just run Revit and it will load automatically)
    echo.
    echo  If the problem persists, contact Omar Abdelaziz.
    echo.
    pause
    exit /b 1
)

:: --------------------------------------------------------
:: Enable automatic updates on Revit startup
:: --------------------------------------------------------
echo.
echo  Enabling automatic updates...

"%PYREVIT_CLI%" configs auto_update enable >nul 2>&1

echo.
echo  ================================================
echo   Installation complete!
echo  ================================================
echo.
echo  Next steps:
echo    1. Close and reopen Revit
echo    2. Look for the "Bainona" tab in the ribbon
echo.
echo  Updates are now automatic -- every time you open
echo  Revit, the extension will update itself silently.
echo.
pause
