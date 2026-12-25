#!/usr/bin/env python3
"""unity_guard.py — наблюдатель OS-фокуса вокруг вызова Unity CLI.

ФОКУС НИКОГДА НЕ ОТБИРАЕТСЯ — и этот инструмент его НЕ возвращает.
Раньше guard вызывал ShowWindow/SetForegroundWindow и «возвращал» фокус
прежнему окну. Это само по себе отбирало фокус у того окна, которое человек
выбрал в этот момент. Теперь guard только фиксирует факт: foreground HWND до
и после команды. Если фокус сменился или окно было свёрнуто — guard печатает
улику в stderr и (для успешной CLI-команды) выходит с кодом 90; работа агентов
при этом продолжается.

    python tools/unity_guard.py command "console status" --project-path .
    python tools/unity_guard.py status

Guard — только диагностика: он не может предотвратить смену фокуса внутри Unity.
FocusLogger и FocusGuard оркестратора — пассивный журнал: подозрительная смена
фокуса пишется в журнал, но ничего не отменяет и не блокирует, никого не
уведомляет и не озвучивается; текущие агенты и задачи продолжаются, latch не
требуется. Остановка всех агентов — только по прямой команде человека
`СТОП`/`STOP` в чате.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys

# ctypes.WinDLL есть только на Windows: модуль импортируется и в unit-тестах на
# других ОС (blocker_guard переиспользует функции чтения фокуса), поэтому
# win32 грузим условно, а вызовы без Windows дают понятную ошибку.
user32 = None
if os.name == "nt":
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except OSError:
        user32 = None

# Код выхода успешной CLI-команды, во время которой фокус всё-таки уехал.
FOCUS_CHANGED_EXIT = 90


def _user32():
    if user32 is None:
        raise OSError("Win32 user32 недоступен: функция поддерживается только на Windows")
    return user32


def foreground() -> int:
    """Только чтение: HWND текущего foreground-окна."""
    return int(_user32().GetForegroundWindow())


def title(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    _user32().GetWindowTextW(hwnd, buf, 512)
    return buf.value


def is_minimized(hwnd: int) -> bool:
    return bool(_user32().IsIconic(hwnd))


def cli_path() -> str:
    env = os.environ.get("UNITY_CLI")
    if env:
        return env
    default = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Unity", "bin", "unity.exe")
    return default if os.path.isfile(default) else "unity"


def main(argv: list[str]) -> int:
    # Старый флаг --no-restore принимается, но теперь возврата фокуса нет никогда.
    while argv and argv[0] == "--no-restore":
        argv = argv[1:]

    before = foreground()
    before_title = title(before)
    before_min = is_minimized(before)

    proc = subprocess.run(
        [cli_path(), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)

    after = foreground()
    changed = after != before
    minimized = is_minimized(before) and not before_min

    report = {
        "focus_before": before_title,
        "focus_after": title(after),
        "focus_changed": changed,
        "window_minimized": minimized,
        "restored": False,
        "restore_supported": False,
        "exit_code": proc.returncode,
    }
    print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
    if proc.returncode != 0:
        return proc.returncode
    return FOCUS_CHANGED_EXIT if (changed or minimized) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
