# -*- mode: python ; coding: utf-8 -*-
# Empaquetado de StableTrack Pro (app de escritorio del cajero/dueño/superadmin).
# Modo ONEDIR (carpeta): los datos vivos (stabletrack.db, *.json, heartbeats) se
# guardan JUNTO al .exe y persisten entre ejecuciones. NO usar --onefile: con onefile
# el ejecutable se descomprime en una carpeta temporal que se borra al cerrar.
#
# Construir:   .venv\Scripts\python.exe -m PyInstaller --noconfirm StableTrackPro.spec
# (o ejecutar build_stabletrack.bat)

# PyInstaller 6 QUITO el cifrado de bytecode: el argumento `cipher=` ya no
# existe y hace reventar la compilacion. Se quito de Analysis y de PYZ.
#
# Conviene saber lo que eso significa, porque Danny pregunto por las copias
# (23 oct 2026): el empaquetado NO va cifrado y nunca lo estuvo de verdad -la
# clave viajaba dentro del propio ejecutable-. Cualquiera con las herramientas
# publicas de PyInstaller saca los .pyc y los descompila. Eso es inherente a
# Python; lo que de verdad protege es que el programa no sirva sin activarse
# contra el servidor y que se pueda apagar desde alla (ver `activar_contra_central`
# y `_vigilar_habilitacion`).

a = Analysis(
    ['StableTrackPro.py'],
    pathex=[],
    binaries=[],
    # El icono se incluye como dato porque el código lo carga con resource_path(...).
    datas=[('iconostabletrack.ico', '.')],
    # curl_cffi y requests se importan de forma dinámica (importlib) → hay que declararlos.
    hiddenimports=[
        # QUE VERSION ES ESTA. `build_info` lo escribe el guion de compilacion
        # (empaquetar.py) y trae DEMO=True/False. Se importa dentro de un `try`,
        # asi que PyInstaller no lo ve solo y hay que nombrarlo: sin esto, el
        # .exe de produccion arrancaria como DEMO y se entregaria sin exigir
        # impresora.
        'build_info',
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
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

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
