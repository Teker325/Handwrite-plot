# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Handwrite-plot Python sidecar.

The Electron shell starts this executable with --port N; it serves the same
HTTP API and static UI as the browser version.  User data is created next to
the executable in ./data.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).resolve()

datas = [
    (str(ROOT / "web"), "web"),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "vendor"), "vendor"),
    (str(ROOT / "samples"), "samples"),
    (str(ROOT / "README.md"), "."),
]
datas += collect_data_files("pyphen")
datas += collect_data_files("docx")

pymupdf_datas, pymupdf_binaries, pymupdf_hidden = collect_all("pymupdf")
datas += pymupdf_datas

a = Analysis(
    [str(ROOT / "server.py")],
    pathex=[str(ROOT), str(ROOT.parent / ".pylibs")],
    binaries=pymupdf_binaries,
    datas=datas,
    hiddenimports=["pymupdf", "docx", "pyphen", "lxml.etree"] + pymupdf_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "numpy", "onnxruntime", "matplotlib", "tkinter",
        "pymupdf4llm", "pymupdf_layout", "IPython", "pytest",
        "PySide6", "webview", "pythonnet", "clr_loader",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Handwrite-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Handwrite-server",
)
