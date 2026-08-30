@echo off
REM ============================================================
REM  ABRE STABLETRACK PRO. Usa este archivo siempre.
REM
REM  Tiene que abrirse con el Python de .venv, que es el unico que
REM  tiene las librerias. Si se abre con el Python del sistema
REM  (doble clic sobre StableTrackPro.py, o "Run" de VS Code con el
REM  interprete equivocado) el programa ABRE Y SE VE BIEN, pero TVG
REM  se queda en ROJO para siempre: le falta curl_cffi/requests, y
REM  el sondeo muere antes de la primera consulta.
REM
REM  Costo de averiguarlo: una tarde. 28 ago 2026.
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

start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0StableTrackPro.py"
