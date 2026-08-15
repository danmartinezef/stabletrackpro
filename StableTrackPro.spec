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
    hiddenimports=[
        'curl_cffi', 'curl_cffi.requests', 'requests',
        # IMPRESION. Sin esto el .exe NO VE la impresora aunque Windows la tenga
        # instalada, y falla EN SILENCIO: paso el 13 ago 2026 en el equipo de
        # Danny — la Xprinter conectada, el programa sin verla y ni un mensaje.
        # PyInstaller no los detecta solos porque se importan dentro de funciones.
        'win32print', 'win32api', 'win32con', 'pywintypes',
        # LECTURA DE HTML. El scraper de harness (USTA) usa BeautifulSoup con el
        # parser 'lxml'. Faltaba instalado y el fallo salia como un TIMEOUT de red,
        # asi que el respaldo de harness llevaba tiempo muerto sin que nadie lo
        # supiera: cuando TVG no traia una pista de harness, no habia respaldo.
        # Encontrado el 16 ago 2026.
        'lxml', 'lxml.etree', 'bs4',
        # El respaldo ESC/POS por USB (escpos + pyusb) NO esta instalado, asi que
        # no se lista: PyInstaller solo avisaria de un import que no existe. Si
        # algun dia hace falta una impresora sin driver de Windows, hay que
        # instalar esos dos paquetes y volver a agregarlos aca.
    ],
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
