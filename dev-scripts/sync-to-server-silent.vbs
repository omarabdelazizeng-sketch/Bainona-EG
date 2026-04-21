' Launches sync-to-server.bat silently (no CMD window)
' Add this to Windows startup to auto-sync on login.

Dim shell
Set shell = CreateObject("WScript.Shell")
shell.Run Chr(34) & Replace(WScript.ScriptFullName, "sync-to-server-silent.vbs", "sync-to-server.bat") & Chr(34), 0, False
Set shell = Nothing
