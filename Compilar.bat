@echo off
setlocal
cd /d "%~dp0"
title Compilando Launcher de Juegos

set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo No se encontro Python. Instalalo desde https://www.python.org/downloads/
  echo ^(version 3.11, 3.12 o 3.13, marcando "Add Python to PATH"^) y vuelve a ejecutar este archivo.
  pause
  exit /b 1
)

echo [1/3] Instalando dependencias...
%PY% -m pip install -r requirements.txt
if errorlevel 1 ( echo Error instalando dependencias. & pause & exit /b 1 )

echo [2/3] Creando el .exe...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name LauncherJuegos --icon icono.ico ^
  --add-data "web;web" launcher.py
if errorlevel 1 ( echo Error al compilar. & pause & exit /b 1 )

echo [3/3] Actualizando la carpeta "release"...
rem IMPORTANTE: ya no se borra "release". Tus juegos, caratulas, videos y config.json no se tocan.
if not exist release mkdir release
if not exist release\Juegos mkdir release\Juegos
if not exist release\Caratulas mkdir release\Caratulas
if not exist release\Videos mkdir release\Videos
copy /y dist\LauncherJuegos.exe release\ >nul
if errorlevel 1 ( echo No se pudo copiar el .exe. Si el launcher esta abierto, cierralo y vuelve a intentarlo. & pause & exit /b 1 )
if not exist release\Juegos\LEEME.txt copy /y "Juegos\LEEME.txt" release\Juegos\ >nul

echo.
echo Listo. Tu programa esta en la carpeta "release":  LauncherJuegos.exe
echo Tus juegos, caratulas y videos se conservan tal como estaban.
pause
