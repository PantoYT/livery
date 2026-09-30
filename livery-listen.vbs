' livery: hotkey listener (packs: wallpaper + termwall palette + LEDs), no console window.
' Portable: uses its own folder and pythonw from PATH. Put a shortcut to it in shell:startup.
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = dir
sh.Run "pythonw """ & dir & "\livery.py"" listen", 0, False