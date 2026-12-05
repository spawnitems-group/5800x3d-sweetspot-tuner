@echo off
cd /d "%~dp0"
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
if exist "5800X3D_SweetSpot_Tuner.exe" (
    start "" "5800X3D_SweetSpot_Tuner.exe"
) else (
    start "" pythonw app_ui.py
)
