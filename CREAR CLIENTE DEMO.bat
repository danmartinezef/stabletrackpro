@echo off
REM Crea el CLIENTE DEMO en el servidor (ver crear_cliente_demo.py).
REM Pide la clave del SUPERADMIN y las claves para el dueño y los cajeros de prueba.
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" crear_cliente_demo.py
