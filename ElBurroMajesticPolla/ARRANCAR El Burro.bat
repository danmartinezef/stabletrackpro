@echo off
REM Prende El Burro Majestic. Doble clic y listo.
REM
REM --host 0.0.0.0 es lo que lo hace visible desde el telefono: sin eso solo
REM atiende a esta misma maquina. La direccion exacta la dice el programa al
REM arrancar, porque el router la cambia cada tanto y no sirve anotarla.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  No esta el entorno. Corre primero:
  echo     py -m venv .venv
  echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)

powershell -NoProfile -Command "if (-not (Get-NetFirewallRule -DisplayName 'El Burro Majestic' -ErrorAction SilentlyContinue)) { Write-Host ''; Write-Host '  OJO: el telefono todavia no va a poder entrar.' -ForegroundColor Yellow; Write-Host '  Dale doble clic UNA VEZ a:  PREPARAR EL TELEFONO.bat' -ForegroundColor Yellow; Write-Host '' }"

echo.
echo  El Burro Majestic esta prendiendo.
echo  Para apagarlo: cierra esta ventana.
echo.
start "" http://127.0.0.1:8010/
.venv\Scripts\python.exe -m uvicorn app.main:aplicacion --host 0.0.0.0 --port 8010
pause
