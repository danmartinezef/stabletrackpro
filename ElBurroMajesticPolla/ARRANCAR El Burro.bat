@echo off
REM Arranca El Burro Majestic en esta maquina. Doble clic y listo.
REM
REM --host 0.0.0.0 es lo que lo hace visible desde el telefono: sin eso
REM uvicorn solo atiende a esta misma maquina y el telefono no entra. La
REM direccion exacta para el telefono la dice el programa al arrancar.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo No esta el entorno. Corre primero:
  echo    py -m venv .venv
  echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)
echo.
echo  El Burro Majestic
echo  Para apagarlo: Ctrl+C en esta ventana.
echo.
start "" http://127.0.0.1:8010/
.venv\Scripts\python.exe -m uvicorn app.main:aplicacion --host 0.0.0.0 --port 8010
pause
