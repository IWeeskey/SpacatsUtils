"""Общие функции CLI: корень проекта, конфиг, определение модуля по пути.

Только стандартная библиотека. Рассчитан на Python 3.8+.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

CONFIG_NAME = ".modular.json"
# Контракт модуля лежит вне его папки (`Docs/modules/Combat.md`), но принадлежит модулю:
# путь объявлен в шапке `CLAUDE.md` полем `contract`. Без этой привязки коммит «код +
# контракт вместе» невозможен — CLI видит контракт как файл вне модулей.
CONTRACT_LINE = re.compile(r"^\s*contract:\s*(?P<path>[^\s#]+)", re.M)

# Windows-консоль по умолчанию отдаёт cp1251: JSON и русские сообщения должны быть UTF-8,
# иначе потребитель (DSH, гейт, агент) видит мойибаке вместо текста.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


DEFAULTS = {
    "module_roots": ["Assets/Modules", "Modules", "modules", "src/modules"],
    "protected_branches": ["main", "dev"],
    "release_prefix": "release/",
    "task_branch_prefix": "tasks/",
    "max_file_mb": 40,
    "max_modules_per_task": 3,
    "test_results": "",
    "commands": {
        "build": "",
        "test": "",
        "lint": "",
        "api_snapshot": "",
    },
}


class Fatal(Exception):
    """Ошибка использования, а не провал проверки."""


def project_root(start: Path | None = None) -> Path:
    """Корень git-репозитория. Все пути в инструментах считаются от него."""
    start = (start or Path.cwd()).resolve()
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=start,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise Fatal(f"не git-репозиторий: {start}") from exc
    return Path(out.stdout.strip())


@dataclass
class Config:
    root: Path
    data: dict

    @property
    def module_roots(self) -> list[str]:
        return list(self.data["module_roots"])

    @property
    def protected(self) -> set[str]:
        return set(self.data["protected_branches"])

    @property
    def release_prefix(self) -> str:
        return str(self.data["release_prefix"])

    @property
    def task_prefix(self) -> str:
        return str(self.data["task_branch_prefix"])

    @property
    def max_file_mb(self) -> int:
        return int(self.data["max_file_mb"])

    @property
    def max_modules(self) -> int:
        return int(self.data["max_modules_per_task"])

    @property
    def commands(self) -> dict:
        return dict(self.data["commands"])

    def module_dirs(self) -> list[Path]:
        """Существующие корни модулей в порядке объявления."""
        found = []
        for rel in self.module_roots:
            path = self.root / rel
            if path.is_dir():
                found.append(path)
        return found

    @cached_property
    def contracts(self) -> dict[str, str]:
        """Путь публичного контракта → имя модуля (из поля `contract` в шапке)."""
        mapping: dict[str, str] = {}
        for root in self.module_dirs():
            for child in sorted(root.iterdir()):
                header = child / "CLAUDE.md"
                if not child.is_dir() or not header.is_file():
                    continue
                try:
                    text = header.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                match = CONTRACT_LINE.search(text)
                if match:
                    rel = match.group("path").strip("'\"")
                    mapping[rel.replace("\\", "/")] = child.name
        return mapping

    def module_for_path(self, rel_path: str) -> str | None:
        """Имя модуля — первый сегмент после корня модулей либо объявленный контракт."""
        rel_path = rel_path.replace("\\", "/")
        for root in self.module_roots:
            root = root.rstrip("/") + "/"
            if rel_path.startswith(root):
                rest = rel_path[len(root):]
                return rest.split("/")[0] if "/" in rest else None
        return self.contracts.get(rel_path)


def load_config(start: Path | None = None) -> Config:
    root = project_root(start)
    data = json.loads(json.dumps(DEFAULTS))  # глубокая копия
    path = root / CONFIG_NAME
    if path.is_file():
        try:
            overrides = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise Fatal(f"{CONFIG_NAME}: некорректный JSON: {exc}") from exc
        for key, value in overrides.items():
            if key == "commands" and isinstance(value, dict):
                data["commands"].update(value)
            else:
                data[key] = value
    return Config(root=root, data=data)


def emit(payload: dict, code: int = 0) -> int:
    """Единственный способ печатать результат: JSON в stdout."""
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return code


def fail(message: str, code: int = 2) -> int:
    """Ошибка использования — в stderr, чтобы не ломать JSON-потребителей."""
    print(f"✗ {message}", file=sys.stderr)
    return code


def run(cmd: list[str] | str, cwd: Path | None = None, check: bool = False) -> subprocess.CompletedProcess:
    """Запуск внешней команды без сюрпризов: всегда текст, никогда не падает молча."""
    shell = isinstance(cmd, str)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        shell=shell,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def git(*args: str, cwd: Path | None = None) -> str:
    proc = run(["git", *args], cwd=cwd)
    if proc.returncode != 0:
        raise Fatal(f"git {' '.join(args)}: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout.strip()


def ensure_gh_token() -> bool:
    """Положить GH_TOKEN в окружение, если его там нет.

    Почему так, а не `gh auth login --with-token`: на рабочих машинах токен из
    credential manager не имеет scope `read:org`, и gh такой логин отклоняет.
    Переменная окружения при этом не наследуется субагентам, поэтому каждый процесс
    (CLI, интегратор, менеджер) добирает токен сам — командой `git credential fill`.
    """
    if os.environ.get("GH_TOKEN", "").strip():
        return True
    try:
        proc = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return False
    if proc.returncode != 0:
        return False
    for line in proc.stdout.splitlines():
        if line.startswith("password="):
            token = line.split("=", 1)[1].strip()
            if token:
                os.environ["GH_TOKEN"] = token
                return True
    return False


def gh_available() -> bool:
    try:
        return run(["gh", "--version"]).returncode == 0
    except FileNotFoundError:
        return False
