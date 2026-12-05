Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = fso.BuildPath(baseDir, ".venv\Scripts\pythonw.exe")
entry = fso.BuildPath(baseDir, "desktop_app.py")

If Not fso.FileExists(pythonw) Then
    MsgBox "Python virtual environment not found at:" & vbCrLf & pythonw & vbCrLf & vbCrLf & "Please run: python -m venv .venv and pip install -e .[dev]", vbExclamation, "spss-agent"
    WScript.Quit 1
End If

shell.CurrentDirectory = baseDir
shell.Run Chr(34) & pythonw & Chr(34) & " " & Chr(34) & entry & Chr(34), 1, False
