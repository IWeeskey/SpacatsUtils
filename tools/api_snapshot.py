#!/usr/bin/env python3
"""api_snapshot.py — публичная поверхность модуля и её дрейф.

Зачем: случайное изменение контракта должно ловиться до ревью. Снапшот лежит в
`api/<Module>.txt` и коммитится вместе с модулем; `--check` падает, если поверхность
разошлась с файлом.

    tools/api_snapshot.py --write [--module Combat ...]
    tools/api_snapshot.py --check

Выход: JSON в stdout. Код 0 — совпадает/записано, 1 — дрейф, 2 — ошибка использования.
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from affected import known_modules  # noqa: E402
from modular_common import Fatal, emit, fail, load_config  # noqa: E402
from surface import module_surface, snapshot_text  # noqa: E402

DEFAULT_DIR = "api"


def snapshot_path(config, module: str, directory: str) -> Path:
    """Файл снапшота: `api/<Module>.txt` в корне проекта."""
    return config.root / directory / f"{module}.txt"


def diff_lines(old: str, new: str) -> dict:
    """Короткий диф для отчёта: только добавленные и удалённые строки."""
    added, removed = [], []
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:].strip())
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:].strip())
    return {"added": added[:20], "removed": removed[:20], "added_count": len(added), "removed_count": len(removed)}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Снапшот публичной поверхности модуля")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="записать снапшот")
    mode.add_argument("--check", action="store_true", help="проверить, что снапшот совпадает")
    parser.add_argument("--module", action="append", help="ограничить модулями (можно повторять)")
    parser.add_argument("--dir", default=DEFAULT_DIR, help=f"каталог снапшотов (по умолчанию {DEFAULT_DIR})")
    args = parser.parse_args(argv)

    try:
        config = load_config()
    except Fatal as exc:
        return fail(str(exc))

    modules = known_modules(config)
    wanted = args.module or sorted(modules)
    unknown = [name for name in wanted if name not in modules]
    if unknown:
        return fail(f"нет таких модулей: {', '.join(unknown)}")

    checks = []
    for name in wanted:
        current = snapshot_text(module_surface(modules[name]))
        path = snapshot_path(config, name, args.dir)
        previous = path.read_text(encoding="utf-8") if path.is_file() else ""
        changed = previous != current

        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(current, encoding="utf-8")
            checks.append({"module": name, "ok": True, "written": True, "changed": changed})
            continue

        entry = {
            "module": name,
            "ok": not changed,
            "path": str(path.relative_to(config.root)).replace("\\", "/"),
            "missing": not path.is_file(),
        }
        if changed:
            entry["diff"] = diff_lines(previous, current)
        checks.append(entry)

    payload = {"ok": all(check["ok"] for check in checks), "mode": "write" if args.write else "check", "checks": checks}
    return emit(payload, 0 if payload["ok"] else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
