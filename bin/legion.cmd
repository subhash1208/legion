@echo off
rem legion: shows and changes Legion's settings, with the Python the installer pinned, else python.
setlocal
set "PYTHONPATH=%~dp0.."
set "LH=%LEGION_HOME%"
if "%LH%"=="" set "LH=%USERPROFILE%\.legion"
set "PY="
if exist "%LH%\python" set /p PY=<"%LH%\python"
if not defined PY set "PY=python"
"%PY%" -P -B -m installer.legion_cli %*
