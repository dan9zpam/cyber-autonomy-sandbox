@echo off
chcp 65001 >nul
setlocal
set "CHAMP_ROOT=%ProgramData%\CACompetition-regional"
set "CHAMP_PY=%CHAMP_ROOT%\venv\Scripts\python.exe"
set "SERVICE_PY=%CHAMP_ROOT%\runtime\service.py"
set "DESKTOP_PY=%CHAMP_ROOT%\client\desktop.py"
set "TASK_NAME=CACompetition-regional"

echo ========================================================
echo  Установка лимита пробных попыток: 7 на модуль
echo ========================================================
echo.

powershell.exe -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {exit 1}"
if errorlevel 1 (
    echo [ОШИБКА] Запустите этот файл от имени администратора!
    echo Правой кнопкой мыши -^> Запуск от имени администратора.
    pause
    exit /b 1
)

if not exist "%CHAMP_PY%" (
    echo [ОШИБКА] Не найден Python стенда: "%CHAMP_PY%"
    echo Убедитесь, что региональный стенд уже установлен ^(INSTALL.bat^).
    pause
    exit /b 1
)
if not exist "%SERVICE_PY%" (
    echo [ОШИБКА] Не найден файл: "%SERVICE_PY%"
    pause
    exit /b 1
)
if not exist "%DESKTOP_PY%" (
    echo [ОШИБКА] Не найден файл: "%DESKTOP_PY%"
    pause
    exit /b 1
)

echo [1/4] Остановка службы %TASK_NAME%...
powershell.exe -NoProfile -Command "Stop-ScheduledTask -TaskName '%TASK_NAME%' -ErrorAction SilentlyContinue"
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*CACompetition-regional*official.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 2 /nobreak >nul

echo [2/4] Применение патча (лимит 7 пробных попыток на модуль)...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $c = [System.IO.File]::ReadAllText('%~f0', [System.Text.UTF8Encoding]::new($false)); $m = [regex]::Match($c, '(?s)REM ===PYTHON_START===\r?\n(.*?)\r?\nREM ===PYTHON_END==='); if (-not $m.Success) { throw 'Python block not found' }; $tmp = [System.IO.Path]::GetTempFileName() + '.py'; [System.IO.File]::WriteAllText($tmp, $m.Groups[1].Value, [System.Text.UTF8Encoding]::new($false)); & '%CHAMP_PY%' -I -X utf8 $tmp '%SERVICE_PY%' '%DESKTOP_PY%'; $rc = $LASTEXITCODE; Remove-Item -Force $tmp -ErrorAction SilentlyContinue; exit $rc"
if errorlevel 1 (
    echo.
    echo [ОШИБКА] Не удалось применить патч. Изменения откачены из резервных копий .bak.
    powershell.exe -NoProfile -Command "Start-ScheduledTask -TaskName '%TASK_NAME%' -ErrorAction SilentlyContinue"
    pause
    exit /b 1
)

echo [3/4] Запуск службы %TASK_NAME%...
powershell.exe -NoProfile -Command "Start-ScheduledTask -TaskName '%TASK_NAME%'"
timeout /t 2 /nobreak >nul

echo [4/4] Проверка состояния службы...
powershell.exe -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*CACompetition-regional*official.py*' }; if ($p) { Write-Host '[OK] Служба стенда запущена и работает.' } else { Write-Host '[ВНИМАНИЕ] Процесс official.py не обнаружен. Проверьте Планировщик заданий.'; exit 1 }"
if errorlevel 1 (
    pause
    exit /b 1
)

echo.
echo Готово! Лимит пробных попыток установлен: 7 на каждый модуль.
pause
exit /b 0

REM ===PYTHON_START===
# -*- coding: utf-8 -*-
import py_compile
import shutil
import sys
from pathlib import Path

LIMIT = 7
MARKER = "# CA_PRACTICE_LIMIT"


def backup_once(path: Path) -> Path:
    bak = path.with_suffix(path.suffix + ".bak")
    if not bak.exists():
        shutil.copy2(path, bak)
    return bak


def restore_from_bak(path: Path) -> None:
    bak = path.with_suffix(path.suffix + ".bak")
    if bak.exists():
        shutil.copy2(bak, path)


def patch_service(path: Path) -> str:
    txt = path.read_text(encoding="utf-8")
    if MARKER in txt:
        return "already_patched"

    old_info_empty = "if not en:return dict(enabled=False,participant=None,used=0,remaining=2)"
    new_info_empty = (
        f"p_used=self.db.execute('SELECT COUNT(*) FROM attempts WHERE profile=? AND scored=0',(profile,)).fetchone()[0] {MARKER}\n"
        f"            if not en:return dict(enabled=False,participant=None,used=0,remaining=2,practice_used=p_used,practice_remaining=max(0,{LIMIT}-p_used),practice_limit={LIMIT})"
    )
    if old_info_empty not in txt:
        raise RuntimeError("Target 1 not found in service.py")
    txt = txt.replace(old_info_empty, new_info_empty, 1)

    old_info_ret = "return dict(enabled=en['enabled'],participant=en['participant'],used=used,remaining=max(0,2-used))"
    new_info_ret = f"return dict(enabled=en['enabled'],participant=en['participant'],used=used,remaining=max(0,2-used),practice_used=p_used,practice_remaining=max(0,{LIMIT}-p_used),practice_limit={LIMIT})"
    if old_info_ret not in txt:
        raise RuntimeError("Target 2 not found in service.py")
    txt = txt.replace(old_info_ret, new_info_ret, 1)

    old_practice = (
        "        with self.lock:\n"
        "            self._prepare_execution()\n"
        "            session=self.create('practice/'+self.stand,profile,17,False,source,notebook=notebook)"
    )
    new_practice = (
        "        with self.lock:\n"
        f"            p_used=self.db.execute('SELECT COUNT(*) FROM attempts WHERE profile=? AND scored=0',(profile,)).fetchone()[0] {MARKER}\n"
        f"            if p_used>={LIMIT}:raise ValueError('Достигнут лимит пробных попыток ({LIMIT} на модуль).')\n"
        "            self._prepare_execution()\n"
        "            session=self.create('practice/'+self.stand,profile,17,False,source,notebook=notebook)"
    )
    if old_practice not in txt:
        raise RuntimeError("Target 3 not found in service.py")
    txt = txt.replace(old_practice, new_practice, 1)

    path.write_text(txt, encoding="utf-8")
    return "patched"


def patch_desktop(path: Path) -> str:
    txt = path.read_text(encoding="utf-8")
    if MARKER in txt:
        return "already_patched"

    old_id = "    self.identity.set('Зачётных попыток осталось: '+str(info['remaining'])+' из 2')"
    new_id = (
        f"    self.identity.set(('Пробных: '+str(info['practice_remaining'])+' из '+str(info.get('practice_limit',{LIMIT}))+' · ' if 'practice_remaining' in info else '')+'Зачётных: '+str(info['remaining'])+' из 2') {MARKER}"
    )
    if old_id not in txt:
        raise RuntimeError("Target 1 not found in desktop.py")
    txt = txt.replace(old_id, new_id, 1)

    old_btn = "  self.practice_button.config(state='normal' if ready else 'disabled')"
    new_btn = "  self.practice_button.config(state='normal' if ready and self.current_info.get('practice_remaining',1)>0 else 'disabled')"
    if old_btn not in txt:
        raise RuntimeError("Target 2 not found in desktop.py")
    txt = txt.replace(old_btn, new_btn, 1)

    path.write_text(txt, encoding="utf-8")
    return "patched"


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: patcher.py <service.py> <desktop.py>")
        return 2
    svc = Path(sys.argv[1])
    dsk = Path(sys.argv[2])
    backup_once(svc)
    backup_once(dsk)
    try:
        r1 = patch_service(svc)
        r2 = patch_desktop(dsk)
        py_compile.compile(str(svc), doraise=True)
        py_compile.compile(str(dsk), doraise=True)
        print(f"service.py: {r1}; desktop.py: {r2}; py_compile: OK")
        return 0
    except Exception as exc:
        print("Patch error:", exc)
        restore_from_bak(svc)
        restore_from_bak(dsk)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
REM ===PYTHON_END===
