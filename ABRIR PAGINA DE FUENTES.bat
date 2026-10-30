@echo off
chcp 65001 >nul
title Abrir la pagina de Fuentes
rem ABRIR LA PAGINA DE FUENTES - doble clic y listo.
rem
rem Danny (30 oct 2026): "aja y como se abre eso yo no se".
rem
rem Esto entra al servidor y corre el script que pone la contrasena de la
rem pagina. Lo unico que hay que hacer es escribir la contrasena cuando la
rem pida (no se ve al escribirla; es normal).
echo.
echo  ===========================================================
echo    PAGINA DE FUENTES - poner la contrasena
echo  ===========================================================
echo.
echo  Se va a conectar al servidor y te va a pedir una contrasena.
echo  Escribe la que quieras y pulsa Enter. NO SE VE al escribirla:
echo  eso es normal, sigue escribiendo.
echo.
echo  Te la va a pedir DOS veces, para confirmarla.
echo.
pause
echo.
"%WINDIR%\System32\OpenSSH\ssh.exe" -i "%USERPROFILE%\.ssh\stabletrack_key.pem" -o StrictHostKeyChecking=no -t azureuser@20.55.34.81 "bash ~/st/VPS/abrir_pagina_fuentes.sh"
echo.
echo  ===========================================================
echo    Si arriba dice LISTO, ya puedes entrar desde cualquier
echo    navegador, incluido el telefono:
echo.
echo        https://stabletrackpro.com/fuentes
echo.
echo    Usuario: danny    Contrasena: la que acabas de poner
echo  ===========================================================
echo.
pause
