@echo off
setlocal
set "PYTHONPATH=%~dp0src"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo Ambiente local ausente. Consulte a preparacao do ambiente no README.md.
    pause
    exit /b 1
)
start "Reorganizator Pro" "%~dp0.venv\Scripts\pythonw.exe" -m reorganizator.ui --catalogo "%LOCALAPPDATA%\ReorganizatorPro-Dev8-Local"
