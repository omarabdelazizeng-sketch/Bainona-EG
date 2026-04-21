@echo off
:: =============================================================================
:: Bainona-EG -- Live Sync to Network Drive
:: Mirrors Bainona-EG.extension from local dev folder to W:\0000-BIM\06-Extension
:: Runs continuously in the background, re-syncs whenever files change.
:: =============================================================================

set SOURCE=C:\Users\Nagy\Dev\Bainona-EG\Bainona-EG.extension
set DEST=W:\0000-BIM\06-Extension\Bainona-EG.extension
set LOG=%~dp0sync-log.txt

echo.
echo  [Bainona-EG Sync] Starting live sync...
echo  Source : %SOURCE%
echo  Dest   : %DEST%
echo  Log    : %LOG%
echo.
echo  Watching for changes. Keep this window open.
echo  Press Ctrl+C to stop.
echo.

:: /MIR   -- mirror (copies new, updates changed, deletes removed files)
:: /MON:1 -- re-run when 1 or more changes are detected
:: /MOT:1 -- also re-run every 1 minute regardless (catches git pull updates)
:: /XD    -- exclude .git and __pycache__ folders
:: /XF    -- exclude .pyc compiled files
:: /NP    -- no progress percentage (cleaner output)
:: /NDL   -- no directory listing
:: /LOG+  -- append to log file

robocopy "%SOURCE%" "%DEST%" /MIR /MON:1 /MOT:1 ^
    /XD .git __pycache__ .git ^
    /XF *.pyc ^
    /NP /NDL ^
    /LOG+:"%LOG%"
