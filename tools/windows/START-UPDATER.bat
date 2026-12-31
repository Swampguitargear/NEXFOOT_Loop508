@echo off
rem Starts the updater with the Python that is installed on this PC.
rem It asks for administrator access, which Windows requires to reach the pedal in update mode.
setlocal
set "APP=%~dp0tools\loop508_updater.py"
if not exist "%APP%" (
  echo Please extract the whole zip first: right-click it and choose "Extract All".
  pause
  exit /b 1
)
set "PYEXE="
for /f "delims=" %%P in ('py -3 -c "import sys, tkinter; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul') do set "PYEXE=%%P"
if not defined PYEXE for /f "delims=" %%P in ('python -c "import sys, tkinter; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul') do set "PYEXE=%%P"
if not defined PYEXE (
  echo Python 3.10 or later is needed. Install it from https://www.python.org/downloads/
  echo and then start this file again.
  pause
  exit /b 1
)
if defined NEXFOOT_TEST (
  echo Found "%PYEXE%"
  exit /b 0
)
powershell -NoProfile -Command "Start-Process -FilePath $env:PYEXE -Verb RunAs -ArgumentList ([char]34 + $env:APP + [char]34)"
