# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['StableTrackPro.py'],
    pathex=[],
    binaries=[],
    datas=[('iconostabletrack.ico', '.')],
    hiddenimports=[
        'curl_cffi', 'curl_cffi.requests', 'requests',
        # Ver la nota en StableTrackPro.spec: sin esto el .exe no ve la impresora.
        'win32print', 'win32api', 'win32con', 'pywintypes',
        # El respaldo ESC/POS por USB (escpos + pyusb) NO esta instalado, asi que
        # no se lista: PyInstaller solo avisaria de un import que no existe. Si
        # algun dia hace falta una impresora sin driver de Windows, hay que
        # instalar esos dos paquetes y volver a agregarlos aca.
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='StableTrack',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['iconostabletrack.ico'],
)
