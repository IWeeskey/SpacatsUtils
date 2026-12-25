#!/usr/bin/env python
"""Логика git-хуков: pre-commit, commit-msg, pre-push.

Запускается обёртками из .githooks/{pre-commit,commit-msg,pre-push},
которые сами выбирают интерпретатор (python3 или python).

    checks.py pre_commit
    checks.py commit_msg <файл-сообщения>
    checks.py pre_push

Обход осознанного случая: SKIP_HOOKS=1 git commit ...
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

MAX_MB = int(os.environ.get("MAX_FILE_MB", "40"))
PROTECTED = {"main", "dev"}
BLOCKED_PREFIXES = ("Library/", "Temp/", "Logs/", "obj/", "UserSettings/", "Build/", "TestResults/")

MAX_HEADER = 100
HEADER = re.compile(
    r"^#\d+(?:,#\d+)* (feature|fix|refactor|perf|docs|test|build|chore)"
    r"\([A-Za-z0-9/_.-]+(?:,[A-Za-z0-9/_.-]+)*\): .+"
)
FORBIDDEN = ("co-authored-by", "co-author", "signed-off-by", "reviewed-by")


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], capture_output=True, text=True)
    return out.stdout.strip()


def skip() -> bool:
    if os.environ.get("SKIP_HOOKS") == "1":
        print("! SKIP_HOOKS=1: проверки пропущены", file=sys.stderr)
        return True
    return False


def check_branch(errors: list[str]) -> None:
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch in PROTECTED:
        errors.append(f"прямой коммит в {branch} запрещён — работай в отдельной ветке партии")


def staged_entries() -> list[tuple[str, str]]:
    """Пары (статус, путь) из индекса; у переименований берём новый путь."""
    parts = [p for p in git("diff", "--cached", "--name-status", "-z").split("\0") if p]
    entries: list[tuple[str, str]] = []
    index = 0
    while index + 1 < len(parts):
        status = parts[index]
        if status[:1] in ("R", "C") and index + 2 < len(parts):
            entries.append((status, parts[index + 2]))
            index += 3
        else:
            entries.append((status, parts[index + 1]))
            index += 2
    return entries


def tracked(path: str) -> bool:
    """Файл отслеживается git — в индекс его уже добавили или он был в HEAD."""
    done = subprocess.run(["git", "ls-files", "--error-unmatch", path], capture_output=True)
    return done.returncode == 0


def check_files(errors: list[str]) -> None:
    entries = staged_entries()
    staged = {path for _, path in entries}
    for _, path in entries:
        if path.startswith(BLOCKED_PREFIXES):
            errors.append(f"{path}: путь исключён, добавь его в .gitignore")
            continue
        size = int(git("cat-file", "-s", f":{path}") or 0)
        if size > MAX_MB * 1024 * 1024:
            errors.append(f"{path}: {size / 1048576:.1f} MB > {MAX_MB} MB — в LFS или не коммить")
        # `.meta` — правило Unity: только ассеты под Assets/. Скрипты и пробники
        # вне Assets/ (tools/, test/, probes) живут без .meta и не должны блокироваться.
        if path.startswith("Assets/") and path.endswith(".cs"):
            meta = f"{path}.meta"
            if meta not in staged and not tracked(meta):
                errors.append(f"{path}: нет {meta} — .cs под Assets/ коммитится только вместе с .meta")


def pre_commit() -> int:
    errors: list[str] = []
    check_branch(errors)
    check_files(errors)
    if errors:
        print("", file=sys.stderr)
        for e in errors:
            print(f"✗ {e}", file=sys.stderr)
        print("", file=sys.stderr)
        return 1
    return 0


def is_merge_commit(head: str) -> bool:
    """Merge-коммит собирает git, а не автор: формат задачи к нему не применим.

    Признак — `MERGE_HEAD` в процессе `git merge` либо заголовок `Merge ...` (коммит уже
    в истории). Без этого исключения обратный перенос линии в `dev` не проходит хук:
    у merge-коммита нет ни `#<issue>`, ни `Task:`.
    """
    if git("rev-parse", "--verify", "--quiet", "MERGE_HEAD"):
        return True
    return head.startswith("Merge ")


def commit_msg(path: str) -> int:
    text = open(path, encoding="utf-8").read()
    lines = text.splitlines()
    head = lines[0] if lines else ""
    body = "\n".join(l for l in lines[1:] if not l.startswith("#")).strip()

    if is_merge_commit(head):
        # Запрет соавторства действует и на merge: остальной формат — только для авторских.
        if any(trailer in text.lower() for trailer in FORBIDDEN):
            return fail("соавторство и подписи запрещены: убери трейлеры")
        return 0

    if not HEADER.match(head):
        return fail("формат: #<N>,#<M> <type>(<module>,<module>): <что> — тип полным словом")
    if len(head) > MAX_HEADER:
        return fail(f"заголовок {len(head)} > {MAX_HEADER} символов")
    if "Task: #" not in text:
        return fail("нет трейлера Task: #<issue>")
    lowered = text.lower()
    for trailer in FORBIDDEN:
        if trailer in lowered:
            return fail(f"трейлер «{trailer}» запрещён: коммиты без соавторов и подписей")
    kind = head.split("(")[0].split(" ")[1]
    if kind in ("feature", "fix") and len(body) < 20:
        return fail("пустое тело: опиши проблему, блоки по модулям и проверки")
    return 0


def is_zero(sha: str) -> bool:
    return bool(sha) and set(sha) == {"0"}


def branch_name(ref: str) -> str:
    """Имя ветки из полного ref; совместимо с Python 3.8."""
    prefix = "refs/heads/"
    return ref[len(prefix):] if ref.startswith(prefix) else ref


def blocked_ref(ref: str, remote_sha: str) -> bool:
    """Защищённые ветки: обновление и удаление запрещены.

    Исключение — `release/<x.y>` при создании (в remote ветки ещё нет): заморозка линии
    и есть первый push. Дальше в линию правки едут только PR-ами, как и в `dev`.
    """
    branch = branch_name(ref)
    if branch in PROTECTED:
        return True
    if branch.startswith("release/"):
        return not is_zero(remote_sha)
    return False


def pre_push() -> int:
    """Проверяем то, что реально уходит в remote, а не текущий HEAD.

    Git передаёт в stdin строки `<local ref> <local sha> <remote ref> <remote sha>`.
    Ветки не удаляются вообще: имя ветки — часть истории (diff «ветка против dev»,
    ссылки из issue). Раньше хук смотрел на текущий HEAD, а не на отправляемые refspec.
    Создание `release/<x.y>` разрешено: иначе заморозку линии нечем начать.
    """
    lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
    if not lines:
        # Ручной запуск без stdin: проверяем хотя бы текущую ветку.
        branch = git("rev-parse", "--abbrev-ref", "HEAD")
        if branch in PROTECTED or branch.startswith("release/"):
            print(f"✗ push из {branch} запрещён. Только PR и merge queue.", file=sys.stderr)
            return 1
        return 0

    errors: list[str] = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        deleting = is_zero(local_sha)
        branch = branch_name(remote_ref)
        if deleting:
            errors.append(
                f"удаление ветки {branch} запрещено: ветки живут вечно, история не чистится"
            )
        elif blocked_ref(remote_ref, remote_sha):
            errors.append(f"push в {branch} запрещён: только PR и merge queue")
    if errors:
        print("", file=sys.stderr)
        for error in errors:
            print(f"✗ {error}", file=sys.stderr)
        print("", file=sys.stderr)
        return 1
    return 0


def fail(reason: str) -> int:
    print("", file=sys.stderr)
    print(f"✗ {reason}", file=sys.stderr)
    print("  правила и примеры: Docs/commit-style.md", file=sys.stderr)
    print("", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: checks.py pre_commit|commit_msg|pre_push", file=sys.stderr)
        return 2
    mode, rest = argv[0], argv[1:]
    if skip():
        return 0
    if mode == "pre_commit":
        return pre_commit()
    if mode == "commit_msg":
        if not rest:
            print("commit_msg требует путь к файлу сообщения", file=sys.stderr)
            return 2
        return commit_msg(rest[0])
    if mode == "pre_push":
        return pre_push()
    print(f"неизвестный режим: {mode}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # noqa: BLE001 - хук отдаёт человеку сообщение, а не traceback
        print("", file=sys.stderr)
        print(f"✗ checks.py: внутренняя ошибка: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("  операция остановлена; исправь причину и повтори", file=sys.stderr)
        print("", file=sys.stderr)
        sys.exit(2)
