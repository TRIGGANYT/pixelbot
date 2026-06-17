@echo off
echo ╔══════════════════════════════════════════════════════════════╗
echo ║  PixelBot Build Script                                      ║
echo ╚══════════════════════════════════════════════════════════════╝
echo.

REM ── Schritt 1: EXE mit PyInstaller bauen ────────────────────
echo [1/2] EXE wird erstellt mit PyInstaller...
echo.
pyinstaller --clean --noconfirm PixelBot.spec
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ❌ FEHLER: PyInstaller ist fehlgeschlagen!
    pause
    exit /b 1
)
echo.
echo ✅ EXE erstellt: dist\PixelBot.exe
echo.

REM ── Schritt 2: Installer mit Inno Setup bauen ──────────────
echo [2/2] Installer wird erstellt mit Inno Setup...
echo.

REM Inno Setup suchen
set "ISCC="
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" (
    set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
) else if exist "C:\Program Files\Inno Setup 6\ISCC.exe" (
    set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"
) else (
    echo ⚠️  Inno Setup nicht gefunden!
    echo    Bitte installiere Inno Setup 6 von: https://jrsoftware.org/isinfo.php
    echo    Oder erstelle den Installer manuell mit: ISCC.exe installer.iss
    echo.
    echo    Die EXE findest du trotzdem unter: dist\PixelBot.exe
    pause
    exit /b 0
)

"%ISCC%" installer.iss
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ❌ FEHLER: Inno Setup ist fehlgeschlagen!
    pause
    exit /b 1
)

echo.
echo ╔══════════════════════════════════════════════════════════════╗
echo ║  ✅ BUILD ERFOLGREICH!                                      ║
echo ║                                                              ║
echo ║  EXE:       dist\PixelBot.exe                                ║
echo ║  Installer: dist\PixelBot_Setup_1.0.0.exe                   ║
echo ╚══════════════════════════════════════════════════════════════╝
echo.
pause
