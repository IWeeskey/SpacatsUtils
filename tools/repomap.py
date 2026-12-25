#!/usr/bin/env python3
"""repomap.py — карта кода под бюджет токенов.

Зачем: менеджеру нужно понимать, что где лежит, не читая код. Карта собирается из
шапок `CLAUDE.md` и публичной поверхности C# (см. `surface.py`), сортируется по
значимости и обрезается до бюджета.

    tools/repomap.py [--tokens 800] [--focus Combat] [--json]

Выход: JSON в stdout. Код 0 — карта собрана, 2 — ошибка использования.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from affected import known_modules, module_ids, parse_uses, resolve_uses  # noqa: E402
from modular_common import Fatal, emit, fail, load_config  # noqa: E402
from surface import module_surface  # noqa: E402

CHARS_PER_TOKEN = 4


def module_size(module_dir: Path) -> int:
    """Грубый объём кода: байты всех .cs, без тестов."""
    total = 0
    for path in module_dir.rglob("*.cs"):
        relative = path.relative_to(module_dir)
        if relative.parts and relative.parts[0].lower() in ("tests", "docs"):
            continue
        total += path.stat().st_size
    return total


def build_map(config, focus: str | None) -> list[dict]:
    """Карта модулей: шапка, связи, типы и публичные члены."""
    modules = known_modules(config)
    # `uses` пишется id-ами (`core`), а модули называются по папкам (`Core`).
    aliases = module_ids(config)
    entries = []
    for name in sorted(modules):
        module_dir = modules[name]
        uses = resolve_uses(parse_uses(module_dir / "CLAUDE.md"), aliases)
        surface = module_surface(module_dir)
        types = []
        for path in sorted(surface):
            for type_info in surface[path]["types"]:
                types.append(
                    {
                        "file": path,
                        "kind": type_info["kind"],
                        "name": type_info["name"],
                        "members": type_info["members"],
                    }
                )
        entries.append(
            {
                "module": name,
                "path": str(module_dir.relative_to(config.root)).replace("\\", "/"),
                "uses": uses,
                "bytes": module_size(module_dir),
                "types": types,
            }
        )

    if focus:
        # Фокус можно задать и id-ом (`combat`), и именем папки (`Combat`).
        start = aliases.get(focus.lower(), focus)
        by_name = {entry["module"]: entry for entry in entries}
        # Зависимости фокуса — вперёд по `uses`.
        deps: set[str] = set()
        stack = [start]
        while stack:
            current = stack.pop()
            for dep in by_name.get(current, {}).get("uses", []):
                if dep != start and dep not in deps:
                    deps.add(dep)
                    stack.append(dep)
        # Зависимые — назад по `uses`: кто (транзитивно) собирается с фокусом.
        dependents: set[str] = set()
        changed = True
        while changed:
            changed = False
            for entry in entries:
                name = entry["module"]
                if name == start or name in dependents:
                    continue
                if any(dep == start or dep in dependents for dep in entry["uses"]):
                    dependents.add(name)
                    changed = True
        wanted = {start} | deps | dependents
        entries = [entry for entry in entries if entry["module"] in wanted]
    return entries


def render(entries: list[dict], budget: int) -> dict:
    """Уложить карту в бюджет: сначала шапки, потом типы, потом члены."""
    lines: list[str] = []
    used = 0

    def add(text: str) -> bool:
        nonlocal used
        cost = len(text) // CHARS_PER_TOKEN + 1
        if used + cost > budget:
            return False
        lines.append(text)
        used += cost
        return True

    for entry in entries:
        header = f"{entry['module']} ({entry['path']}) uses={entry['uses'] or '-'}"
        if not add(header):
            break
        for type_info in entry["types"]:
            if not add(f"  {type_info['kind']} {type_info['name']} — {type_info['file']}"):
                break
            for member in type_info["members"]:
                if not add(f"    {member}"):
                    break

    return {
        "tokens": used,
        "budget": budget,
        "text": "\n".join(lines),
        "modules": [
            {
                "module": entry["module"],
                "path": entry["path"],
                "uses": entry["uses"],
                "types": len(entry["types"]),
                "bytes": entry["bytes"],
            }
            for entry in entries
        ],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Карта кода под бюджет токенов")
    parser.add_argument("--tokens", type=int, default=800, help="бюджет в токенах (грубо)")
    parser.add_argument("--focus", help="модуль в фокусе: он, его зависимости и зависимые")
    parser.add_argument("--json", action="store_true", help="оставить только JSON без текста карты")
    args = parser.parse_args(argv)

    if args.tokens < 100:
        return fail("--tokens должен быть >= 100: карта на 50 токенов бесполезна")

    try:
        config = load_config()
    except Fatal as exc:
        return fail(str(exc))

    entries = build_map(config, args.focus)
    if not entries:
        return fail(f"нет модулей: проверь module_roots в .modular.json")
    payload = {"ok": True, **render(entries, args.tokens)}
    if args.json:
        payload.pop("text", None)
    return emit(payload)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
