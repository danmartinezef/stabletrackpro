@echo off
REM ============================================================
REM  Publica una version nueva para que los equipos se actualicen solos.
REM
REM  ANTES de ejecutar esto:
REM    1. Subir VERSION_APP en StableTrackPro.py (ej. "1.0.1").
REM    2. Compilar con build_stabletrack.bat.
REM
REM  Esto empaqueta dist\StableTrackPro en un .zip con el nombre que
REM  el servidor central sabe leer, y lo deja en mobile\actualizaciones.
REM  Al subir esa carpeta al VPS, los equipos se actualizan solos.
REM ============================================================
cd /d "%~dp0"

for /f "usebackq tokens=*" %%v in (`".venv\Scripts\python.exe" -c "import re,io;print(re.search(r'VERSION_APP = \"([^\"]+)\"', io.open('StableTrackPro.py',encoding='utf-8').read()).group(1))"`) do set VER=%%v

if "%VER%"=="" (
  echo ERROR: no pude leer VERSION_APP de StableTrackPro.py
  pause
  exit /b 1
)

if not exist "dist\StableTrackPro\StableTrackPro.exe" (
  echo ERROR: no existe dist\StableTrackPro\StableTrackPro.exe
  echo Compila primero con build_stabletrack.bat
  pause
  exit /b 1
)

if not exist "mobile\actualizaciones" mkdir "mobile\actualizaciones"
set DESTINO=mobile\actualizaciones\StableTrackPro-%VER%.zip

echo.
echo == Empaquetando la version %VER% ==
if exist "%DESTINO%" del "%DESTINO%"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\StableTrackPro\*' -DestinationPath '%DESTINO%' -Force"

echo.
echo ============================================================
echo  LISTO: %DESTINO%
echo.
echo  Sube la carpeta mobile\actualizaciones al VPS y los equipos
echo  se actualizan solos la proxima vez que abran el programa.
echo ============================================================
pause
