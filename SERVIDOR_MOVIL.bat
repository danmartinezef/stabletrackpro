@echo off
title StableTrack Pro - Servidor movil (NO CERRAR mientras uses el telefono)
cd /d "%~dp0"

echo ============================================================
echo   StableTrack Pro - Servidor movil
echo ============================================================
echo.
echo   Deja esta ventana ABIERTA mientras uses el telefono.
echo   Para apagarlo: cierra esta ventana con la X.
echo.
echo ============================================================
echo.

.venv\Scripts\python.exe mobile\server.py

echo.
echo El servidor se detuvo.
pause
