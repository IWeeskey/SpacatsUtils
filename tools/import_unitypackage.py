#!/usr/bin/env python3
"""import_unitypackage.py — распаковка `.unitypackage` в проект.

Зачем: TMP Essential Resources поставляются архивом `.unitypackage`, а не папкой; класть
`Assets/TextMesh Pro` руками нельзя — потеряются метаданные и GUID пакета. Скрипт
раскладывает архив в проект идемпотентно: файл с тем же содержимым не перезаписывается.

    tools/import_unitypackage.py <путь к .unitypackage> [--project-root <каталог>]
    tools/import_unitypackage.py --tmp-essential [--project-root <каталог>]

Формат `.unitypackage` — tar.gz с каталогами по GUID: `pathname` — путь внутри проекта,
`asset` — содержимое файла (у каталогов его нет), `asset.meta` — метаданные.

Ответ в stdout:
    {"ok": true, "package": "...", "written": 2, "skipped": 1, "total": 3}

Код выхода: 0 — файлы разложены; 1 — сбой распаковки; 2 — ошибка использования,
в том числе путь вне `Assets/` или за пределы проекта.
"""
from __future__ import annotations

import argparse
import sys
import tarfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail  # noqa: E402

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
ASSET_PREFIX = "Assets/"
META_SUFFIX = ".meta"
MEMBER_NAMES = ("pathname", "asset", "asset.meta")
TMP_ESSENTIAL_NAME = "TMP Essential Resources.unitypackage"
PACKAGE_CACHE = Path("Library") / "PackageCache"


class UnpackFailure(Exception):
    """Сбой распаковки: архив не читается или файл не пишется (код 1)."""


def read_records(package: Path) -> list[dict]:
    """Записи архива — по словарю на GUID: `pathname`, `asset` и `asset.meta`."""
    records: dict[str, dict] = {}
    try:
        with tarfile.open(package, "r:gz") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                parts = PurePosixPath(member.name).parts
                if len(parts) != 2 or parts[1] not in MEMBER_NAMES:
                    # Служебные записи архива (PAX-заголовки и прочее) к содержимому пакета не относятся.
                    continue
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise UnpackFailure(f"не читается запись архива: {member.name}")
                records.setdefault(parts[0], {})[parts[1]] = extracted.read()
    except (tarfile.TarError, OSError) as exc:
        raise UnpackFailure(f"архив не читается: {package}: {exc}") from exc

    result: list[dict] = []
    for guid in sorted(records):
        record = records[guid]
        pathname = record.get("pathname")
        if pathname is None:
            raise UnpackFailure(f"запись {guid} без pathname")
        result.append(
            {
                "pathname": pathname.decode("utf-8", errors="replace"),
                "asset": record.get("asset"),
                "meta": record.get("asset.meta"),
            }
        )
    return result


def project_path(root: Path, pathname: str) -> Path:
    """Путь файла в проекте из `pathname`; путь вне `Assets/` или за пределы корня — ошибка (код 2)."""
    normalized = pathname.replace("\\", "/")
    if not normalized.startswith(ASSET_PREFIX):
        raise Fatal(f"путь в пакете должен начинаться с {ASSET_PREFIX}: {pathname}")
    rel = PurePosixPath(normalized)
    if rel.is_absolute() or ".." in rel.parts:
        raise Fatal(f"недопустимый путь в пакете: {pathname}")
    target = root.joinpath(*rel.parts).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise Fatal(f"путь выходит за пределы проекта: {pathname}")
    return target


def write_file(target: Path, content: bytes) -> bool:
    """Записать файл, только если его нет или содержимое другое; True — файл записан."""
    try:
        if target.is_file() and target.read_bytes() == content:
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    except OSError as exc:
        raise UnpackFailure(f"не удалось записать {target}: {exc}") from exc
    return True


def ensure_directory(target: Path) -> None:
    """Каталог пакета на диске; существующий каталог — не ошибка и не запись."""
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UnpackFailure(f"не удалось создать каталог {target}: {exc}") from exc


def unpack(package_arg: str, root: Path) -> dict:
    """Разложить пакет в проект; вернуть счётчики файлов для JSON-ответа."""
    package = Path(package_arg)
    if not package.is_file():
        raise Fatal(f"нет файла пакета: {package_arg}")

    records = read_records(package)
    # Пути проверяются все до записи: небезопасный путь не оставляет полураспакованный проект.
    plan = [(project_path(root, record["pathname"]), record) for record in records]

    written = 0
    skipped = 0
    for target, record in plan:
        if record["asset"] is None:
            ensure_directory(target)
        elif write_file(target, record["asset"]):
            written += 1
        else:
            skipped += 1

        if record["meta"] is None:
            continue
        meta_target = target.parent / (target.name + META_SUFFIX)
        if write_file(meta_target, record["meta"]):
            written += 1
        else:
            skipped += 1

    total = written + skipped
    print(
        f"распакован {package.name} в {root}: записано {written}, пропущено {skipped}, всего {total}",
        file=sys.stderr,
    )
    return {"ok": True, "package": package_arg, "written": written, "skipped": skipped, "total": total}


def find_tmp_essential(root: Path) -> Path:
    """Путь к TMP Essential Resources в кэше пакетов проекта (com.unity.ugui)."""
    cache = root / PACKAGE_CACHE
    if not cache.is_dir():
        raise Fatal(f"нет кэша пакетов: {cache}")
    matches = sorted(cache.glob(f"com.unity.ugui@*/Package Resources/{TMP_ESSENTIAL_NAME}"))
    if not matches:
        raise Fatal(
            f"не найден {TMP_ESSENTIAL_NAME} в {cache}; откройте проект в Unity, чтобы пакет ugui скачался"
        )
    return matches[0]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Распаковать .unitypackage в проект")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("package", nargs="?", help="путь к файлу .unitypackage")
    group.add_argument(
        "--tmp-essential",
        action="store_true",
        help="взять TMP Essential Resources из Library/PackageCache (com.unity.ugui)",
    )
    parser.add_argument(
        "--project-root",
        default=str(DEFAULT_ROOT),
        help="корень проекта (по умолчанию — каталог на уровень выше tools/)",
    )
    args = parser.parse_args(argv)

    root = Path(args.project_root).resolve()
    if not root.is_dir():
        return fail(f"нет каталога проекта: {args.project_root}")

    try:
        package = find_tmp_essential(root) if args.tmp_essential else Path(args.package)
        payload = unpack(str(package), root)
    except Fatal as exc:
        return fail(str(exc), 2)
    except UnpackFailure as exc:
        return fail(str(exc), 1)
    return emit(payload, 0)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
