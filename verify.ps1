$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$studioVenv = "E:\AI\07_Studio\venv\Scripts"
$py = "python"
$ruff = "$studioVenv\ruff.exe"
$skip = @("Portable_Release", "release", ".git", "__pycache__", "_internal", "build", "dist", "prime95", "ycruncher", "pawnio")

Write-Host "[VERIFY 1/3] Python Syntax-Check (py_compile, warnings=error) ..."
$pyFiles = @(Get-ChildItem -Path $root -Recurse -Filter "*.py" -File | Where-Object {
    $rel = $_.FullName.Substring($root.Length + 1)
    -not ($skip | Where-Object { $rel -like "$_*" -or $rel -like "*\$_\*" })
})
foreach ($f in $pyFiles) {
    & $py -W error -m py_compile $f.FullName
    if ($LASTEXITCODE -ne 0) { Write-Error "py_compile failed: $($f.Name)"; exit 1 }
}

if ((Test-Path $ruff) -and ($pyFiles.Count -gt 0)) {
    Write-Host "[VERIFY 2/3] Ruff Critical Check (E9, F63, F7, F82) ..."
    $paths = $pyFiles | ForEach-Object { $_.FullName }
    & $ruff check --select E9,F63,F7,F82 $paths
    if ($LASTEXITCODE -ne 0) { Write-Error "Ruff found critical errors!"; exit 1 }
} else {
    Write-Host "[VERIFY 2/3] Ruff skipped (not installed)."
}

Write-Host "[VERIFY 3/3] Full 5-Suite Simulation, i18n & Native Binary Verification ..."
& $py -W error "$root\tests\run_sim.py"
if ($LASTEXITCODE -ne 0) { Write-Error "Verification suite failed!"; exit 1 }

Write-Host "[VERIFY OK] Ryzen 7 5800X3D Sweet-Spot Tuner green ($($pyFiles.Count) Python files)."
exit 0
