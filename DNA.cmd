@echo off
setlocal DisableDelayedExpansion
set "DNA_SUITE_ROOT=%~dp0"
cd /d "%~dp0" || exit /b 1
if not "%PYTHON_JIT%"=="0" set "PYTHON_JIT=1"
set "PYTHONHOME="
set "PYTHONPATH="
set "DNA_PY=%~dp0DNA_Software\Windows\Python\cpython-3.14.11-amd64\python.exe"
if /I "%PROCESSOR_ARCHITECTURE%"=="ARM64" goto arm64_python
if /I "%PROCESSOR_ARCHITEW6432%"=="ARM64" goto arm64_python
goto selected_python
:arm64_python
set "DNA_PY=%~dp0DNA_Software\Windows\Python-arm64\cpython-3.14.11-arm64\python.exe"
:selected_python
if not exist "%DNA_PY%" (
  echo Portable Python 3.14.11 is missing. Run DNA_Launcher.exe to install Core. 1>&2
  exit /b 1
)
set "PYTHONIOENCODING=utf-8"
set "PYTHONNOUSERSITE=1"
"%DNA_PY%" "%~dp0DNA_Software\Launcher\dna_cli.py" %*
exit /b %errorlevel%
