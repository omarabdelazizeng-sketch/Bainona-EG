@echo off
setlocal enabledelayedexpansion
title Bainona-EG -- Push Update

echo.
echo  ================================================
echo   Bainona-EG -- Push Update
echo  ================================================
echo  Sends your latest changes to:
echo    1. The office server  (local teammates)
echo    2. GitHub             (remote teammates)
echo.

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
:: Check server is reachable
:: --------------------------------------------------------
set "SOURCE=C:\Users\Nagy\Dev\Bainona-EG\Bainona-EG.extension"
set "DEST=W:\0000-BIM\06-Extension\Bainona-EG.extension"

echo  Checking server connection...
if not exist "W:\0000-BIM\06-Extension" (
    echo.
    echo  [WARNING] Server (W:) is not reachable.
    echo  Skipping server sync -- GitHub push will still run.
    echo.
    set "SKIP_SERVER=1"
) else (
    set "SKIP_SERVER=0"
)

:: --------------------------------------------------------
:: Step 1 -- Sync to server
:: --------------------------------------------------------
if "%SKIP_SERVER%"=="0" (
    echo.
    echo  [1/2] Syncing to office server...
    echo.

    robocopy "%SOURCE%" "%DEST%" /MIR /NP /NDL /NJH /NJS ^
        /XD .git __pycache__ ^
        /XF *.pyc

    if %ERRORLEVEL% GEQ 8 (
        echo.
        echo  [ERROR] Server sync failed. Check W: drive access.
        echo.
        pause & exit /b 1
    )
    echo  [OK] Server updated.
) else (
    echo  [SKIP] Server sync skipped (not reachable).
)

:: --------------------------------------------------------
:: Step 2 -- Git commit + push
:: --------------------------------------------------------
echo.
echo  [2/2] Pushing to GitHub...
echo.

cd /d "C:\Users\Nagy\Dev\Bainona-EG"

:: Check if there is anything to commit
"%GIT_CMD%" diff --quiet --cached
"%GIT_CMD%" diff --quiet
if %ERRORLEVEL% EQU 0 (
    "%GIT_CMD%" status --short | findstr /r "." >nul 2>&1
    if %ERRORLEVEL% NEQ 0 (
        echo  [INFO] Nothing new to commit -- already up to date.
        echo.
        goto :push_only
    )
)

:: Ask for a commit message
echo  Enter a short description of your changes.
echo  (Press Enter to use today's date as the message)
echo.
set "DEFAULT_MSG=Update extension %DATE%"
set /p "COMMIT_MSG=  Message: "
if "%COMMIT_MSG%"=="" set "COMMIT_MSG=%DEFAULT_MSG%"

echo.
"%GIT_CMD%" add Bainona-EG.extension\ extensions.json install-extension.bat install-extension-local.bat sharing-guide.html docs\ 2>nul
"%GIT_CMD%" commit -m "%COMMIT_MSG%"

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Git commit failed.
    pause & exit /b 1
)

:push_only
"%GIT_CMD%" push origin main

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  [ERROR] Git push failed. Check your internet connection.
    pause & exit /b 1
)

:: --------------------------------------------------------
:: Done
:: --------------------------------------------------------
echo.
echo  ================================================
echo   Done!
echo  ================================================
if "%SKIP_SERVER%"=="0" (
    echo   Server    : updated (local teammates ready)
) else (
    echo   Server    : skipped (not reachable)
)
echo   GitHub    : pushed (remote teammates ready)
echo.
echo  Teammates get the update on their next Revit open.
echo.
pause
