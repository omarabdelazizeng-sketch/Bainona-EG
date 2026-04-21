@echo off
title Bainona-EG Extension Installer

echo.
echo  ================================================
echo   Bainona-EG PyRevit Extension Installer
echo  ================================================
echo.
echo  This will install the Bainona-EG extension
echo  into your PyRevit setup.
echo.
pause

:: Check if pyrevit CLI is available
where pyrevit >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] PyRevit CLI not found.
    echo.
    echo  Make sure PyRevit is installed and its CLI
    echo  is available in your PATH.
    echo.
    echo  Download PyRevit from:
    echo  https://github.com/pyrevitlabs/pyRevit/releases
    echo.
    pause
    exit /b 1
)

echo  Installing extension...
echo.

pyrevit extend https://raw.githubusercontent.com/omarabdelazizeng-sketch/Bainona-EG/main/extensions.json

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Installation failed.
    echo  Check your internet connection and try again.
    echo.
    pause
    exit /b 1
)

echo.
echo  ================================================
echo   Done! Restart Revit to load the extension.
echo  ================================================
echo.
pause
