@echo off
rem Lets you type "livery ..." instead of "python livery.py ..." (this folder is on PATH).
rem The installer brings its own Python in .\python; a git checkout uses the one on PATH.
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" "%~dp0livery.py" %*
) else (
  python "%~dp0livery.py" %*
)
