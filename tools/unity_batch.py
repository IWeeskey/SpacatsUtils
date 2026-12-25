#!/usr/bin/env python3
"""unity_batch.py — скрытый запуск процессов (Unity batchmode) без активируемого окна.

Зачем: обычный `Unity.exe -batchmode ...` на Windows кратковременно показывает окно и
забирает фокус у пользователя. `STARTUPINFO` с `STARTF_USESHOWWINDOW` + `SW_HIDE` прячет
окно: замер FocusLogger подтвердил, что фокус при таком запуске не меняется.

Применение из `.modular.json`:

    "build": "python tools/unity_batch.py \"C:\\...\\Unity.exe\" -batchmode -nographics -quit -projectPath . -logFile -"

Или вручную:

    python tools/unity_batch.py --timeout 600 "C:/.../Unity.exe" -batchmode -nographics -quit -projectPath . -logFile -
    python tools/unity_batch.py --cwd C:/project "C:/.../Unity.exe" -batchmode ...

Код выхода — код процесса; 124 — таймаут (процесс и его дерево остановлены),
127 — команда не найдена. Для вызова из Python: `run_hidden`, `popen_hidden`,
`hide_window` и `kill_process_tree`. На не-Windows запуск обычный, без STARTUPINFO.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

TIMEOUT_CODE = 124

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def hide_window(startupinfo=None):
    """STARTUPINFO со скрытым окном для Windows; на других ОС возвращает None."""
    if os.name != "nt":
        return startupinfo
    info = startupinfo or subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return info


def hidden_startupinfo():
    """Готовый STARTUPINFO: окно процесса не показывается и не активируется."""
    return hide_window()


def popen_hidden(args, cwd=None, stdin=None, stdout=None, stderr=None, env=None, **kwargs):
    """Popen со скрытым окном. На Windows добавляет STARTUPINFO, если он не задан."""
    args = [str(arg) for arg in args]
    if "startupinfo" not in kwargs:
        info = hidden_startupinfo()
        if info is not None:
            kwargs["startupinfo"] = info
    return subprocess.Popen(
        args,
        cwd=str(cwd) if cwd else None,
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        env=env,
        **kwargs,
    )


def kill_process_tree(proc) -> None:
    """Остановить процесс и его потомков: у Unity на Windows есть дочерние процессы."""
    if proc.poll() is None:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    check=False,
                )
            except OSError:
                # Без taskkill потомков не найти, но сам процесс добьём ниже.
                pass
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
    try:
        proc.wait(timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        pass


def run_hidden(args, cwd=None, timeout=None, stdin=None, stdout=None, stderr=None, env=None) -> int:
    """Запустить команду скрыто и дождаться завершения. Возвращает код выхода."""
    try:
        proc = popen_hidden(args, cwd=cwd, stdin=stdin, stdout=stdout, stderr=stderr, env=env)
    except FileNotFoundError:
        print(f"✗ не найдена команда: {args[0]}", file=sys.stderr)
        return 127
    except OSError as exc:
        print(f"✗ не удалось запустить {args[0]}: {exc}", file=sys.stderr)
        return 126

    try:
        if timeout and timeout > 0:
            return proc.wait(timeout=timeout)
        return proc.wait()
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        print(f"✗ таймаут {timeout} с: {' '.join(map(str, args))}", file=sys.stderr)
        return TIMEOUT_CODE
    except KeyboardInterrupt:
        kill_process_tree(proc)
        raise


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Скрытый запуск команды (Unity batchmode без окна и фокуса)")
    parser.add_argument("--timeout", type=int, default=0, help="Таймаут, секунды; 0 — без таймаута")
    parser.add_argument("--cwd", help="Рабочий каталог процесса")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Команда и её аргументы")
    args = parser.parse_args(argv)

    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("✗ не задана команда: python tools/unity_batch.py <exe> [аргументы...]", file=sys.stderr)
        return 2

    cwd = Path(args.cwd).resolve() if args.cwd else None
    return run_hidden(
        command,
        cwd=cwd,
        timeout=args.timeout or None,
        stdin=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
