@echo off
setlocal
set "PYEXE=C:\AMDDesignTools\2025.2\Vivado\tps\win64\python-3.13.0\python.exe"
if not exist "%PYEXE%" set "PYEXE=python.exe"
"%PYEXE%" -E -s -B "%~dp0scope.py" --check-board %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %RC%
