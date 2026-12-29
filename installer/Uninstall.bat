@echo off
title Agent Tracker - Uninstall
cd /d "%~dp0"
echo.
echo  Looking for Python...

set "PY="
py -3 -c "import tkinter" >nul 2>nul && set "PY=py -3"
if not defined PY (
  python -c "import tkinter" >nul 2>nul && set "PY=python"
)

if not defined PY (
  echo.
  echo  Python with tkinter was not found on this PC.
  echo.
  echo  1. Open  https://www.python.org/downloads/  and install Python.
  echo  2. In the installer, tick "Add python.exe to PATH" and keep "tcl/tk and IDLE" ticked.
  echo  3. Then double-click Uninstall.bat again.
  echo.
  pause
  exit /b 1
)

%PY% install.py --uninstall
echo.
pause
