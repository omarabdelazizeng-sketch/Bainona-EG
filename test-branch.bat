@echo off
setlocal enabledelayedexpansion
title Bainona-EG - Try a Branch

rem Switches the pyRevit-installed copy of the extension to a given git branch
rem so a fix can be tested BEFORE it goes near main.
rem
rem   test-branch.bat <branch>    switch to that branch
rem   test-branch.bat main        go back to normal
rem
rem install-extension.bat installs via "pyrevit extend", which git-clones this
rem repo into pyRevit's Extensions folder -- so that copy is a normal git
rem checkout and can simply change branch. main is never touched.

set "BRANCH=%~1"

echo.
echo  ================================================
echo   Bainona-EG - Try a Branch
echo  ================================================
echo.

where git >nul 2>&1
if %ERRORLEVEL% NEQ 0 goto :no_git

rem ---------------------------------------------------------------
rem Locate the clone pyRevit installed.
rem ---------------------------------------------------------------
set "CLONE="
for %%P in (
    "%APPDATA%\pyRevit\Extensions\Bainona-EG.extension"
    "%APPDATA%\pyRevit\Extensions\Bainona-EG"
    "%APPDATA%\pyRevit-Master\Extensions\Bainona-EG.extension"
    "%APPDATA%\pyRevit-Master\Extensions\Bainona-EG"
    "%LOCALAPPDATA%\pyRevit\Extensions\Bainona-EG.extension"
    "%LOCALAPPDATA%\pyRevit\Extensions\Bainona-EG"
) do (
    if exist "%%~P\.git" (
        set "CLONE=%%~P"
        goto :found
    )
)
goto :no_clone

:found
echo  Extension clone:
echo    %CLONE%
echo.

pushd "%CLONE%"

for /f "delims=" %%B in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set "CURRENT=%%B"
echo  Currently on:  !CURRENT!
echo.

if "%BRANCH%"=="" goto :usage

rem ---------------------------------------------------------------
rem Refuse to clobber uncommitted edits in that clone.
rem ---------------------------------------------------------------
for /f "delims=" %%S in ('git status --porcelain 2^>nul') do goto :dirty

echo  Fetching...
git fetch origin --prune
if %ERRORLEVEL% NEQ 0 goto :fetch_failed

echo.
echo  Switching to  %BRANCH% ...
git checkout %BRANCH%
if %ERRORLEVEL% NEQ 0 goto :checkout_failed

git pull --ff-only origin %BRANCH%

echo.
for /f "delims=" %%B in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set "NOW=%%B"
echo  ================================================
echo   Now on:  !NOW!
echo  ================================================
echo.
echo  Next: pyRevit tab  -^>  Reload
echo.
echo  If anything under lib\ changed, close Revit completely and
echo  reopen instead. IronPython caches shared modules for the whole
echo  Revit session, so a Reload keeps running the old copy.
echo.
echo  To go back to normal:   test-branch.bat main
echo.
popd
pause
goto :end

:usage
echo  Usage:
echo     test-branch.bat ^<branch^>     switch to a branch to test it
echo     test-branch.bat main          go back to normal
echo.
echo  Branches on the remote:
git branch -r --format="   %%(refname:short)"
echo.
popd
pause
goto :end

:dirty
echo  [ERROR] That clone has uncommitted changes:
echo.
git status --short
echo.
echo  Switching branches would lose them. Sort them out first,
echo  or run:   git -C "%CLONE%" checkout -- .
echo.
popd
pause
goto :end

:fetch_failed
echo.
echo  [ERROR] Could not fetch from GitHub. Check your connection.
echo.
popd
pause
goto :end

:checkout_failed
echo.
echo  [ERROR] No such branch: %BRANCH%
echo.
echo  Branches on the remote:
git branch -r --format="   %%(refname:short)"
echo.
popd
pause
goto :end

:no_git
echo  [ERROR] git is not on PATH.
echo.
echo  Install Git for Windows, or open "Git Bash" and run:
echo     git -C "%%APPDATA%%\pyRevit\Extensions\Bainona-EG.extension" checkout ^<branch^>
echo.
pause
goto :end

:no_clone
echo  [ERROR] Could not find a pyRevit-installed clone of Bainona-EG.
echo.
echo  Looked under %%APPDATA%%\pyRevit\Extensions and pyRevit-Master.
echo.
echo  If you installed with install-extension-local.bat, Revit is loading
echo  the copy on the office server instead, which must not be switched
echo  to a test branch - everyone reads it. Run install-extension.bat
echo  first to point Revit at your own clone, test, then run
echo  install-extension-local.bat to go back to the server copy.
echo.
pause
goto :end

:end
endlocal
