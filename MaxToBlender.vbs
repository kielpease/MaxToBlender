Option Explicit

Dim shell, files, scriptPath, powershell, exitCode
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
scriptPath = files.BuildPath(files.GetParentFolderName(WScript.ScriptFullName), "MaxToBlender.ps1")
powershell = shell.ExpandEnvironmentStrings("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe")

exitCode = shell.Run("""" & powershell & """ -NoProfile -STA -ExecutionPolicy Bypass -File """ & scriptPath & """ -ConsoleFree", 0, True)
If exitCode <> 0 Then
    MsgBox "MaxToBlender stopped with exit code " & exitCode & ". Open MaxToBlender.cmd to see the PowerShell output.", vbExclamation, "MaxToBlender"
End If
WScript.Quit exitCode
