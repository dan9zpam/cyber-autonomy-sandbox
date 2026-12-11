@echo off
chcp 65001 >nul
setlocal

powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
if errorlevel 1 (
    powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

set "CHAMP_ROOT=%ProgramData%\CACompetition-regional"
set "PYW=%CHAMP_ROOT%\venv\Scripts\pythonw.exe"
set "BOOTSTRAP=%CHAMP_ROOT%\client\expert_bootstrap.py"
set "LAUNCHER=%CHAMP_ROOT%\OPEN_CYBEREXPERT.bat"

echo ========================================================
echo  Исправление запуска «Проверка работ (CyberExpert)»
echo ========================================================
echo.

if not exist "%PYW%" (
    echo [ОШИБКА] Не найден файл: "%PYW%"
    pause
    exit /b 1
)
if not exist "%BOOTSTRAP%" (
    echo [ОШИБКА] Не найден файл: "%BOOTSTRAP%"
    pause
    exit /b 1
)

echo [1/4] Создание надёжного лаунчера %LAUNCHER%...
(
echo @echo off
echo chcp 65001 ^>nul
echo powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
echo if errorlevel 1 ^(
echo     powershell.exe -NoProfile -Command "Start-Process -FilePath '%%~f0' -Verb RunAs"
echo     exit /b 0
echo ^)
echo start "" "%PYW%" "%BOOTSTRAP%"
echo exit /b 0
) > "%LAUNCHER%"

echo [2/4] Настройка прав доступа (Administrators + SYSTEM)...
icacls "%LAUNCHER%" /inheritance:r /grant:r "*S-1-5-32-544:F" "*S-1-5-18:F" >nul

echo [3/4] Обновление ярлыка на общем рабочем столе...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $pub=[Environment]::GetFolderPath('CommonDesktopDirectory'); $lnk=Join-Path $pub 'Проверка работ — Кибериммунная автономность.lnk'; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($lnk); $s.TargetPath='%LAUNCHER%'; $s.WorkingDirectory='%CHAMP_ROOT%'; $ico='%CHAMP_ROOT%\client\assets\app.ico'; if (Test-Path $ico) { $s.IconLocation=$ico+',0' }; $s.WindowStyle=7; $s.Save(); $bytes=[IO.File]::ReadAllBytes($lnk); $bytes[0x15]=$bytes[0x15] -bor 0x20; [IO.File]::WriteAllBytes($lnk,$bytes)"
if errorlevel 1 (
    echo [ВНИМАНИЕ] Не удалось обновить ярлык на общем рабочем столе, но лаунчер создан.
)

echo [4/4] Запуск CyberExpert...
start "" "%PYW%" "%BOOTSTRAP%"

echo.
echo [OK] Ярлык починен и CyberExpert запущен!
pause
exit /b 0
