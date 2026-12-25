#!/usr/bin/env python3
"""task.py — ветка, база, коммит и PR для задач из GitHub Issues.

Зачем: база по лейблу `target`, формат коммита, трейлеры и запрет соавторства — это
правила, которые нельзя держать в голове модели. CLI делает их машинными: неверная
база или нарушение формата — отказ, а не «ну я поправил руками». Гейт для коммита и PR
не требуется: полный гейт идёт после мержа.

Ветка создаётся на партию задач, а не обязательно на одну задачу. В одной ветке, одном
коммите и одном PR могут быть задачи разных модулей; один коммит может содержать
несколько задач и несколько модулей. Задачи разных целевых линий (`target`) в одной
ветке/PR не смешиваются.

    tools/task.py start  <N> [<N> ...] [--base dev] [--title "..."] [--slug ...] [--branch ...]
    tools/task.py base   <N>
    tools/task.py spec   <N> [--text "..."] [--file ...]
    tools/task.py brief  <N> <name> [--text "..."] [--file ...]
    tools/task.py commit <N> [<N> ...] --subject "..." [--body "..."] [--type fix] [--agent ...]
    tools/task.py pr     <N> [<N> ...] [--title "..."] [--body "..."] [--draft]
    tools/task.py backmerge <x.y> [--issue N]

Выход: JSON в stdout. Код 0 — сделано, 2 — отказ (причина в stderr).

База берётся из лейбла `target`: `target:dev` → `dev`, `target:1.4` → `release/1.4`.
Хотфикс идёт в релизную линию, а не в `dev` — это и есть причина, по которой база
не «та, что обычно».

`backmerge` — обратный перенос: фикс, влитый в линию, обязан вернуться в `dev`, иначе
он потеряется при следующем релизе. Это отдельная задача с `target:dev`: ветка от `dev`,
в неё merge линии; конфликты разрешает интегратор, дальше обычный PR.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, ensure_gh_token, fail, git, load_config, run  # noqa: E402

TYPE_BY_LABEL = {
    "type:bug": "fix",
    "type:feature": "feature",
    "type:refactor": "refactor",
    "type:perf": "perf",
    "type:docs": "docs",
    "type:test": "test",
    "type:build": "build",
    "type:chore": "chore",
}

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}

SPEC_TEMPLATE = """# Задача #{number}

## Что

{title}

## Как проверить

- [ ] проверка на критерий приёмки или регрессию (наблюдаемое поведение, не реализация)

## Критерий

Критерий проверяемый: без слов-заглушек и без «на глаз».
"""

FORBIDDEN_SPEC_WORDS = ("рекомендуется", "обычно", "по возможности")
REQUIRED_SPEC_SECTIONS = ("## Что", "## Как проверить", "## Критерий")
BRIEF_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_HEADER = 100


def slugify(text: str, limit: int = 40) -> str:
    """Латиница из заголовка: ветка должна читаться и не ломать git."""
    out = []
    for char in text.lower():
        if char in TRANSLIT:
            out.append(TRANSLIT[char])
        elif char.isalnum() and char.isascii():
            out.append(char)
        else:
            out.append("-")
    slug = "".join(out)
    while "--" in slug:
        slug = slug.replace("--", "-")
    slug = slug.strip("-")
    if len(slug) <= limit:
        return slug or "task"
    cut = slug[:limit]
    # по границе слова, если она есть: половина слова в имени ветки хуже короткого имени
    if "-" in cut:
        cut = cut.rsplit("-", 1)[0]
    return cut.rstrip("-") or slug[:limit].rstrip("-") or "task"


def issue_meta(number: int, root: Path) -> dict | None:
    """Задача из GitHub: labels/title/url. `None` — gh недоступен или не сработал."""
    try:
        ensure_gh_token()
        proc = run(["gh", "issue", "view", str(number), "--json", "labels,title,url"], cwd=root)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    return {
        "labels": [item["name"] for item in data.get("labels", [])],
        "title": data.get("title", ""),
        "url": data.get("url", ""),
    }


def unique_issues(values: list[int]) -> list[int]:
    """Номера задач без повторов, в исходном порядке."""
    out: list[int] = []
    for value in values:
        if value not in out:
            out.append(value)
    return out


def require_issue_meta(number: int, root: Path) -> dict:
    """Без gh база из лейбла не определяется — отказ, а не догадка."""
    meta = issue_meta(number, root)
    if meta is None:
        raise Fatal("gh issue view не сработал: нужен gh (или --base явно там, где это разрешено)")
    return meta


def target_branch(labels: list[str], config, override: str | None) -> str:
    """Целевая ветка: явный --base или лейбл target (dev либо релизная линия)."""
    if override:
        return override
    for label in labels:
        if not label.startswith("target:"):
            continue
        tail = label.split(":", 1)[1].strip()
        if tail == "dev":
            return "dev"
        if tail.startswith(config.release_prefix):
            return tail
        return f"{config.release_prefix}{tail}"
    raise Fatal("у задачи нет лейбла target:dev или target:<x.y> — базу определить нечем")


def task_branch_for(number: int, config) -> str:
    prefix = f"{config.task_prefix}{number}-"
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=config.root)
    if not branch.startswith(prefix):
        raise Fatal(f"текущая ветка «{branch}» не задача #{number}: ожидалась {prefix}*")
    return branch


def current_branch(config) -> str:
    """Текущая ветка: она может быть партией задач, а не одной задачей."""
    return git("rev-parse", "--abbrev-ref", "HEAD", cwd=config.root)


def modules_of_files(config, files: list[str], issues: list[int], scope: str | None) -> list[str]:
    """Модули из индекса: один коммит может содержать несколько модулей.

    Артефакты задач (`tasks/#<N>/…`) едут вместе с модулями: это часть задач, а не код.
    Bootstrap нового проекта (`tools/`, `CLAUDE.md`, `.gitignore`) к модулям не относится —
    для него `--scope repo`, иначе первую задачу в новом проекте нечем закоммитить.
    Инфраструктура и модули в одном коммите по-прежнему не смешиваются.
    """
    task_prefixes = tuple(f"tasks/#{issue}/" for issue in issues)
    files = [f for f in files if not f.startswith(task_prefixes)]
    modules = sorted({m for m in (config.module_for_path(f) for f in files) if m})
    outside = [f for f in files if config.module_for_path(f) is None]

    if scope == "repo":
        if modules:
            raise Fatal("--scope repo не смешивается с кодом модулей: " + ", ".join(modules))
        if not files:
            raise Fatal("в индексе нет файлов: коммитить нечего")
        return ["repo"]
    if outside:
        raise Fatal("в индексе файлы вне модулей: " + ", ".join(outside[:5]))
    if not modules:
        raise Fatal("в индексе нет файлов модуля: коммитить нечего")
    for module in modules:
        if known_module_dirs(config).get(module) is None:
            raise Fatal(f"модуль «{module}» не найден среди папок с CLAUDE.md")
    return modules


def known_module_dirs(config) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for root in config.module_dirs():
        for child in root.iterdir():
            if child.is_dir() and (child / "CLAUDE.md").is_file():
                found[child.name] = child
    return found


def commit_type(labels: list[str], override: str | None) -> str:
    if override:
        return override
    for label in labels:
        if label in TYPE_BY_LABEL:
            return TYPE_BY_LABEL[label]
    return "chore"


def commit_type_many(label_lists: list[list[str]], override: str | None) -> str:
    """Тип коммита для пачки задач: один тип, иначе --type или отдельные коммиты."""
    if override:
        return override
    found = {
        TYPE_BY_LABEL[label]
        for labels in label_lists
        for label in labels
        if label in TYPE_BY_LABEL
    }
    if len(found) > 1:
        raise Fatal(
            "у задач разные типы (" + ", ".join(sorted(found))
            + "): укажи --type или раздели их на коммиты"
        )
    return next(iter(found), "chore")


def check_staged_sizes(config) -> None:
    limit = config.max_file_mb * 1024 * 1024
    files = git("diff", "--cached", "--name-only", cwd=config.root).splitlines()
    too_big = []
    for rel in files:
        path = config.root / rel
        if path.is_file() and path.stat().st_size > limit:
            too_big.append(f"{rel} ({path.stat().st_size // (1024 * 1024)} МБ)")
    if too_big:
        raise Fatal("файлы больше лимита " + str(config.max_file_mb) + " МБ: " + ", ".join(too_big))


def prepare_unity_branch_switch(config, *, disabled: bool = False) -> dict | None:
    """Перед git switch подготовить открытый Unity: guard сам решает, нужен ли он.

    Не-Unity, CI и старые проекты без `Assets/Editor/PrepareBranchSwitch.cs` получают
    успешный no-op. Если редактор подключён и guard-скрипт есть, а сцена dirty/PlayMode/
    идёт компиляция/модалка — отказ до смены ветки, чтобы не получить модалку внешних
    изменений сцены. `--no-unity-guard` — осознанный обход для человека.
    """
    if disabled:
        return None
    try:
        import unity_branch_guard
    except Exception as exc:  # noqa: BLE001 — не-Unity проект не должен падать из-за отсутствия tools
        unity_project = (
            (config.root / "ProjectSettings" / "ProjectVersion.txt").is_file()
            or (config.root / "Temp" / "UnityLockfile").exists()
        )
        if unity_project:
            raise Fatal(f"unity_branch_guard недоступен: {exc}") from exc
        return None
    code, payload = unity_branch_guard.prepare_branch_switch(config.root, auto=True)
    if code != 0:
        reason = payload.get("reason") or payload.get("status") or f"код {code}"
        hint = payload.get("hint") or ""
        detail = f": {payload.get('detail')}" if payload.get("detail") else ""
        message = f"Unity не готов к смене ветки: {reason}{detail}"
        if hint:
            message += f". {hint}"
        message += (
            " Либо повтори после устранения причины, либо запусти "
            "tools/unity_branch_guard.py --project-path . для деталей."
        )
        raise Fatal(message)
    if payload.get("status") == "skipped" and payload.get("reason") == "not-unity-project":
        return None
    return payload


def cmd_start(args, config) -> int:
    issues = unique_issues(args.issues)
    metas = [issue_meta(number, config.root) for number in issues]
    single = len(issues) == 1
    if single:
        issue = issues[0]
        meta = metas[0]
        if meta is None and (args.base is None or args.title is None):
            raise Fatal(
                "gh недоступен или не авторизован: для start без gh нужны --base и --title; "
                "токен — python tools/gh_token.py"
            )
        title = args.title or (meta["title"] if meta else f"issue {issue}")
        base = target_branch(meta["labels"] if meta else [], config, args.base)
    else:
        if args.base is None:
            if any(meta is None for meta in metas):
                raise Fatal(
                    "gh недоступен или не авторизован: для группы задач нужен --base; "
                    "токен — python tools/gh_token.py"
                )
            bases = {target_branch(meta["labels"], config, None) for meta in metas}
            if len(bases) > 1:
                raise Fatal("задачи относятся к разным целевым веткам: " + ", ".join(sorted(bases)))
            base = next(iter(bases))
        else:
            base = args.base
        title = args.title or (metas[0]["title"] if metas[0] else "batch")

    # Имя ветки читают глазами в git log и GitHub: длиннее 50 символов — нечитаемо.
    max_branch = 50
    if args.branch:
        branch = args.branch
        if branch in config.protected:
            raise Fatal(f"имя ветки {branch} защищено")
        if run(["git", "check-ref-format", "--branch", branch], cwd=config.root).returncode != 0:
            raise Fatal(f"недопустимое имя ветки: {branch}")
    elif single:
        slug_limit = max(12, max_branch - len(config.task_prefix) - len(str(issues[0])) - 1)
        slug = args.slug or slugify(title, limit=slug_limit)
        branch = f"{config.task_prefix}{issues[0]}-{slug}"
        if len(branch) > max_branch:
            # режем по границе слова: половина слова в имени ветки хуже, чем короче имя
            branch = branch[:max_branch].rsplit("-", 1)[0] or branch[:max_branch].rstrip("-")
    else:
        slug = args.slug or slugify(title)
        branch = f"{config.task_prefix}batch-{slug}"
        if len(branch) > max_branch:
            branch = branch[:max_branch].rsplit("-", 1)[0] or branch[:max_branch].rstrip("-")

    existing = run(["git", "rev-parse", "--verify", "--quiet", branch], cwd=config.root)
    if existing.returncode == 0:
        raise Fatal(f"ветка {branch} уже существует")
    run(["git", "fetch", "origin", base], cwd=config.root)
    start_point = f"origin/{base}"
    if run(["git", "rev-parse", "--verify", "--quiet", start_point], cwd=config.root).returncode != 0:
        start_point = base
    unity_guard = prepare_unity_branch_switch(config, disabled=args.no_unity_guard)
    git("switch", "-c", branch, start_point, cwd=config.root)

    payload = {
        "ok": True,
        "branch": branch,
        "base": base,
        "issues": issues,
    }
    if single:
        spec = config.root / "tasks" / f"#{issues[0]}" / "spec.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        if not spec.is_file():
            spec.write_text(
                SPEC_TEMPLATE.format(number=issues[0], title=title),
                encoding="utf-8",
            )
        payload["spec"] = str(spec.relative_to(config.root)).replace("\\", "/")
    if unity_guard is not None:
        payload["unity_guard"] = unity_guard
    return emit(payload)


def content_from_args(args) -> str | None:
    """Текст из --text или --file; None — аргумент не задан."""
    text = getattr(args, "text", None)
    if text is not None:
        return text
    file_name = getattr(args, "file", None)
    if file_name is None:
        return None
    path = Path(file_name)
    if not path.is_file():
        raise Fatal(f"нет файла: {file_name}")
    return path.read_text(encoding="utf-8")


def spec_problems(text: str) -> list[str]:
    """Проверяемые требования к спеке: разделы, чек-лист, запрещённые слова."""
    problems: list[str] = []
    for section in REQUIRED_SPEC_SECTIONS:
        if section not in text:
            problems.append(f"нет раздела «{section}»")
    match = re.search(r"##\s*Как проверить[^\n]*\n(?P<body>.*?)(?=\n##\s|\Z)", text, re.S)
    if match is not None and not re.search(r"^\s*-\s*\[[ xX]\]\s+\S", match.group("body"), re.M):
        problems.append("в разделе «Как проверить» нет пункта чек-листа")
    lowered = text.lower()
    for word in FORBIDDEN_SPEC_WORDS:
        if word in lowered:
            problems.append(f"запрещённое слово/оборот: «{word}»")
    return problems


def cmd_spec(args, config) -> int:
    """Записать (--text/--file) или проверить tasks/#N/spec.md."""
    path = config.root / "tasks" / f"#{args.issue}" / "spec.md"
    relative = str(path.relative_to(config.root)).replace("\\", "/")
    content = content_from_args(args)
    if content is None:
        if not path.is_file():
            raise Fatal(f"нет спеки: {relative}")
        content = path.read_text(encoding="utf-8")
        written = False
        problems = spec_problems(content)
    else:
        problems = spec_problems(content)
        if problems:
            return emit({"ok": False, "issue": args.issue, "path": relative, "written": False, "problems": problems}, 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written = True
    payload = {"ok": not problems, "issue": args.issue, "path": relative, "written": written, "problems": problems}
    return emit(payload, 0 if not problems else 1)


def cmd_brief(args, config) -> int:
    """Записать tasks/#N/brief-<name>.md из --text или --file."""
    if not BRIEF_NAME.fullmatch(args.name):
        raise Fatal("имя брифа: только латиница, цифры, точка, дефис и подчёркивание")
    content = content_from_args(args)
    if content is None:
        raise Fatal("нужен --text или --file")
    path = config.root / "tasks" / f"#{args.issue}" / f"brief-{args.name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return emit({
        "ok": True,
        "issue": args.issue,
        "path": str(path.relative_to(config.root)).replace("\\", "/"),
        "written": True,
    })


def cmd_base(args, config) -> int:
    branch = task_branch_for(args.issue, config)
    meta = issue_meta(args.issue, config.root)
    if meta is None and args.base is None:
        raise Fatal("gh недоступен: укажи --base явно")
    labels = meta["labels"] if meta else []
    base = target_branch(labels, config, args.base)
    ref = f"origin/{base}"
    if run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=config.root).returncode != 0:
        ref = base
    proc = run(["git", "merge-base", "--is-ancestor", ref, "HEAD"], cwd=config.root)
    if proc.returncode != 0:
        raise Fatal(f"ветка {branch} не содержит {ref}: git rebase {ref}")
    return emit({"ok": True, "branch": branch, "base": base, "contains_base": True})


def cmd_commit(args, config) -> int:
    issues = unique_issues(args.issues)
    branch = current_branch(config)
    if branch in config.protected:
        raise Fatal(f"коммит в защищённую ветку {branch} запрещён")
    staged = [line for line in git("diff", "--cached", "--name-only", cwd=config.root).splitlines() if line.strip()]
    if not staged:
        raise Fatal("в индексе нет файлов: сначала git add")

    check_staged_sizes(config)
    modules = modules_of_files(
        config, [f.replace("\\", "/") for f in staged], issues, args.scope
    )
    metas = [issue_meta(number, config.root) for number in issues]
    kind = commit_type_many([meta["labels"] if meta else [] for meta in metas], args.type)
    # Скоуп — имя модуля строчными (`combat`), а не путь от корня: путь съедает
    # лимит заголовка в 100 символов и расходится с docs/commit-style.md.
    scope = args.scope or ",".join(module.lower() for module in modules)

    subject = args.subject.strip()
    if not subject:
        raise Fatal("нужен --subject: сообщение коммита не придумывается автоматически")
    refs = ",".join(f"#{number}" for number in issues)
    trailers = ", ".join(f"#{number}" for number in issues)
    header = f"{refs} {kind}({scope}): {subject}"
    if len(header) > MAX_HEADER:
        raise Fatal(
            f"заголовок {len(header)} > {MAX_HEADER} символов: сократи --subject "
            f"(или число задач/модулей в коммите; скоуп: {scope})"
        )
    if kind in ("feature", "fix") and not args.body:
        raise Fatal(f"{kind}-коммит требует --body: в теле — что изменилось и какая проверка")
    agent = args.agent or "cli"
    lines = [header]
    if args.body:
        lines += ["", args.body.strip()]
    lines += ["", f"Task: {trailers}", f"Agent: {agent}"]
    message = "\n".join(lines)
    lowered = message.lower()
    if "co-authored-by" in lowered or "signed-off-by" in lowered:
        raise Fatal("соавторство и подписи запрещены: убери трейлеры")

    proc = run(["git", "commit", "-m", message], cwd=config.root)
    if proc.returncode != 0:
        raise Fatal("git commit: " + (proc.stderr.strip() or proc.stdout.strip()))
    sha = git("rev-parse", "HEAD", cwd=config.root)
    return emit({"ok": True, "commit": sha, "modules": modules, "issues": issues, "message": message})


def cmd_queue(args, config) -> int:
    """Открытые PR по целевым веткам: то, что человек ещё не сказал мержить."""
    ensure_gh_token()
    proc = run(
        [
            "gh", "pr", "list", "--state", "open", "--limit", "50",
            "--json", "number,title,headRefName,baseRefName,isDraft,url,labels",
        ],
        cwd=config.root,
    )
    if proc.returncode != 0:
        raise Fatal("gh pr list: " + (proc.stderr.strip() or proc.stdout.strip()))
    items = json.loads(proc.stdout or "[]")
    pending = [
        {
            "number": item["number"],
            "title": item["title"],
            "branch": item["headRefName"],
            "base": item["baseRefName"],
            "draft": bool(item.get("isDraft")),
            "url": item.get("url", ""),
        }
        for item in items
    ]
    pending.sort(key=lambda item: (item["base"], item["number"]))
    by_base: dict[str, list[int]] = {}
    for item in pending:
        by_base.setdefault(item["base"], []).append(item["number"])
    return emit({"ok": True, "count": len(pending), "by_base": by_base, "pull_requests": pending})


def cmd_pr(args, config) -> int:
    issues = unique_issues(args.issues)
    branch = current_branch(config)
    if branch in config.protected:
        raise Fatal(f"PR из защищённой ветки {branch} не создаётся")
    metas = [require_issue_meta(number, config.root) for number in issues]
    bases = {target_branch(meta["labels"], config, args.base) for meta in metas}
    if len(bases) > 1:
        raise Fatal(
            "задачи относятся к разным целевым веткам: " + ", ".join(sorted(bases))
            + "; один PR — одна цель"
        )
    base = next(iter(bases))
    if args.title:
        title = args.title
    elif len(issues) == 1:
        title = f"#{issues[0]} {metas[0]['title']}".strip()
    else:
        title = "Пакет задач " + ", ".join(f"#{number}" for number in issues)
    body = args.body
    if not body:
        blocks = []
        for number, meta in zip(issues, metas):
            spec = config.root / "tasks" / f"#{number}" / "spec.md"
            text = spec.read_text(encoding="utf-8").strip() if spec.is_file() else f"Задача: #{number}"
            blocks.append(f"## #{number} {meta['title']}\n\n{text}")
        body = (
            "Задачи: " + ", ".join(f"#{number}" for number in issues) + "\n\n"
            + "\n\n".join(blocks)
            + "\n\nМерж — руками человеком через `modular-integrator`; issues закроются после мержа."
        )

    ensure_gh_token()
    push = run(["git", "push", "-u", "origin", branch], cwd=config.root)
    if push.returncode != 0:
        raise Fatal("git push: " + (push.stderr.strip() or push.stdout.strip()))
    command = ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body]
    if args.draft:
        command.append("--draft")
    proc = run(command, cwd=config.root)
    if proc.returncode != 0:
        raise Fatal("gh pr create: " + (proc.stderr.strip() or proc.stdout.strip()))
    return emit({
        "ok": True,
        "url": proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "",
        "base": base,
        "issues": issues,
    })


def line_of(version: str, config) -> tuple[str, str]:
    """`0.1` или `release/0.1` → (ветка линии, slug версии для имени ветки)."""
    version = version.strip()
    if version.startswith(config.release_prefix):
        version = version[len(config.release_prefix):]
    if not version or "/" in version or version.startswith("."):
        raise Fatal(f"версия «{version}» не годится: ожидается <x.y>, например 0.1")
    slug = version.replace(".", "-").replace("_", "-")
    return f"{config.release_prefix}{version}", slug


BACKMERGE_BODY = """# Обратный перенос {line} в dev

## Что

Фикс, влитый в линию `{line}`, должен вернуться в `dev`: иначе он потеряется при
следующем релизе.

## Как проверить

- [ ] `git merge-base --is-ancestor origin/{line} dev` — после мержа PR возвращает 0
- [ ] гейт на `dev` зелёный после мержа

## Критерий

Код линии есть в `dev`; исходный issue хотфикса закрыт, линия остаётся.
"""


def create_backmerge_issue(config, line: str) -> int:
    """Задача на обратный перенос: номер issue — единственный якорь ветки и PR.

    Метка только `target:dev`: набор `type:*` в проекте может быть неполным, а коммит
    без типа и так становится `chore`. Терять задачу из-за отсутствующей метки нельзя.
    """
    ensure_gh_token()
    proc = run(
        [
            "gh", "issue", "create",
            "--title", f"Обратный перенос {line} в dev",
            "--body", BACKMERGE_BODY.format(line=line),
            "--label", "target:dev",
        ],
        cwd=config.root,
    )
    if proc.returncode != 0:
        raise Fatal("gh issue create: " + (proc.stderr.strip() or proc.stdout.strip()))
    tail = (proc.stdout.strip().splitlines() or [""])[-1].rstrip("/")
    number = tail.rsplit("/", 1)[-1]
    if not number.isdigit():
        raise Fatal(f"gh issue create: не разобрал номер задачи из «{tail}»")
    return int(number)


def cmd_backmerge(args, config) -> int:
    """Обратный перенос линии в `dev`: задача, ветка от `dev`, merge линии.

    Конфликты не разрешаются здесь: это работа интегратора по правилам (`.cs`/текст —
    разрешить, `.unity`/`.prefab`/бинарь — `git rebase --abort`; полный гейт — после
    мержа).
    Команда оставляет дерево в состоянии конфликта и говорит, что именно конфликтует.
    """
    line, slug = line_of(args.version, config)
    issue = args.issue if args.issue is not None else create_backmerge_issue(config, line)

    title = f"Обратный перенос {line} в dev"
    max_branch = 50
    branch = f"{config.task_prefix}{issue}-backmerge-{slug}"
    if len(branch) > max_branch:
        branch = branch[:max_branch].rsplit("-", 1)[0] or branch[:max_branch].rstrip("-")
    if run(["git", "rev-parse", "--verify", "--quiet", branch], cwd=config.root).returncode == 0:
        raise Fatal(f"ветка {branch} уже существует: обратный перенос уже начат")

    run(["git", "fetch", "origin", "dev", line], cwd=config.root)
    for ref, label in ((f"origin/{line}", f"линия {line}"), ("origin/dev", "dev")):
        if run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=config.root).returncode != 0:
            raise Fatal(f"{label} нет в origin: fetch не нашёл {ref}")

    unity_guard = prepare_unity_branch_switch(config, disabled=args.no_unity_guard)
    git("switch", "-c", branch, "origin/dev", cwd=config.root)
    spec = config.root / "tasks" / f"#{issue}" / "spec.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    if not spec.is_file():
        spec.write_text(BACKMERGE_BODY.format(line=line), encoding="utf-8")
        # Спека — единственный авторский коммит переноса: merge-коммит её не заберёт,
        # а без неё в истории задачи нет ни «что», ни «как проверить».
        subject = f"#{issue} chore(repo): обратный перенос {line}"
        if len(subject) > 72:
            subject = f"#{issue} chore(repo): backmerge {line}"
        message = f"{subject}\n\nЗадача обратного переноса: ветка от dev, merge линии ниже.\n\nTask: #{issue}"
        run(["git", "add", str(spec.relative_to(config.root))], cwd=config.root)
        committed = run(["git", "commit", "-m", message], cwd=config.root)
        if committed.returncode != 0:
            raise Fatal("git commit спеки: " + (committed.stderr.strip() or committed.stdout.strip()))

    proc = run(["git", "merge", "--no-ff", f"origin/{line}"], cwd=config.root)
    conflicts = [
        path.replace("\\", "/")
        for path in git("diff", "--name-only", "--diff-filter=U", cwd=config.root).splitlines()
        if path.strip()
    ]
    if proc.returncode != 0 and not conflicts:
        raise Fatal("git merge: " + (proc.stderr.strip() or proc.stdout.strip()))

    payload = {
        "ok": True,
        "branch": branch,
        "issue": issue,
        "line": line,
        "base": "dev",
        "title": title,
        "state": "conflict" if conflicts else ("merged" if proc.returncode == 0 else "unknown"),
        "conflicts": conflicts,
    }
    if proc.returncode == 0:
        payload["merge"] = git("rev-parse", "HEAD", cwd=config.root)
    else:
        payload["next"] = (
            "разреши конфликты по правилам интегратора (.cs/.md — обе версии; "
            ".unity/.prefab/.asset/lock — git merge --abort и возврат), git add, "
            "GIT_EDITOR=true git commit, затем push и PR в dev; полный гейт — после мержа"
        )
    if unity_guard is not None:
        payload["unity_guard"] = unity_guard
    return emit(payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Задачи: ветка, база, коммит, PR")
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="создать ветку партии задач от целевой базы")
    start.add_argument("issues", nargs="+", type=int, metavar="issue")
    start.add_argument("--base", help="переопределить целевую ветку (иначе из лейбла target)")
    start.add_argument("--title")
    start.add_argument("--slug")
    start.add_argument("--branch", help="явное имя ветки (по умолчанию tasks/<N>-<slug> или tasks/batch-<slug>)")
    start.add_argument(
        "--no-unity-guard",
        action="store_true",
        help="не готовить сцену открытого Unity Editor перед git switch (на свой риск)",
    )
    start.set_defaults(func=cmd_start)

    base = sub.add_parser("base", help="проверить, что ветка стоит на целевой базе")
    base.add_argument("issue", type=int)
    base.add_argument("--base")
    base.set_defaults(func=cmd_base)

    spec = sub.add_parser("spec", help="записать или проверить спеку задачи")
    spec.add_argument("issue", type=int)
    spec_content = spec.add_mutually_exclusive_group()
    spec_content.add_argument("--text")
    spec_content.add_argument("--file")
    spec.set_defaults(func=cmd_spec)

    brief = sub.add_parser("brief", help="записать бриф подзадачи")
    brief.add_argument("issue", type=int)
    brief.add_argument("name")
    brief_content = brief.add_mutually_exclusive_group()
    brief_content.add_argument("--text")
    brief_content.add_argument("--file")
    brief.set_defaults(func=cmd_brief)

    commit = sub.add_parser("commit", help="собрать коммит по правилам")
    commit.add_argument("issues", nargs="+", type=int, metavar="issue")
    commit.add_argument("--subject", required=True)
    commit.add_argument("--body")
    commit.add_argument("--type")
    commit.add_argument("--agent", help="кто сделал правку (трейлер Agent)")
    commit.add_argument(
        "--scope",
        help="скоуп вместо модуля: `repo` для инфраструктуры (bootstrap, tools/, .gitignore)",
    )
    commit.set_defaults(func=cmd_commit)

    queue_cmd = sub.add_parser("queue", help="открытые PR: что ждёт мержа и в какую ветку")
    queue_cmd.set_defaults(func=cmd_queue)

    pr = sub.add_parser("pr", help="создать PR в целевую ветку")
    pr.add_argument("issues", nargs="+", type=int, metavar="issue")
    pr.add_argument("--base")
    pr.add_argument("--title")
    pr.add_argument("--body")
    pr.add_argument("--draft", action="store_true")
    pr.set_defaults(func=cmd_pr)

    backmerge = sub.add_parser("backmerge", help="обратный перенос линии в dev: задача и ветка с merge")
    backmerge.add_argument("version", help="версия линии: 0.1 или release/0.1")
    backmerge.add_argument("--issue", type=int, help="задача обратного переноса (иначе создаётся через gh)")
    backmerge.add_argument(
        "--no-unity-guard",
        action="store_true",
        help="не готовить сцену открытого Unity Editor перед git switch/merge (на свой риск)",
    )
    backmerge.set_defaults(func=cmd_backmerge)
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config()
        # gh нужен почти каждой команде; токен добираем один раз на процесс
        ensure_gh_token()
        return args.func(args, config)
    except Fatal as exc:
        return fail(str(exc))


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
