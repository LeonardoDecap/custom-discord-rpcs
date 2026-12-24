# -*- mode: python ; coding: utf-8 -*-
# language: Python 3, file: "Custom Discord RPCs.spec", target: Windows 10/11 x64
"""PyInstaller spec for Custom Discord RPCs (windowed, one-folder build).

Build:
    .venv\\Scripts\\python.exe -m PyInstaller --noconfirm --clean "Custom Discord RPCs.spec"

Output:
    dist\\Custom Discord RPCs\\Custom Discord RPCs.exe

The bundle is one folder (not a single exe) so start-up stays fast and the
browser-helper extension folder exists on disk for "Open extension folder".
"""
from pathlib import Path

ROOT = Path(SPECPATH)  # noqa: F821 - injected by PyInstaller
APPDIR = ROOT / "files"

datas = [
    (str(APPDIR / "assets"), "assets"),
    (str(APPDIR / "defaults"), "defaults"),
    (str(APPDIR / "extension"), "extension"),
]

a = Analysis(  # noqa: F821
    [str(APPDIR / "app.py")],
    pathex=[str(APPDIR)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "pypresence",
        "pypresence.baseclient",
        "pypresence.types",
        "PIL._tkinter_finder",
        "tkinter",
        "tkinter.filedialog",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Custom Discord RPCs",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(APPDIR / "assets" / "icon.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
    manifest=str(APPDIR / "assets" / "app.manifest"),
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Custom Discord RPCs",
)
