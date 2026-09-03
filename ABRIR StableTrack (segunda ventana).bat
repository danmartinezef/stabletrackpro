@echo off
REM ============================================================
REM  SEGUNDA VENTANA DE STABLETRACK — SOLO PARA PROBAR.
REM
REM  Sirve para tener DOS PERFILES abiertos a la vez en el mismo
REM  equipo (por ejemplo Dueno en una y Cajero en la otra) sin
REM  necesitar una segunda computadora.
REM
REM  ABRE PRIMERO "ABRIR StableTrack.bat" (la ventana normal).
REM  Esta segunda NO levanta los daemons ni el receptor de Stake:
REM  usa los que ya dejo abiertos la primera. Si abres solo esta,
REM  el programa se ve y funciona, pero nadie esta vigilando las
REM  carreras.
REM
REM  Las dos usan la MISMA base de datos, asi que lo que hagas en
REM  una se ve en la otra. Es a proposito: la base esta en modo
REM  WAL justamente para eso.
REM
REM  ESTO NO SE LE ENTREGA AL CLIENTE. Es una herramienta de
REM  prueba: el cliente abre una sola ventana, la de siempre.
REM ============================================================
cd /d "%~dp0"

if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo.
  echo  ERROR: no existe .venv\Scripts\pythonw.exe
  echo  Hay que crear el entorno:  py -m venv .venv
  echo  y luego:  .venv\Scripts\python.exe -m pip install -r requirements.txt
  echo.
  pause
  exit /b 1
)

start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0StableTrackPro.py" --segunda-ventana
