@echo off
rem legion: shows and changes Legion's settings, with the Python the installer pinned, else python.
setlocal
set "PYTHONPATH=%~dp0.."
set "LH=%LEGION_HOME%"
if "%LH%"=="" set "LH=%USERPROFILE%\.legion"
set "PY="
if exist "%LH%\python" set /p PY=<"%LH%\python"
if not defined PY set "PY=python"
"%PY%" -B -c "import sys; sys.path[0] == '' and sys.path.pop(0); import runpy; runpy.run_module('installer.legion_cli', run_name='__main__', alter_sys=True)" %*
