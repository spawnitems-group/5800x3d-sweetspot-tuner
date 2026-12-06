@echo off
rem Builds x3d_stress.exe, x3d_smu_bridge.exe (g++ MinGW-w64 or MSVC) and the one-folder tuner exe (PyInstaller).
setlocal
cd /d "%~dp0"
set "PY=C:\Program Files\Python\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" make_version_info.py

echo === 1/3 C++ Engines (x3d_stress.exe + x3d_smu_bridge.exe) ===
where g++ >nul 2>&1
if not errorlevel 1 goto build_gcc

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSDIR="
if exist "%VSWHERE%" for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if defined VSDIR (
    call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul
    cl.exe /nologo /EHsc /O2 /MT /std:c++17 /arch:AVX2 x3d_stress.cpp winmm.lib /Fe:x3d_stress.exe
    cl.exe /nologo /EHsc /O2 /MT /std:c++17 x3d_smu_bridge.cpp /Fe:x3d_smu_bridge.exe
    goto exe
)
echo No C++ compiler found - keeping existing x3d_stress.exe and x3d_smu_bridge.exe.
goto exe

:build_gcc
windres x3d_stress.rc -O coff -o x3d_stress_res.o
g++ -O2 -s -std=c++17 -mavx2 -mfma -static x3d_stress.cpp x3d_stress_res.o -lwinmm -o x3d_stress.exe
if errorlevel 1 echo STRESS BUILD FAILED
windres x3d_smu_bridge.rc -O coff -o x3d_smu_bridge_res.o
g++ -O2 -s -std=c++17 -static x3d_smu_bridge.cpp x3d_smu_bridge_res.o -o x3d_smu_bridge.exe
if errorlevel 1 echo BRIDGE BUILD FAILED

:exe
echo === 2/3 Version info & PyInstaller (one-folder, no UPX) ===
"%PY%" -m pip show pyinstaller >nul 2>&1 || "%PY%" -m pip install --quiet "pyinstaller>=6.10,<7"
"%PY%" -m PyInstaller --noconfirm --clean --onedir --noupx --windowed --uac-admin --version-file version_info.txt ^
  --hidden-import i18n_de --hidden-import i18n_es --hidden-import i18n_fr --hidden-import i18n_pt ^
  --hidden-import i18n_uk --hidden-import i18n_zh --hidden-import i18n_ja --hidden-import i18n_hi --hidden-import i18n_ar ^
  --exclude-module PIL --exclude-module numpy --exclude-module setuptools --exclude-module pkg_resources ^
  --name 5800X3D_SweetSpot_Tuner app_ui.py
if errorlevel 1 (
    echo EXE BUILD FAILED.
    goto done
)
if exist _internal rmdir /s /q _internal
robocopy dist\5800X3D_SweetSpot_Tuner\_internal _internal /E /NFL /NDL /NJH /NJS /NP >nul
copy /y dist\5800X3D_SweetSpot_Tuner\5800X3D_SweetSpot_Tuner.exe . >nul
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
del /q *.spec *.obj *.rc *_res.o version_info.txt 2>nul

echo === 3/3 Optional code signing ===
if exist sign_config.bat call sign_config.bat
if defined SIGN_CMD (
    for %%f in (5800X3D_SweetSpot_Tuner.exe x3d_smu_bridge.exe x3d_stress.exe) do (
        %SIGN_CMD% /d "Ryzen 7 5800X3D Sweet-Spot Tuner (SpawnItems)" /du "https://gitlab.com/spawnitems-group/5800x3d-sweetspot-tuner" "%%f"
    )
) else (
    echo Not signed ^(no sign_config.bat^).
)

:done
echo Done.
pause
