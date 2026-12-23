@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 launcher.py
  goto fin
)
where python >nul 2>nul
if %errorlevel%==0 (
  python launcher.py
  goto fin
)
echo.
echo No se encontro Python. Instalalo desde https://www.python.org/downloads/
echo (marca la casilla "Add Python to PATH" durante la instalacion) y vuelve a abrir este archivo.
pause
:fin
