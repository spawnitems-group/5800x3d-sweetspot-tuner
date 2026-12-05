"""Writes version_info.txt for PyInstaller (--version-file): company, product, version and description."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "app_ui.py"), encoding="utf-8").read()
ver = re.search(r'APP_VERSION\s*=\s*"v?([\d.]+)"', src).group(1)
nums = [int(x) for x in ver.split(".")] + [0, 0, 0]
t = tuple(nums[:4])
open(os.path.join(HERE, "version_info.txt"), "w", encoding="utf-8").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'SpawnItems'),
      StringStruct('FileDescription', 'Ryzen 7 5800X3D Sweet-Spot Tuner - automatic per-core Curve Optimizer & weak-core profiler'),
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
print("version_info.txt", ver)
