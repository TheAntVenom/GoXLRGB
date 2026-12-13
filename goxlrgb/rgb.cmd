@echo off
setlocal
set "PYTHONPATH=%~dp0"
set "PY=python"
if exist "%~dp0python\python.exe" set "PY=%~dp0python\python.exe"
"%PY%" -m goxlrgb %*
