@echo off
REM Corre la prueba de extremo a extremo. 42 comprobaciones.
cd /d "%~dp0"
.venv\Scripts\python.exe herramientas\prueba_extremo_a_extremo.py
pause
