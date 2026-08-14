@echo off
REM ============================================================
REM  Compila StableTrack Pro a un .exe (carpeta dist\StableTrackPro)
REM  Doble clic para ejecutar.
REM ============================================================
cd /d "%~dp0"

echo.
echo == Instalando/actualizando PyInstaller (y dependencias HTTP) ==
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller requests curl_cffi pywin32

echo.
echo == Compilando (esto tarda unos minutos) ==
".venv\Scripts\python.exe" -m PyInstaller --noconfirm StableTrackPro.spec

echo.
echo ============================================================
echo  LISTO. El programa quedo en:
echo     dist\StableTrackPro\StableTrackPro.exe
echo.
echo  Copia TODA la carpeta "dist\StableTrackPro" al equipo destino.
echo  La base de datos y los archivos de datos se crean solos junto
echo  al .exe la primera vez que se abre.
echo ============================================================
pause
