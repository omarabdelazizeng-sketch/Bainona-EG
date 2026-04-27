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

set "SOURCE=C:\Users\Eng-Karim Osama\Documents\GitHub\Bainona-EG\Bainona-EG.extension"
set "TARGET=W:\0000-BIM\06-Extension\Bainona-EG.extension"

if not exist "%TARGET%" (
    echo.
    echo  [ERROR] Cannot reach the server. Check your
    echo  network connection and try again.
    echo.
    pause
    exit /b 1
)

robocopy "%SOURCE%" "%TARGET%" /MIR /Z /NP /R:3 /W:5

echo.
echo  ================================================
echo   Sync complete!
echo  ================================================
echo.
echo  Tell colleagues to reload PyRevit to get updates.
echo.
pause