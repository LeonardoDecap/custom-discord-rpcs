Option Explicit
Dim fs, sh, root, pyw, app, quote, command
Set fs = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fs.GetParentFolderName(WScript.ScriptFullName)
pyw = fs.BuildPath(root, ".venv\Scripts\pythonw.exe")
app = fs.BuildPath(root, "files\app.py")
If Not fs.FileExists(pyw) Then
  MsgBox "Run Setup.bat first to create the local environment.", 48, "Custom Discord RPCs"
  WScript.Quit 1
End If
If Not fs.FileExists(app) Then
  MsgBox "files\app.py is missing. Restore the app files and run Setup.bat.", 48, "Custom Discord RPCs"
  WScript.Quit 1
End If
quote = Chr(34)
command = quote & pyw & quote & " " & quote & app & quote
If WScript.Arguments.Count > 0 Then
  Dim i
  For i = 0 To WScript.Arguments.Count - 1
    command = command & " " & WScript.Arguments(i)
  Next
End If
sh.CurrentDirectory = root
sh.Run command, 1, False
