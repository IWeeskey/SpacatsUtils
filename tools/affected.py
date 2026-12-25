#!/usr/bin/env python3
"""affected.py — какие модули затронуты правкой и какие зависят от них транзитивно.

Зачем: гейт и интегратор должны гонять тесты не всего проекта, а затронутых модулей и
тех, кто от них зависит (`uses` в шапке `CLAUDE.md`). Иначе либо тестим лишнее, либо
ломаем соседа молча.

    tools/affected.py [--base dev] [--files a.cs b.cs] [--all]

Выход: JSON в stdout. Код 0 — посчитано, 2 — ошибка использования.

Схема ответа:
    {"ok": true, "base": "dev", "files": [...], "changed_modules": [...],
     "affected_modules": [...], "uses": {"Combat": ["Core"]}}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail, git, load_config  # noqa: E402

YAML_BLOCK = re.compile(r"```ya?ml\s*\n(?P<body>.*?)```", re.S | re.I)
USES_LINE = re.compile(r"^\s*uses:\s*(?P<rest>.*)$", re.M)
MODULE_ID_LINE = re.compile(r"^\s*id:\s*(?P<value>[^\s#]+)", re.M)


def yaml_header(claude_md: Path) -> str:
    """Текст yaml-блока из шапки модуля: только он машиночитаемый."""
    try:
        text = claude_md.read_text(encoding="utf-8")
    except OSError:
        return ""
    match = YAML_BLOCK.search(text)
    return match.group("body") if match else text


def parse_uses(claude_md: Path) -> list[str]:
    """`uses` из шапки: и inline-список, и многострочный."""
    header = yaml_header(claude_md)
    match = USES_LINE.search(header)
    if match is None:
        return []
    rest = match.group("rest").strip()
    if rest.startswith("["):
        inner = rest.strip("[]").strip()
        return [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
    if rest and not rest.startswith("#"):
        return [rest.strip("'\"")]
    found: list[str] = []
    for line in header[match.end():].splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            found.append(stripped[2:].strip().strip("'\""))
        elif stripped and not stripped.startswith("#"):
            break
    return found


def known_modules(config) -> dict[str, Path]:
    """Все модули проекта: папка с `CLAUDE.md` внутри корня модулей."""
    modules: dict[str, Path] = {}
    for root in config.module_dirs():
        for child in sorted(root.iterdir()):
            if child.is_dir() and (child / "CLAUDE.md").is_file():
                modules[child.name] = child
    return modules


def module_ids(config) -> dict[str, str]:
    """Ключ — `id` модуля и его имя строчными, значение — имя папки.

    `uses` в шапке пишется **id-ами** (`uses: [core]`), а папки и имена модулей —
    с заглавной (`Core`). Без нормализации связь «Core → Combat, Hud» не находится,
    и гейт молча не проверяет зависимые модули.
    """
    aliases: dict[str, str] = {}
    for name, path in known_modules(config).items():
        header = yaml_header(path / "CLAUDE.md")
        match = MODULE_ID_LINE.search(header)
        aliases[name.lower()] = name
        if match:
            aliases[match.group("value").strip("'\"").lower()] = name
    return aliases


def resolve_uses(deps: list[str], aliases: dict[str, str]) -> list[str]:
    """`uses` из шапки → имена модулей; неизвестный id остаётся как есть."""
    return [aliases.get(dep.lower(), dep) for dep in deps]


def changed_files(config, base: str | None, files: list[str] | None) -> list[str]:
    """Файлы правки: явный список либо diff против merge-base с базой."""
    if files:
        return [f.replace("\\", "/") for f in files]
    if base:
        proc_base = f"origin/{base}"
        if git_ok(["merge-base", proc_base, "HEAD"], config.root):
            out = git("diff", "--name-only", f"{proc_base}...HEAD", cwd=config.root)
        else:
            out = git("diff", "--name-only", base, cwd=config.root)
    else:
        out = git("diff", "--name-only", "HEAD", cwd=config.root)
    return [line.replace("\\", "/") for line in out.splitlines() if line.strip()]


def git_ok(args: list[str], cwd: Path) -> bool:
    from modular_common import run

    return run(["git", *args], cwd=cwd).returncode == 0


def compute(config, files: list[str]) -> dict:
    """Затронутые модули и транзитивное замыкание зависимых."""
    modules = known_modules(config)
    aliases = module_ids(config)
    uses = {
        name: resolve_uses(parse_uses(path / "CLAUDE.md"), aliases)
        for name, path in modules.items()
    }

    changed = sorted({m for m in (config.module_for_path(f) for f in files) if m})
    affected = set(changed)
    # Зависимые: модуль зависит от затронутого => его тоже проверяем.
    changed_any = True
    while changed_any:
        changed_any = False
        for name, deps in uses.items():
            if name in affected:
                continue
            if any(dep in affected for dep in deps):
                affected.add(name)
                changed_any = True
    return {
        "changed_modules": changed,
        "affected_modules": sorted(affected),
        "uses": {name: deps for name, deps in uses.items() if deps},
        "files": files,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Затронутые модули и зависимые")
    parser.add_argument("--base", help="база сравнения (по умолчанию — рабочий каталог против HEAD)")
    parser.add_argument("--files", nargs="*", help="явный список файлов вместо git diff")
    parser.add_argument("--all", action="store_true", help="считать затронутыми все модули")
    args = parser.parse_args(argv)

    try:
        config = load_config()
    except Fatal as exc:
        return fail(str(exc))

    try:
        files = changed_files(config, args.base, args.files)
    except Fatal as exc:
        return fail(str(exc))

    result = compute(config, [] if args.all else files)
    if args.all:
        result["changed_modules"] = sorted(known_modules(config))
        result["affected_modules"] = result["changed_modules"]
    payload = {"ok": True, "base": args.base, **result}
    return emit(payload)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
