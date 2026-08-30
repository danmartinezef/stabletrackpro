@echo off
REM ============================================================
REM  Bucle del daemon de resultados.
REM
REM  Rutas RELATIVAS a este .bat, no absolutas: el programa se movio
REM  de computador y las de antes apuntaban a C:\Users\ASUS.
REM  Layout esperado (carpetas hermanas, igual que en el resto del
REM  codigo):   <padre>\stabletrack\   y   <padre>\STScrap\
REM ============================================================
cd /d "%~dp0"

set "PY=%~dp0..\..\stabletrack\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

:loop
"%PY%" daemon_resultados.py
timeout /t 5 /nobreak >nul
goto loop
