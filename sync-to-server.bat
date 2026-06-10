@echo off
title Bainona-EG - Sync to Server

echo.
echo  ================================================
echo   Bainona-EG - Sync to Office Server
echo  ================================================
echo.
echo  This will push your local extension to the
echo  office server so colleagues get the update.
echo.
pause

:: --------------------------------------------------------
:: SOURCE self-locates from this script's own folder, so it
:: works on any machine / username. %~dp0 ends with a backslash.
:: --------------------------------------------------------
set "SOURCE=%~dp0Bainona-EG.extension"
set "TARGET=W:\0000-BIM\06-Extension\Bainona-EG.extension"

:: --------------------------------------------------------
:: SAFETY GUARD: never let /MIR run against a bad source.
:: SOURCE must exist AND contain Bainona.tab (the real extension),
:: otherwise /MIR would PURGE the server to match an empty/wrong folder.
:: --------------------------------------------------------
if not exist "%SOURCE%\" (
    echo.
    echo  [ERROR] Source folder not found next to this script:
    echo.
    echo    %SOURCE%
    echo.
    echo  Run this .bat from inside your Bainona-EG repo.
    echo.
    pause
    exit /b 1
)

if not exist "%SOURCE%\Bainona.tab\" (
    echo.
    echo  [ERROR] Source looks empty or invalid (no Bainona.tab):
    echo.
    echo    %SOURCE%
    echo.
    echo  Aborting so /MIR cannot wipe the server.
    echo.
    pause
    exit /b 1
)

if not exist "%TARGET%" (
    echo.
    echo  [ERROR] Cannot reach the server. Check your
    echo  network connection and try again.
    echo.
    pause
    exit /b 1
)

robocopy "%SOURCE%" "%TARGET%" /MIR /Z /NP /R:3 /W:5
set "RC=%ERRORLEVEL%"

:: robocopy exit codes: 0-7 = success (files copied / nothing to do),
:: 8 or higher = at least one genuine failure.
if %RC% GEQ 8 (
    echo.
    echo  ================================================
    echo   [ERROR] Sync FAILED  (robocopy code %RC%)
    echo  ================================================
    echo.
    echo  The server may be only partially updated.
    echo  Check your connection and run this again.
    echo.
    pause
    exit /b 1
)

echo.
echo  ================================================
echo   Sync complete!   (robocopy code %RC%)
echo  ================================================
echo.
echo  Tell colleagues to reload PyRevit to get updates.
echo.
pause
