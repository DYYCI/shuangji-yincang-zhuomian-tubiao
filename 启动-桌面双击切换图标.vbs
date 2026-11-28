' DesktopIconToggle guardian: keeps DesktopIconToggle.py alive, hidden, no console.
' ASCII-only on purpose, so the file can be saved as UTF-8 without breaking wscript.
Option Explicit

Dim fso, sh, here, py, script, stopFlag, guardLog, n
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

' Use the folder passed by the launcher, or this script's own folder.
If WScript.Arguments.Count > 0 Then
  here = WScript.Arguments(0)
Else
  here = fso.GetParentFolderName(WScript.ScriptFullName)
End If
If Right(here, 1) = "\" Then here = Left(here, Len(here) - 1)

script = here & "\DesktopIconToggle.py"
stopFlag = here & "\stop.flag"
guardLog = here & "\guardian.log"

' Optional: set DESKTOP_ICON_TOGGLE_PY to an absolute path of pythonw.exe.
py = sh.ExpandEnvironmentStrings("%DESKTOP_ICON_TOGGLE_PY%")
If py = "%DESKTOP_ICON_TOGGLE_PY%" Or py = "" Then py = "pythonw.exe"

Sub G(msg)
  On Error Resume Next
  Dim f
  Set f = fso.OpenTextFile(guardLog, 8, True)
  f.WriteLine(Now() & "  " & msg)
  f.Close
End Sub

sh.CurrentDirectory = here
If fso.FileExists(stopFlag) Then fso.DeleteFile stopFlag

G "guardian started. py=" & py
n = 0

Do While True
  If fso.FileExists(stopFlag) Then
    G "stop.flag found, guardian quits"
    WScript.Quit
  End If
  n = n + 1
  G "launch #" & n & ": " & py
  ' 0 = hidden window, True = wait for the process to exit, then restart it
  sh.Run """" & py & """ """ & script & """", 0, True
  G "pythonw exited (launch #" & n & ")"
  WScript.Sleep 5000
Loop
