@echo off
title StableTrack Pro - Servidor movil (NO CERRAR mientras uses el telefono)
cd /d "%~dp0"

echo ============================================================
echo   StableTrack Pro - Servidor movil
echo ============================================================
echo.

:: Cierra cualquier servidor que haya quedado abierto de antes.
:: Sin esto, el proceso viejo se queda con el puerto 8100, el nuevo no puede
:: arrancar y el telefono sigue hablando con la version anterior: las pantallas
:: nuevas responden "Not Found" y parece un error del programa.
echo [1/2] Cerrando el servidor anterior si quedo abierto...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8100" ^| findstr "LISTENING"') do (
    echo       cerrando proceso %%p
    taskkill /PID %%p /F >nul 2>&1
)
timeout /t 2 /nobreak >nul

echo [2/2] Arrancando...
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
