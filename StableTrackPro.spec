# -*- mode: python ; coding: utf-8 -*-
# Empaquetado de StableTrack Pro (app de escritorio del cajero/dueño/superadmin).
# Modo ONEDIR (carpeta): los datos vivos (stabletrack.db, *.json, heartbeats) se
# guardan JUNTO al .exe y persisten entre ejecuciones. NO usar --onefile: con onefile
# el ejecutable se descomprime en una carpeta temporal que se borra al cerrar.
#
# Construir:   .venv\Scripts\python.exe -m PyInstaller --noconfirm StableTrackPro.spec
# (o ejecutar build_stabletrack.bat)

block_cipher = None

a = Analysis(
    ['StableTrackPro.py'],
    pathex=[],
    binaries=[],
    # El icono se incluye como dato porque el código lo carga con resource_path(...).
    datas=[('iconostabletrack.ico', '.')],
    # curl_cffi y requests se importan de forma dinámica (importlib) → hay que declararlos.
    hiddenimports=['curl_cffi', 'curl_cffi.requests', 'requests'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='StableTrackPro',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,               # UPX puede activar antivirus; se deja desactivado.
    console=False,           # App con ventana (Tkinter), sin consola negra.
    disable_windowed_traceback=False,
    icon='iconostabletrack.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='StableTrackPro',
)
