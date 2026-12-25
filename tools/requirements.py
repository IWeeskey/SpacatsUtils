#!/usr/bin/env python3
"""requirements.py — сверка `Docs/requirements.md` с реальными файлами проекта.

Зачем: «на чём собирать» — это факт из lock-файлов, а не память модели. Документ
объявляет версии, скрипт проверяет их по `ProjectVersion.txt`, `packages-lock.json`,
`.nvmrc`, `.python-version`.

    tools/requirements.py [--file Docs/requirements.md] [--run-verify]

Выход: JSON в stdout. Код 0 — совпадает, 1 — расхождение, 2 — ошибка использования.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail, load_config, run  # noqa: E402

YAML_BLOCK = re.compile(r"```ya?ml\s*\n(?P<body>.*?)```", re.S | re.I)
KEY_LINE = re.compile(r"^\s{2,}(?P<key>[a-z_]+):\s*(?P<value>.*)$")
EDITOR_VERSION = re.compile(r"^m_EditorVersion:\s*(\S+)", re.M)


def parse_requires(text: str) -> dict:
    """Плоский `requires:` из yaml-блока документа."""
    block = YAML_BLOCK.search(text)
    if block is None:
        raise Fatal("в документе нет yaml-блока с requires")
    body = block.group("body")
    values: dict[str, str] = {}
    for line in body.splitlines():
        match = KEY_LINE.match(line)
        if match:
            values[match.group("key")] = match.group("value").strip().strip("'\"")
    return values


def clean(value: str) -> str | None:
    """`null`, `—`, пустая строка — это «не задано»."""
    if value in ("", "null", "None", "~", "—", "-"):
        return None
    return value


def normalized(version: str) -> str:
    """`v22.11.0` и `22.11.0` — одна версия."""
    return version.strip().lstrip("v")


def check(name: str, ok: bool, expected: object, actual: object) -> dict:
    return {"name": name, "ok": ok, "expected": expected, "actual": actual}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Сверка требований проекта с файлами")
    parser.add_argument("--file", default="Docs/requirements.md")
    parser.add_argument("--run-verify", action="store_true", help="выполнить команду verify")
    args = parser.parse_args(argv)

    try:
        config = load_config()
        path = config.root / args.file
        if not path.is_file():
            return fail(f"нет файла требований: {args.file}")
        requires = parse_requires(path.read_text(encoding="utf-8"))
    except Fatal as exc:
        return fail(str(exc))

    stack = clean(requires.get("stack", "")) or ""
    checks: list[dict] = []

    engine = clean(requires.get("engine_version", ""))
    if stack == "unity":
        version_file = config.root / "ProjectSettings" / "ProjectVersion.txt"
        actual = None
        if version_file.is_file():
            match = EDITOR_VERSION.search(version_file.read_text(encoding="utf-8", errors="replace"))
            actual = match.group(1) if match else None
        checks.append(check("engine_version", actual == engine, engine, actual))
    elif stack in ("node", "python"):
        marker = ".nvmrc" if stack == "node" else ".python-version"
        marker_file = config.root / marker
        actual = normalized(marker_file.read_text(encoding="utf-8")) if marker_file.is_file() else None
        checks.append(check("engine_version", actual == normalized(engine or ""), engine, actual))
    elif stack == "dotnet":
        global_json = config.root / "global.json"
        actual = None
        if global_json.is_file():
            try:
                actual = json.loads(global_json.read_text(encoding="utf-8")).get("sdk", {}).get("version")
            except json.JSONDecodeError:
                actual = None
        checks.append(check("engine_version", actual == engine, engine, actual))

    lock = clean(requires.get("package_lock", ""))
    if lock:
        lock_path = config.root / lock
        checks.append(check("package_lock", lock_path.is_file(), lock, "есть" if lock_path.is_file() else "нет"))

    for key in ("python", "node"):
        declared = clean(requires.get(key, ""))
        if declared is None:
            continue
        marker = ".python-version" if key == "python" else ".nvmrc"
        marker_file = config.root / marker
        actual = normalized(marker_file.read_text(encoding="utf-8")) if marker_file.is_file() else None
        checks.append(check(key, actual == normalized(declared), declared, actual))

    verify = clean(requires.get("verify", ""))
    if verify:
        if args.run_verify:
            proc = run(verify, cwd=config.root)
            checks.append(check("verify", proc.returncode == 0, verify, proc.returncode))
        else:
            checks.append({"name": "verify", "ok": True, "expected": verify, "actual": "не запускалась (--run-verify)"})

    payload = {
        "ok": all(item["ok"] for item in checks),
        "file": args.file,
        "stack": stack or None,
        "checks": checks,
    }
    return emit(payload, 0 if payload["ok"] else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
