"""Writes version_info.txt for PyInstaller AND .rc version resources for x3d_smu_bridge.exe / x3d_stress.exe
so every executable in the release ZIP carries clean Windows PE company/product/version metadata."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "app_ui.py"), encoding="utf-8").read()
ver = re.search(r'APP_VERSION\s*=\s*"v?([\d.]+)"', src).group(1)
nums = [int(x) for x in ver.split(".")] + [0, 0, 0]
t = tuple(nums[:4])
comma = ",".join(str(x) for x in t)

open(os.path.join(HERE, "version_info.txt"), "w", encoding="utf-8").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'SpawnItems'),
      StringStruct('FileDescription', 'Ryzen 7 5800X3D Sweet-Spot Tuner - automatic per-core Curve Optimizer & CPPC profiler'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', '5800X3D_SweetSpot_Tuner'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 Patrik Mozejko (SpawnItems) - MIT License'),
      StringStruct('OriginalFilename', '5800X3D_SweetSpot_Tuner.exe'),
      StringStruct('ProductName', 'Ryzen 7 5800X3D Sweet-Spot Tuner'),
      StringStruct('ProductVersion', '{ver}'),
      StringStruct('Comments', 'Open source: https://gitlab.com/spawnitems-group/5800x3d-sweetspot-tuner')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")

for name, desc in (
    ("x3d_smu_bridge", "SpawnItems Ryzen 7 5800X3D PawnIO SMU Hardware Bridge & CPPC Reader"),
    ("x3d_stress", "SpawnItems Ryzen 7 5800X3D Bit-Exact CPU Verification Engine"),
):
    rc = f"""1 VERSIONINFO
FILEVERSION {comma}
PRODUCTVERSION {comma}
FILEFLAGSMASK 0x3fL
FILEFLAGS 0x0L
FILEOS 0x40004L
FILETYPE 0x1L
FILESUBTYPE 0x0L
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "CompanyName", "SpawnItems"
      VALUE "FileDescription", "{desc}"
      VALUE "FileVersion", "{ver}"
      VALUE "InternalName", "{name}"
      VALUE "LegalCopyright", "Copyright (c) 2026 Patrik Mozejko (SpawnItems) - MIT License"
      VALUE "OriginalFilename", "{name}.exe"
      VALUE "ProductName", "Ryzen 7 5800X3D Sweet-Spot Tuner"
      VALUE "ProductVersion", "{ver}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
"""
    open(os.path.join(HERE, f"{name}.rc"), "w", encoding="ascii").write(rc)

print("version_info.txt + .rc resources", ver)
