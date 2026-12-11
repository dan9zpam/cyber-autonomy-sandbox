@echo off
chcp 65001 >nul
setlocal EnableExtensions

:: Проверка прав администратора
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Запрос прав администратора...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "CHAMP_ROOT=%ProgramData%\CACompetition-regional"
set "PY_EXE=%CHAMP_ROOT%\venv\Scripts\python.exe"
set "DB_PATH=%CHAMP_ROOT%\data\attempts.sqlite"

if not exist "%PY_EXE%" (
    echo [ERROR] Не найден Python стенда: %PY_EXE%
    pause
    exit /b 1
)
if not exist "%DB_PATH%" (
    echo [ERROR] Не найдена база попыток: %DB_PATH%
    pause
    exit /b 1
)

echo ============================================================
echo   ВОССТАНОВЛЕНИЕ ПОПЫТОК (код в C:\CAWork НЕ затрагивается)
echo ============================================================
echo   1 - Профиль Б (B)
echo   2 - Профиль В (V)
echo   3 - Профиль Г (G)
echo   4 - Все профили дня (B, V, G)
echo   5 - Профиль А (A)
echo ============================================================
set /p CHOICE="Выберите профиль (1-5) [4]: "
if "%CHOICE%"=="" set "CHOICE=4"

set "PROFILES="
if "%CHOICE%"=="1" set "PROFILES=B"
if "%CHOICE%"=="2" set "PROFILES=V"
if "%CHOICE%"=="3" set "PROFILES=G"
if "%CHOICE%"=="4" set "PROFILES=B,V,G"
if "%CHOICE%"=="5" set "PROFILES=A"

if "%PROFILES%"=="" (
    echo [ERROR] Неверный выбор профиля: %CHOICE%
    pause
    exit /b 1
)

echo.
echo   1 - Только пробные попытки (вернуть 7 из 7)
echo   2 - Пробные и зачётные попытки (вернуть 7 из 7 и 2 из 2)
echo ============================================================
set /p MODE_CHOICE="Выберите режим (1-2) [1]: "
if "%MODE_CHOICE%"=="" set "MODE_CHOICE=1"

set "MODE="
if "%MODE_CHOICE%"=="1" set "MODE=practice"
if "%MODE_CHOICE%"=="2" set "MODE=all"

if "%MODE%"=="" (
    echo [ERROR] Неверный выбор режима: %MODE_CHOICE%
    pause
    exit /b 1
)

echo.
echo [1/4] Остановка службы CACompetition-regional...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Stop-ScheduledTask -TaskName 'CACompetition-regional' -ErrorAction SilentlyContinue" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*CACompetition-regional*official.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
timeout /t 2 /nobreak >nul

echo [2/4] Извлечение скрипта очистки...
set "TMP_PY=%TEMP%\ca_reset_attempts_%RANDOM%.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$lines = Get-Content -LiteralPath '%~f0' -Encoding UTF8; $s = $false; $out = foreach ($l in $lines) { if ($l -eq 'REM ===PYTHON_START===') { $s = $true; continue }; if ($l -eq 'REM ===PYTHON_END===') { break }; if ($s) { $l } }; [System.IO.File]::WriteAllLines('%TMP_PY%', $out, (New-Object System.Text.UTF8Encoding($false)))"

echo [3/4] Очистка попыток в базе данных (режим: %MODE%, профили: %PROFILES%)...
"%PY_EXE%" "%TMP_PY%" "%CHAMP_ROOT%" "%PROFILES%" "%MODE%"
set "PY_RC=%errorlevel%"
del /q "%TMP_PY%" >nul 2>&1

echo [4/4] Запуск службы CACompetition-regional...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-ScheduledTask -TaskName 'CACompetition-regional' -ErrorAction SilentlyContinue" >nul 2>&1
timeout /t 2 /nobreak >nul

if %PY_RC% neq 0 (
    echo [ERROR] Ошибка при обновлении базы данных (код %PY_RC%).
    pause
    exit /b %PY_RC%
)

echo.
echo [OK] Готово! Обновите страницу стенда (F5).
pause
exit /b 0

REM ===PYTHON_START===
# -*- coding: utf-8 -*-
import json
import os
import shutil
import sqlite3
import sys


def main():
    if len(sys.argv) < 4:
        print("Usage: reset.py <champ_root> <profiles_csv> <mode:practice|all>")
        sys.exit(2)

    champ_root = sys.argv[1]
    profiles = [p.strip() for p in sys.argv[2].split(",") if p.strip()]
    mode = sys.argv[3].strip().lower()
    if mode not in ("practice", "all"):
        print(f"[ERROR] Unknown mode: {mode}")
        sys.exit(2)

    db_path = os.path.join(champ_root, "data", "attempts.sqlite")
    bak_path = os.path.join(champ_root, "data", "attempts.sqlite.bak_reset")
    shutil.copy2(db_path, bak_path)
    print(f"[OK] Резервная копия: {bak_path}")

    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        cur = conn.cursor()
        placeholders = ",".join("?" for _ in profiles)
        scored_values = (0,) if mode == "practice" else (0, 1)
        scored_placeholders = ",".join("?" for _ in scored_values)
        params = list(profiles) + list(scored_values)

        cur.execute(
            f"SELECT id FROM attempts WHERE profile IN ({placeholders}) AND scored IN ({scored_placeholders})",
            params,
        )
        attempt_ids = [row[0] for row in cur.fetchall()]

        deleted_journal = 0
        if attempt_ids:
            id_placeholders = ",".join("?" for _ in attempt_ids)
            cur.execute(
                f"DELETE FROM journal WHERE attempt IN ({id_placeholders})",
                attempt_ids,
            )
            deleted_journal = cur.rowcount

        cur.execute(
            f"DELETE FROM attempts WHERE profile IN ({placeholders}) AND scored IN ({scored_placeholders})",
            params,
        )
        deleted_attempts = cur.rowcount

        deleted_receipts = 0
        if mode == "all":
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='submission_receipts'"
            )
            if cur.fetchone():
                cur.execute("SELECT request_id, payload FROM submission_receipts")
                receipt_ids = []
                profile_set = set(profiles)
                for req_id, payload_str in cur.fetchall():
                    try:
                        data = json.loads(payload_str)
                        if data.get("profile") in profile_set:
                            receipt_ids.append(req_id)
                    except Exception:
                        pass
                if receipt_ids:
                    r_placeholders = ",".join("?" for _ in receipt_ids)
                    cur.execute(
                        f"DELETE FROM submission_receipts WHERE request_id IN ({r_placeholders})",
                        receipt_ids,
                    )
                    deleted_receipts = cur.rowcount

        conn.commit()
        print(
            f"[OK] Удалено попыток: {deleted_attempts}, записей журнала: {deleted_journal}, квитанций сдачи: {deleted_receipts}"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
REM ===PYTHON_END===
