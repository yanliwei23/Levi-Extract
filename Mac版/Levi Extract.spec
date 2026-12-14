# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Levi Extract (macOS)
# 用法: ./venv/bin/python -m PyInstaller --clean --noconfirm "Levi Extract.spec"

import os

PROJ_DIR = os.path.abspath(SPECPATH)

a = Analysis(
    [os.path.join(PROJ_DIR, 'src', 'main.py')],
    pathex=[os.path.join(PROJ_DIR, 'src')],
    binaries=[],
    datas=[
        (os.path.join(PROJ_DIR, 'build_assets', 'LeviExtract.icns'), '.'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtWebEngine', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets',
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtMultimedia', 'PySide6.QtPdf',
        'PySide6.QtCharts', 'PySide6.Qt3DAnimation', 'PySide6.Qt3DCore',
        'PySide6.Qt3DExtras', 'PySide6.Qt3DInput', 'PySide6.Qt3DLogic',
        'PySide6.Qt3DRender', 'PySide6.QtBluetooth', 'PySide6.QtConcurrent',
        'PySide6.QtDBus', 'PySide6.QtDesigner', 'PySide6.QtHelp',
        'PySide6.QtLocation', 'PySide6.QtNfc', 'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets', 'PySide6.QtPositioning', 'PySide6.QtQuick3D',
        'PySide6.QtRemoteObjects', 'PySide6.QtScxml', 'PySide6.QtSensors',
        'PySide6.QtSerialPort', 'PySide6.QtSpatialAudio', 'PySide6.QtSql',
        'PySide6.QtStateMachine', 'PySide6.QtSvg', 'PySide6.QtTest',
        'PySide6.QtTextToSpeech', 'PySide6.QtUiTools', 'PySide6.QtWebChannel',
        'PySide6.QtWebSockets', 'PySide6.QtXml', 'tkinter',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Levi Extract',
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
    icon=os.path.join(PROJ_DIR, 'build_assets', 'LeviExtract.icns'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Levi Extract',
)

app = BUNDLE(
    coll,
    name='Levi Extract.app',
    icon=os.path.join(PROJ_DIR, 'build_assets', 'LeviExtract.icns'),
    bundle_identifier='com.leviextract.levi-extract',
    info_plist={
        'CFBundleName': 'Levi Extract',
        'CFBundleDisplayName': 'Levi Extract',
        'CFBundleShortVersionString': '1.1.0',
        'CFBundleVersion': '1.1.0',
        'NSHumanReadableCopyright': '© 2026 Levi Extract',
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '11.0',
        'NSRequiresAquaSystemAppearance': False,
    },
)
