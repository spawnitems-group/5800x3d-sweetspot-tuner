@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "VER=v1.4.1"
set "REPO=https://gitlab.com/spawnitems-group/5800x3d-sweetspot-tuner"

powershell -NoProfile -Command "if (-not (Test-Path '5800X3D_SweetSpot_Tuner.exe') -or -not (Test-Path '_internal') -or (Get-Item '5800X3D_SweetSpot_Tuner.exe').LastWriteTime -lt (Get-ChildItem *.py | Sort-Object LastWriteTime | Select-Object -Last 1).LastWriteTime) { exit 1 }"
if errorlevel 1 (
  echo Die exe ist aelter als der Quellcode oder fehlt. Bitte zuerst Build_Windows.bat ausfuehren.
  pause
  exit /b 1
)

if not exist "Portable_Release\.git" git init -b main Portable_Release >nul
for %%f in (README.md CHANGELOG.md LICENSE .gitignore app_ui.py autotuner.py smart_engine.py stress_pack.py preflight.py make_version_info.py x3d_smu_bridge.cpp x3d_stress.cpp Build_Windows.bat Start_Tuner.bat Publish_GitLab.bat verify.ps1 5800x3d_tuner_llm_kontextdatei.md RELEASE_NOTES_v1.4.1.md i18n.py i18n_de.py i18n_es.py i18n_fr.py i18n_pt.py i18n_uk.py i18n_zh.py i18n_ja.py i18n_hi.py i18n_ar.py) do (
  if exist "%%f" copy /y "%%f" "Portable_Release\" >nul
)
if exist "tests" robocopy "tests" "Portable_Release\tests" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP >nul

cd Portable_Release
git rm -q --cached *.exe 2>nul
del /q *.exe 2>nul
git remote remove origin 2>nul
git remote get-url gitlab >nul 2>&1 || git remote add gitlab %REPO%.git
git add -A
git commit -q -m "%VER%: Ryzen 7 5800X3D Sweet-Spot Tuner - Hardware CPPC ranking, continuous curve shaping, live ALU clock sensor & Sweet-Spot knee power optimizer" 2>nul
git push gitlab HEAD:main
if errorlevel 1 (
  echo.
  echo Hochladen abgelehnt.
  choice /c JN /m "Inhalt auf GitLab durch deinen lokalen Stand ersetzen"
  if errorlevel 2 exit /b 1
  git push --force gitlab HEAD:main
  if errorlevel 1 (
    echo Hochladen fehlgeschlagen - siehe Meldung oben.
    pause
    exit /b 1
  )
)
cd ..

if not exist release mkdir release
set "PKG=release\5800X3D-SweetSpot-Tuner-%VER%-windows.zip"
powershell -NoProfile -Command ^
  "$ProgressPreference='SilentlyContinue'; $f='5800X3D_SweetSpot_Tuner.exe','_internal','x3d_smu_bridge.exe','x3d_stress.exe','README.md','LICENSE';" ^
  "Compress-Archive -Path $f -DestinationPath '%PKG%' -Force;" ^
  "('5800X3D_SweetSpot_Tuner.exe','x3d_smu_bridge.exe','x3d_stress.exe','%PKG%') | ForEach-Object { '{0}  {1}' -f (Get-FileHash $_ -Algorithm SHA256).Hash.ToLower(), (Split-Path $_ -Leaf) } | Set-Content -Encoding ascii 'release\SHA256SUMS.txt'"
echo.
type release\SHA256SUMS.txt
echo.
echo Quellcode ist hochgeladen. Jetzt im Browser:
echo   Tag "%VER%" eintragen, die Datei %PKG% in die Beschreibung ziehen
echo   und den Inhalt von release\SHA256SUMS.txt darunter einfuegen.
echo.
echo VOR dem Veroeffentlichen: die zip auf https://www.virustotal.com hochladen und den Link in die Release-Notes setzen.
start "" "%REPO%/-/releases/new"
start "" explorer "%~dp0release"
pause
