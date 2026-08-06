@echo off
title Building StableTrack Pro...

echo ========================================
echo  Building StableTrack Pro
echo ========================================
echo.

:: 1. Empaquetar con PyInstaller
echo [1/3] Ejecutando PyInstaller...
pyinstaller --onefile --windowed --icon=iconostabletrack.ico --add-data "iconostabletrack.ico;." --name StableTrack cajero.py

if %errorlevel% neq 0 (
    echo ERROR: PyInstaller fallo
    pause
    exit /b %errorlevel%
)

echo OK - PyInstaller completado
echo.

:: 2. Crear carpeta Instalador si no existe
if not exist "Instalador" mkdir Instalador

:: 3. Copiar icono a la carpeta del instalador
copy iconostabletrack.ico Instalador\ >nul

echo [2/3] Generando instalador con Inno Setup...
echo.

:: 4. Buscar Inno Setup automáticamente
set ISCC=""
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set ISCC="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set ISCC="C:\Program Files\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files (x86)\Inno Setup 5\ISCC.exe" set ISCC="C:\Program Files (x86)\Inno Setup 5\ISCC.exe"
if exist "C:\Program Files\Inno Setup 5\ISCC.exe" set ISCC="C:\Program Files\Inno Setup 5\ISCC.exe"

if %ISCC% == "" (
    echo ERROR: No se encontro Inno Setup instalado
    echo Descargar desde: https://jrsoftware.org/isdl.php
    pause
    exit /b 1
)

:: 5. Crear script temporal de Inno Setup
echo [3/3] Creando script de instalacion...
set SCRIPT=%cd%\temp_setup.iss

(
echo ; Script generado automaticamente por build.bat
echo #define MyAppName "StableTrack Pro"
echo #define MyAppVersion "1.0"
echo #define MyAppPublisher "StableTrack"
echo #define MyAppExeName "StableTrack.exe"
echo.
echo [Setup]
echo AppId={{B53E4DD7-A6B3-41F1-AF1B-2DD2573F9E07}}
echo AppName={#MyAppName}
echo AppVersion={#MyAppVersion}
echo AppPublisher={#MyAppPublisher}
echo DefaultDirName={autopf}\{#MyAppName}
echo DefaultGroupName={#MyAppName}
echo AllowNoIcons=yes
echo LicenseFile=
echo OutputDir=%cd%\Instalador
echo OutputBaseFilename=StableTrackSetup
echo SetupIconFile=%cd%\iconostabletrack.ico
echo Compression=lzma2
echo SolidCompression=yes
echo WizardStyle=modern
echo PrivilegesRequired=lowest
echo.
echo [Languages]
echo Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
echo.
echo [Tasks]
echo Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; GroupDescription: "Iconos adicionales:"
echo.
echo [Files]
echo Source: "%cd%\dist\StableTrack.exe"; DestDir: "{app}"; Flags: ignoreversion
echo Source: "%cd%\iconostabletrack.ico"; DestDir: "{app}"; Flags: ignoreversion
echo.
echo [Icons]
echo Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
echo Name: "{commondesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
echo.
echo [Run]
echo Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: postinstall nowait skipifsilent
) > %SCRIPT%

:: 6. Compilar el instalador
%ISCC% %SCRIPT%

:: 7. Limpiar script temporal
del %SCRIPT% 2>nul

if %errorlevel% neq 0 (
    echo ERROR: La compilacion del instalador fallo
    pause
    exit /b %errorlevel%
)

echo.
echo ========================================
echo  ¡COMPLETADO CON EXITO!
echo ========================================
echo.
echo Instalador creado en: %cd%\Instalador\StableTrackSetup.exe
echo.
echo Puedes copiar este archivo a cualquier computadora.
echo.

:: 8. Abrir la carpeta del instalador
explorer %cd%\Instalador

pause