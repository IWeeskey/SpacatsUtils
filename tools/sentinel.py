#!/usr/bin/env python3
"""sentinel.py — метка сборки из артефакта.

Зачем: «тестирую то, что правил» — проверяемое утверждение, а не надежда. Исполнитель
или пайплайн пишет метку в артефакт (лог, файл, консоль), гейт читает её и сравнивает.

    tools/sentinel.py --log build.log [--expect <sha или метка>]
    tools/sentinel.py --file marker.txt

Метка ищется как `BUILD_LABEL: <значение>` (или `BuildLabel=`, `build-label:`), либо
весь файл считается меткой, если в нём одно слово.

Выход: JSON в stdout. Код 0 — метка найдена (и совпала), 1 — нет/не совпала, 2 — ошибка.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import emit, fail  # noqa: E402

LABEL_RE = re.compile(
    r"(?:BUILD[_-]?LABEL|BuildLabel|build[_-]label)\s*[:=]\s*([A-Za-z0-9._:-]+)",
    re.I,
)
SINGLE_TOKEN = re.compile(r"^[A-Za-z0-9._:-]+$")


def read_source(path: str | None) -> str:
    """Текст артефакта: файл или stdin."""
    if path:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    return sys.stdin.read()


def extract_label(text: str) -> tuple[str | None, str]:
    """Метка и способ, которым она найдена."""
    match = LABEL_RE.search(text)
    if match:
        return match.group(1), "marker"
    stripped = text.strip()
    if SINGLE_TOKEN.match(stripped):
        return stripped, "whole-file"
    return None, "absent"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Метка сборки из артефакта")
    parser.add_argument("--log", help="файл лога/артефакта (по умолчанию stdin)")
    parser.add_argument("--file", dest="file", help="файл, целиком содержащий метку")
    parser.add_argument("--expect", help="ожидаемая метка")
    args = parser.parse_args(argv)

    path = args.log or args.file
    try:
        text = read_source(path)
    except OSError as exc:
        return fail(f"не прочитать артефакт: {exc}")

    label, source = extract_label(text)
    matches = None if args.expect is None else (label == args.expect)
    payload = {
        "ok": label is not None and (matches is not False),
        "label": label,
        "source": source,
        "expected": args.expect,
        "matches_expected": matches,
    }
    if label is None:
        payload["error"] = "метка не найдена: нужен BUILD_LABEL: <значение> в артефакте"
    elif matches is False:
        payload["error"] = f"метка {label} не совпала с ожидаемой {args.expect}"
    return emit(payload, 0 if payload["ok"] else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
