@echo off
chcp 65001 >nul
setlocal

powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
if errorlevel 1 (
    powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

set "CHAMP_ROOT=%ProgramData%\CACompetition-regional"
set "PY_EXE=%CHAMP_ROOT%\venv\Scripts\python.exe"
set "DESKTOP_PY=%CHAMP_ROOT%\client\desktop.py"

echo ========================================================
echo  Исправление кнопки «Сдать работу» (код участника не тронут)
echo ========================================================
echo.

if not exist "%DESKTOP_PY%" (
    echo [ОШИБКА] Не найден файл: "%DESKTOP_PY%"
    pause
    exit /b 1
)
if not exist "%PY_EXE%" (
    echo [ОШИБКА] Не найден Python стенда: "%PY_EXE%"
    pause
    exit /b 1
)

"%PY_EXE%" -I -X utf8 -c "import py_compile; from pathlib import Path; p=Path(r'%DESKTOP_PY%'); t=p.read_text(encoding='utf-8'); n=t.replace(' # CA_PRACTICE_LIMIT;self.grade_button', ';self.grade_button'); p.write_text(n, encoding='utf-8'); py_compile.compile(str(p), doraise=True); print('Changed:', n != t, '| py_compile: OK')"
if errorlevel 1 (
    echo [ОШИБКА] Не удалось исправить desktop.py!
    pause
    exit /b 1
)

echo.
echo [OK] Кнопка «Сдать работу» починена!
echo Закройте и откройте заново окно CyberAutonomy у участника (код и попытки не тронуты).
pause
exit /b 0
