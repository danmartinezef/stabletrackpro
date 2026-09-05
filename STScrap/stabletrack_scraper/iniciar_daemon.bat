@echo off
title StableTrack Daemon - Resultados
cd /d "%~dp0"

:LOOP
echo [%date% %time%] Iniciando daemon_resultados.py...
python daemon_resultados.py
echo [%date% %time%] El daemon se detuvo. Reiniciando en 10 segundos...
timeout /t 10 /nobreak
goto LOOP
