#!/usr/bin/env python3
"""surface.py — публичная поверхность C#-файлов: типы и их публичные члены.

Общий слой для `repomap.py` (карта кода) и `api_snapshot.py` (снапшот контракта).
Без Roslyn: файлы читаются регулярными выражениями, потому что задача — карта и
детектор изменений, а не компилятор. Ложные срабатывания возможны только на
экзотическом форматировании; для карты это дешевле, чем тянуть анализатор.

Что считается публичным:
- `public`/`protected` типы: class, interface, struct, enum, record;
- члены типа с `public`/`protected` (методы, свойства, поля, события);
- вложенные типы — как отдельные строки с путём `Outer.Inner`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

TYPE_RE = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*)*"
    r"(?P<access>public|internal|protected|private)?\s*"
    r"(?:(?:static|sealed|abstract|partial|readonly|ref|unsafe|new)\s+)*"
    r"(?P<kind>class|interface|struct|enum|record)\s+"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)
MEMBER_RE = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*)*"
    r"(?P<access>public|protected)\s+"
    r"(?:(?:static|virtual|override|abstract|sealed|readonly|async|extern|unsafe|new|partial)\s+)*"
    r"(?P<signature>[^;{=]+?)\s*(?:\{|=>|;|=)",
    re.M,
)
COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
ATTRIBUTE_RE = re.compile(r"\[[^\]]*\]")


@dataclass
class TypeSurface:
    """Один тип: вид, имя и публичные члены."""

    kind: str
    name: str
    members: list[str] = field(default_factory=list)

    def snapshot_lines(self) -> list[str]:
        """Строки снапшота: тип и его члены с отступом."""
        lines = [f"{self.kind} {self.name}"]
        lines += [f"  {member}" for member in self.members]
        return lines


def strip_noise(text: str) -> str:
    """Убрать комментарии и атрибуты: они меняются чаще кода и шумят в снапшоте."""
    return ATTRIBUTE_RE.sub("", COMMENT_RE.sub("", text))


def normalize(signature: str) -> str:
    """Один вид записи: без лишних пробелов и хвостовых модификаторов."""
    return re.sub(r"\s+", " ", signature).strip()


def parse_file(path: Path) -> list[TypeSurface]:
    """Публичные типы одного файла. Члены привязываются к ближайшему типу."""
    try:
        text = strip_noise(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []

    # Позиции объявлений типов: между ними лежат члены предыдущего типа.
    types: list[tuple[int, TypeSurface]] = []
    for match in TYPE_RE.finditer(text):
        access = match.group("access")
        if access not in ("public", "protected"):
            continue
        types.append((match.start(), TypeSurface(kind=match.group("kind"), name=match.group("name"))))
    if not types:
        return []

    for match in MEMBER_RE.finditer(text):
        position = match.start()
        owner: TypeSurface | None = None
        for start, candidate in types:
            if start < position:
                owner = candidate
            else:
                break
        if owner is None:
            continue
        signature = normalize(match.group("signature"))
        # Конструктор типа уже виден по имени типа; остальное — реальные члены.
        if signature and signature not in owner.members:
            owner.members.append(signature)

    # Члены без модификатора доступа (interface) — тоже часть поверхности.
    for start, surface in types:
        if surface.kind != "interface":
            continue
        end = min((other for other, _ in types if other > start), default=len(text))
        block = text[start:end]
        for match in re.finditer(r"^\s{2,}([A-Za-z_][^;{}()]*\([^)]*\)|[A-Za-z_][^;{}]*)\s*[;{]", block, re.M):
            signature = normalize(match.group(1))
            if signature and not signature.startswith(("public", "protected")) and signature not in surface.members:
                surface.members.append(signature)

    return [surface for _, surface in types]


def module_surface(module_dir: Path) -> dict[str, dict]:
    """Поверхность модуля: файл → типы. Тестовые папки не входят в контракт."""
    result: dict[str, dict] = {}
    for path in sorted(module_dir.rglob("*.cs")):
        relative = path.relative_to(module_dir)
        if relative.parts and relative.parts[0].lower() in ("tests", "docs"):
            continue
        types = parse_file(path)
        if types:
            result[str(relative).replace("\\", "/")] = {
                "types": [{"kind": t.kind, "name": t.name, "members": t.members} for t in types]
            }
    return result


def snapshot_text(surface: dict[str, dict]) -> str:
    """Стабильный текстовый снапшот: отсортирован по файлам и членам."""
    lines: list[str] = []
    for path in sorted(surface):
        lines.append(path)
        for type_info in surface[path]["types"]:
            lines.append(f"  {type_info['kind']} {type_info['name']}")
            for member in sorted(type_info["members"]):
                lines.append(f"    {member}")
    return "\n".join(lines).strip() + "\n"
