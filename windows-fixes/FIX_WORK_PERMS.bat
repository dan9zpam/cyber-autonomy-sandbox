@echo off
chcp 65001 >nul
setlocal

powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
if errorlevel 1 (
    powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

set "WORK_DIR=C:\CAWork\regional\work"

echo ========================================================
echo  Исправление прав на рабочую папку (%WORK_DIR%)
echo ========================================================
echo.

if not exist "%WORK_DIR%" (
    echo [ОШИБКА] Не найдена папка: "%WORK_DIR%"
    pause
    exit /b 1
)

if not exist "%WORK_DIR%\editor-data" mkdir "%WORK_DIR%\editor-data"
if not exist "%WORK_DIR%\editor-extensions" mkdir "%WORK_DIR%\editor-extensions"

echo [1/2] Снятие атрибута «Только чтение»...
attrib -R "%WORK_DIR%\*.*" /S /D >nul 2>&1

echo [2/2] Выдача прав записи участнику (Authenticated Users)...
icacls "%WORK_DIR%" /grant "*S-1-5-11:(OI)(CI)M" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" /T /C /Q
if errorlevel 1 (
    echo.
    echo [ОШИБКА] Не удалось обновить права icacls.
    pause
    exit /b 1
)

echo.
echo [OK] Права на C:\CAWork\regional\work исправлены!
echo Можно возвращаться к участнику и снова нажать «Открыть Notebook».
pause
exit /b 0
