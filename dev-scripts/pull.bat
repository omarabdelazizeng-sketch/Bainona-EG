@echo off
setlocal enabledelayedexpansion
title Bainona-EG -- Pull Latest

echo.
echo  ================================================
echo   Bainona-EG -- Pull Latest
echo  ================================================
echo  Gets the latest version from GitHub and
echo  pushes it to the office server.
echo.
echo  Use this when:
echo    - You worked on another machine
echo    - A collaborator pushed changes
echo    - You want to force-sync the server with GitHub
echo.
pause

:: --------------------------------------------------------
:: Find Git
:: --------------------------------------------------------
set "GIT_CMD="

where git >nul 2>&1
if %ERRORLEVEL% EQU 0 ( set "GIT_CMD=git" & goto :found_git )

for %%P in (
    "C:\Program Files\Git\cmd\git.exe"
    "C:\Program Files\Git\bin\git.exe"
    "C:\Program Files (x86)\Git\cmd\git.exe"
    "%LOCALAPPDATA%\Programs\Git\cmd\git.exe"
) do (
    if exist %%P ( set "GIT_CMD=%%~P" & goto :found_git )
)

echo  [ERROR] Git not found. Install Git from https://git-scm.com
echo.
pause & exit /b 1

:found_git

:: --------------------------------------------------------
:: Step 1 -- Git pull
:: --------------------------------------------------------
echo.
echo  [1/2] Pulling latest from GitHub...
echo.

cd /d "C:\Users\Nagy\Dev\Bainona-EG"

"%GIT_CMD%" pull origin main

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Git pull failed.
    echo  Check your internet connection and try again.
    echo.
    pause & exit /b 1
)

echo.
echo  [OK] Local files are up to date.

:: --------------------------------------------------------
:: Step 2 -- Sync to server
:: --------------------------------------------------------
echo.
echo  Checking server connection...

set "SOURCE=C:\Users\Nagy\Dev\Bainona-EG\Bainona-EG.extension"
set "DEST=W:\0000-BIM\06-Extension\Bainona-EG.extension"

if not exist "W:\0000-BIM\06-Extension" (
    echo.
    echo  [WARNING] Server (W:) is not reachable.
    echo  Local files were updated -- server sync skipped.
    echo  Connect to the office network and run this script
    echo  again to also update the server.
    echo.
    goto :done
)

echo.
echo  [2/2] Syncing pulled changes to office server...
echo.

robocopy "%SOURCE%" "%DEST%" /MIR /NP /NDL /NJH /NJS ^
    /XD .git __pycache__ ^
    /XF *.pyc

if %ERRORLEVEL% GEQ 8 (
    echo.
    echo  [ERROR] Server sync failed. Check W: drive access.
    pause & exit /b 1
)

echo  [OK] Server updated.

:: --------------------------------------------------------
:: Done
:: --------------------------------------------------------
:done
echo.
echo  ================================================
echo   Done!
echo  ================================================
echo.
echo  Your local files and server are now in sync
echo  with the latest version on GitHub.
echo.
pause
