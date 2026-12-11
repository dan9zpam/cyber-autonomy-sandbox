@echo off
chcp 65001 >nul
setlocal

powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
if errorlevel 1 (
    powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

set "CHAMP_ROOT=%ProgramData%\CACompetition-regional"
set "DATA_DIR=%CHAMP_ROOT%\data"
set "KEY_FILE=%DATA_DIR%\service-key.json"
set "CERT_FILE=%DATA_DIR%\service-cert.pem"
set "PY_EXE=%CHAMP_ROOT%\venv\Scripts\python.exe"
set "TASK_NAME=CACompetition-regional"

echo ========================================================
echo  Восстановление службы стенда и service-key.json
echo ========================================================
echo.

if not exist "%CHAMP_ROOT%\runtime\official.py" (
    echo [ОШИБКА] Не найден установленный стенд: "%CHAMP_ROOT%"
    pause
    exit /b 1
)

if not exist "%DATA_DIR%" mkdir "%DATA_DIR%"

echo [1/4] Проверка прав доступа на %DATA_DIR%...
icacls "%DATA_DIR%" /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-19:(OI)(CI)M" /C /Q >nul

echo [2/4] Перезапуск службы %TASK_NAME%...
powershell.exe -NoProfile -Command "Stop-ScheduledTask -TaskName '%TASK_NAME%' -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*CACompetition-regional*official.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 1; Start-ScheduledTask -TaskName '%TASK_NAME%'"

echo [3/4] Ожидание создания service-key.json (до 12 сек)...
powershell.exe -NoProfile -Command "for ($i=0; $i -lt 24; $i++) { if ((Test-Path '%KEY_FILE%') -and (Test-Path '%CERT_FILE%')) { exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1"
if errorlevel 1 (
    echo.
    echo [ОШИБКА] Служба не создала service-key.json.
    if exist "%DATA_DIR%\service.log" (
        echo --- Последние строки service.log ---
        powershell.exe -NoProfile -Command "Get-Content -LiteralPath '%DATA_DIR%\service.log' -Tail 20"
    )
    pause
    exit /b 1
)

echo [4/4] Синхронизация токена в stand.json (если требуется)...
if exist "%PY_EXE%" if exist "%CHAMP_ROOT%\stand.json" (
    "%PY_EXE%" -X utf8 -c "import json; from pathlib import Path; r=Path(r'%CHAMP_ROOT%'); s=json.loads((r/'stand.json').read_text(encoding='utf-8')); k=json.loads((r/'data/service-key.json').read_text(encoding='utf-8')); c=(r/'data/service-cert.pem').read_text(encoding='utf-8'); s['practice_token']=k['practice_token']; s['certificate']=c; (r/'stand.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8')"
)

echo.
echo [OK] Служба работает, service-key.json на месте!
pause
exit /b 0
