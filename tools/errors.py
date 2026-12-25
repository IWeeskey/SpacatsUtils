#!/usr/bin/env python3
"""errors.py — ошибки компиляции и тестов в структурном виде, с раскладкой по модулям.

Зачем: агент не видит консоль редактора. Вместо «посмотри лог» он получает
[{module, file, line, code, message, severity}] и 10 строк вместо 5000.

    tools/errors.py --log <файл> [--format auto|unity|msbuild|pytest]
    <команда сборки> 2>&1 | tools/errors.py

Выход: JSON в stdout. Код 0 — ошибок нет, 1 — есть ошибки, 2 — ошибка использования.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail, load_config  # noqa: E402

# Unity: Assets/Modules/Combat/Foo.cs(12,34): error CS1002: ; expected
UNITY = re.compile(
    r"^(?P<file>[^()\s][^()]*?\.(?:cs|hlsl|compute|shader|asmdef))\("
    r"(?P<line>\d+),(?P<col>\d+)\):\s*(?P<severity>error|warning)\s+"
    r"(?P<code>[A-Za-z]+[0-9]+):\s*(?P<message>.*)$",
    re.IGNORECASE,
)
# Roslyn/MSBuild вариант с двоеточием: Assets/Foo.cs:12: error CS1002: ...
# В части пути допускаем двоеточия (диск Windows), поэтому якоримся на ".cs:<line>:"
COLON = re.compile(
    r"^(?P<file>.+?\.(?:cs|hlsl|compute|shader)):"
    r"(?P<line>\d+):\s*(?P<severity>error|warning)\s+"
    r"(?P<code>[A-Za-z]+[0-9]+):\s*(?P<message>.*)$",
    re.IGNORECASE,
)
# Тест-раннеры и прочие инструменты: ERROR: message, error CS2001: message
GENERIC = re.compile(
    r"^(?P<severity>error|fatal)(?::|\s+)\s*(?P<code>[A-Za-z]+[0-9]+)?:?\s*(?P<message>.+)$",
    re.IGNORECASE,
)
# Unity сам пишет причины падения батча
UNITY_FATAL = re.compile(r"^(?P<message>(?:Aborting batchmode|Scripts have compiler errors).*)$", re.IGNORECASE)


def normalize_path(raw: str, root: Path) -> str:
    """Приводим путь к виду относительно корня проекта, с прямыми слэшами."""
    raw = raw.strip().strip('"').replace("\\", "/")
    marker = raw.find("Assets/")
    if marker > 0:
        raw = raw[marker:]
    try:
        return str((root / raw).resolve().relative_to(root.resolve())).replace("\\", "/")
    except (ValueError, OSError):
        return raw


def parse_line(line: str, root: Path) -> dict | None:
    for pattern in (UNITY, COLON):
        match = pattern.match(line)
        if match:
            return {
                "file": normalize_path(match.group("file"), root),
                "line": int(match.group("line")),
                "column": int(match.groupdict().get("col") or 0),
                "severity": match.group("severity").lower(),
                "code": match.group("code").upper(),
                "message": match.group("message").strip(),
            }

    match = GENERIC.match(line)
    if match:
        return {
            "file": None,
            "line": None,
            "column": 0,
            "severity": match.group("severity").lower(),
            "code": (match.group("code") or "").upper() or None,
            "message": match.group("message").strip(),
        }

    match = UNITY_FATAL.match(line)
    if match:
        return {
            "file": None,
            "line": None,
            "column": 0,
            "severity": "fatal",
            "code": None,
            "message": match.group("message").strip(),
        }
    return None


def collect(text: str, root: Path) -> list[dict]:
    seen: set[tuple] = set()
    items: list[dict] = []
    for line in text.splitlines():
        parsed = parse_line(line, root)
        if parsed is None:
            continue
        key = (parsed["file"], parsed["line"], parsed["column"], parsed["code"], parsed["message"])
        if key in seen:
            continue
        seen.add(key)
        items.append(parsed)
    return items


def group_by_module(items: list[dict], config) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for item in items:
        module = config.module_for_path(item["file"]) if item["file"] else None
        item["module"] = module
        grouped.setdefault(module or "(outside modules)", []).append(item)
    return grouped


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Ошибки сборки и тестов → JSON по модулям")
    parser.add_argument("--log", help="файл лога; без него читаем stdin")
    parser.add_argument("--format", default="auto", choices=["auto", "unity", "msbuild", "pytest"])
    parser.add_argument("--limit", type=int, default=200, help="максимум записей в ответе")
    args = parser.parse_args(argv)

    try:
        config = load_config()
    except Fatal as exc:
        return fail(str(exc))

    if args.log:
        path = Path(args.log)
        if not path.is_file():
            return fail(f"нет файла лога: {path}")
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        text = sys.stdin.read()

    items = collect(text, config.root)
    errors = [i for i in items if i["severity"] in ("error", "fatal")]
    warnings = [i for i in items if i["severity"] == "warning"]

    payload = {
        "ok": not errors,
        "counts": {"errors": len(errors), "warnings": len(warnings)},
        "by_module": {m: len(v) for m, v in group_by_module(errors, config).items()},
        "errors": errors[: args.limit],
        "warnings": warnings[: args.limit],
    }
    return emit(payload, 0 if not errors else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
