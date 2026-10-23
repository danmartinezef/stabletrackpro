@echo off
REM ===========================================================================
REM  Deja esta computadora lista para que el telefono pueda abrir El Burro.
REM
REM  Hace DOS cosas, y nada mas:
REM    1. Le dice a Windows que tu wifi de casa es una red de confianza.
REM       Ahora esta marcada como "publica", y en las publicas Windows no
REM       deja entrar a nadie, ni siquiera a tu propio telefono.
REM    2. Abre la puerta 8010 SOLO en esa red de confianza. En un wifi de
REM       aeropuerto o de un cafe sigue cerrada.
REM
REM  Windows va a pedir permiso con una ventana azul. Hay que decirle que si:
REM  cambiar esto es cosa del dueño de la maquina, no de un programa.
REM
REM  Se corre UNA VEZ. Despues ya no hace falta nunca mas.
REM ===========================================================================
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo.
  echo   Pidiendo permiso a Windows...
  echo   Va a salir una ventana azul: dile QUE SI.
  echo.
  powershell -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo.
echo  ==========================================================
echo   PREPARANDO EL TELEFONO
echo  ==========================================================
echo.

echo  1 de 2: marcando tu wifi como red de confianza...
powershell -NoProfile -Command "Get-NetConnectionProfile | Where-Object { $_.InterfaceAlias -notlike '*TUN*' -and $_.InterfaceAlias -notlike '*VPN*' -and $_.InterfaceAlias -notlike '*Nord*' } | Set-NetConnectionProfile -NetworkCategory Private"
if %errorlevel% equ 0 (echo      listo) else (echo      no se pudo)
echo.

echo  2 de 2: abriendo la puerta para El Burro...
powershell -NoProfile -Command "if (-not (Get-NetFirewallRule -DisplayName 'El Burro Majestic' -ErrorAction SilentlyContinue)) { New-NetFirewallRule -DisplayName 'El Burro Majestic' -Direction Inbound -Protocol TCP -LocalPort 8010 -Action Allow -Profile Private | Out-Null }"
if %errorlevel% equ 0 (echo      listo) else (echo      no se pudo)
echo.

echo  ==========================================================
echo   Ya esta. Desde el telefono entra con esta direccion:
echo.
powershell -NoProfile -Command "$ips = @(); try { $ips = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | ForEach-Object { $_.IPAddressToString } } catch {}; $buenas = $ips | Where-Object { $_ -like '192.168.*' }; if (-not $buenas) { $buenas = $ips | Where-Object { $_ -notlike '127.*' } }; foreach ($ip in $buenas) { Write-Host ('        http://' + $ip + ':8010/') -ForegroundColor Green }"
echo.
echo   El telefono tiene que estar en el mismo wifi que esta
echo   computadora, y El Burro tiene que estar prendido.
echo  ==========================================================
echo.
pause
