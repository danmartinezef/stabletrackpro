@echo off
REM ============================================================
REM  StableTrack Pro — Programar tareas en Windows Task Scheduler
REM  Ejecutar como Administrador
REM ============================================================

set PYTHON=C:\Users\ASUS\AppData\Local\Programs\Python\Python314\python.exe
set SCRIPT_DIR=C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper

echo [1/2] Programando carga diaria (orquestador — 5:00 AM)...
schtasks /Create /F /TN "StableTrack_CargaDiaria" ^
    /TR "\"%PYTHON%\" \"%SCRIPT_DIR%\orquestador.py\"" ^
    /SC DAILY /ST 05:00 ^
    /RU "%USERNAME%" ^
    /RL HIGHEST

echo [2/2] Programando micro-pulso (scratches — cada 10 minutos)...
schtasks /Create /F /TN "StableTrack_MicroPulso" ^
    /TR "\"%PYTHON%\" \"%SCRIPT_DIR%\micro_pulso.py\"" ^
    /SC MINUTE /MO 10 ^
    /RU "%USERNAME%" ^
    /RL HIGHEST

echo.
echo ============================================================
echo  Tareas programadas:
echo ============================================================
schtasks /Query /TN "StableTrack_CargaDiaria" /FO LIST 2>nul
schtasks /Query /TN "StableTrack_MicroPulso"  /FO LIST 2>nul

echo.
echo Para ejecutar manualmente:
echo   "%PYTHON%" "%SCRIPT_DIR%\orquestador.py"
echo   "%PYTHON%" "%SCRIPT_DIR%\micro_pulso.py"
echo.
echo Para eliminar las tareas:
echo   schtasks /Delete /TN "StableTrack_CargaDiaria" /F
echo   schtasks /Delete /TN "StableTrack_MicroPulso"  /F
pause
