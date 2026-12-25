#!/usr/bin/env python3
"""unity_branch_guard.py — безопасно подготовить открытый Unity Editor к смене ветки.

Зачем: `git switch`/`rebase`/`merge` переписывает открытый файл сцены на диске, и Unity
показывает модальное окно «The open scene(s) have been modified externally» (Reload/Ignore).
Оно перехватывает фокус ОС и блокирует Pipeline/QA Bridge. Это отдельный класс блокеров,
не PlayMode и не batch.

Что делает: если к проекту подключён живой редактор (через `unity command 'editor status'`,
как в gate.py), проверяет ready/stopped/not compiling и вызывает меню
`Tools/Modular/PrepareBranchSwitch`, которое переводит редактор на пустую untitled-сцену.
Редактор остаётся открытым и не перезапускается; `editor focus` и batch не используются.
Если живого редактора нет или это не Unity-проект — успешный no-op (CI и не-Unity не задеты).

Это единственный разрешённый агенту `editor invoke_menu`: меню не открывает и не
активирует окно (см. docs/unity.md §3). Если фокус всё же сменится, host FocusGuard
оркестратора остановит всех modular-агентов и поставит latch — повторять нельзя.

    tools/unity_branch_guard.py --project-path .
    tools/unity_branch_guard.py --project-path . --auto

Коды: 0 — prepared/skipped (no-op), 2 — отказ/блокер, 3 — таймаут, 4 — ошибка использования.

`task.py start`/`backmerge` вызывают guard в `--auto`: если в проекте ещё нет
`Assets/Editor/PrepareBranchSwitch.cs`, guard тихо пропускается; на не-Unity и в CI он
тоже no-op. Явный запуск без скрипта при живом редакторе — ошибка с подсказкой.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate  # noqa: E402

MENU_PATH = "Tools/Modular/PrepareBranchSwitch"
GUARD_SCRIPT = Path("Assets/Editor/PrepareBranchSwitch.cs")
EXIT_OK = 0
EXIT_BLOCKED = 2
EXIT_TIMEOUT = 3
EXIT_USAGE = 4

# Тонкие алиасы: unit-тесты подменяют их, не поднимая живой Unity.
cli_call = gate.cli_call
find_unity_cli = gate.find_unity_cli
find_dict = gate.find_dict
is_editor_status = gate.is_editor_status
looks_like_no_editor = gate.looks_like_no_editor
lockfile_present = gate.lockfile_present
outcome_error = gate.outcome_error

DEFAULT_TIMEOUT = 30.0
DEFAULT_INTERVAL = 1.0
DEFAULT_INVOKE_TIMEOUT = 30.0

HINT_UNREACHABLE = (
    "Живой Unity Editor держит Temp/UnityLockfile, но Pipeline не отвечает. "
    "Разбери блокер через tools/blocker_guard.py probe/watch и не переключай ветку, "
    "пока редактор не готов."
)
HINT_DIRTY = (
    "Сохрани или отмени правки сцены и повтори; guard не сохраняет и не выбрасывает "
    "изменения. В Play Mode и с dirty-сценой ветку не меняем."
)
HINT_PLAY = "Останови Play Mode и повтори."
HINT_COMPILING = "Дождись окончания компиляции/импорта и повтори."
HINT_DIALOG = (
    "Редактор заблокирован модальным диалогом. Разбери его через "
    "tools/blocker_guard.py probe/watch; не переключай ветку под модалкой."
)
HINT_SCRIPT = (
    "Добавь Assets/Editor/PrepareBranchSwitch.cs из templates/unity (bootstrap/apply "
    "копируют все guard-скрипты), дождись компиляции и повтори."
)
HINT_INVOKE = (
    "Меню Tools/Modular/PrepareBranchSwitch не выполнено. Проверь консоль Unity, "
    "дождись компиляции и повтори; редактор не перезапускай."
)


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _field(status: object, *names: str) -> Any:
    """Поле editor status без учёта регистра (Pipeline отдаёт playMode/PlayMode)."""
    if not isinstance(status, dict):
        return None
    lowered = {str(key).lower(): value for key, value in status.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value is not None:
            return value
    return None


def _bool_field(status: object, *names: str) -> bool | None:
    value = _field(status, *names)
    return value if isinstance(value, bool) else None


def _scene_dirty(status: object) -> bool | None:
    """Явное состояние сцены из editor status или None, если поле не отдано."""
    for name in ("sceneDirty", "isSceneDirty", "sceneIsDirty", "activeSceneDirty", "dirtyScene"):
        value = _bool_field(status, name)
        if value is not None:
            return value
    for name in ("allScenesSaved", "scenesSaved", "isSceneSaved"):
        value = _bool_field(status, name)
        if value is not None:
            return not value
    for name in ("dirtyScenes", "unsavedScenes", "modifiedScenes"):
        value = _field(status, name)
        if isinstance(value, list):
            return len(value) > 0
    return None


def _prefab_open(status: object) -> bool | None:
    for name in ("prefabStageOpen", "isPrefabStageOpen", "inPrefabStage", "prefabStageDirty"):
        value = _bool_field(status, name)
        if value is not None:
            return value
    value = _field(status, "prefabStage")
    if isinstance(value, bool):
        return value
    if isinstance(value, (dict, list, str)):
        return bool(value)
    return None


def is_unity_project(root: Path) -> bool:
    """Unity-проект узнаём по ProjectVersion, lockfile или установленному guard."""
    root = Path(root)
    return (
        (root / "ProjectSettings" / "ProjectVersion.txt").is_file()
        or (root / "Temp" / "UnityLockfile").exists()
        or (root / GUARD_SCRIPT).is_file()
    )


def evaluate_editor_status(status: dict[str, Any]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Готов ли редактор к подготовке: ready | busy | blocked + причины и снимок."""
    state = str(_field(status, "status") or "").strip().lower()
    busy_reason = str(_field(status, "busyReason") or "").strip().lower()
    play_mode = str(_field(status, "playMode") or "").strip().lower()
    compiling = _field(status, "compiling")
    domain_reload = _field(status, "domainReloadInProgress")
    dialog = _field(status, "dialog")
    dirty = _scene_dirty(status)
    prefab = _prefab_open(status)

    info = {
        "status": state or None,
        "playMode": play_mode or None,
        "compiling": compiling if isinstance(compiling, bool) else None,
        "domainReloadInProgress": domain_reload if isinstance(domain_reload, bool) else None,
        "busyReason": busy_reason or None,
        "sceneDirty": dirty,
        "sceneDirtyKnown": dirty is not None,
        "prefabStageOpen": prefab,
    }

    blockers: list[dict[str, Any]] = []
    if state == "blocked_by_dialog" or busy_reason == "blocked_by_dialog" or dialog:
        blockers.append({
            "code": "editor-blocked-by-dialog",
            "detail": str(dialog or busy_reason or state),
            "hint": HINT_DIALOG,
        })
    if play_mode != "stopped" or state == "playing":
        blockers.append({
            "code": "play-mode",
            "detail": f"playMode={play_mode or '?'}",
            "hint": HINT_PLAY,
        })
    if dirty is True:
        blockers.append({"code": "scene-dirty", "detail": "sceneDirty=true", "hint": HINT_DIRTY})
    if prefab is True:
        blockers.append({
            "code": "prefab-stage",
            "detail": "Prefab Stage открыт",
            "hint": "Закрой Prefab Mode (или сохрани префаб) и повтори.",
        })
    if blockers:
        return "blocked", blockers, info

    busy = (
        state in ("busy", "settling", "compiling", "reloading")
        or compiling is True
        or domain_reload is True
    )
    if busy:
        return "busy", [], info

    if state != "ready":
        return "blocked", [{
            "code": "editor-not-ready",
            "detail": f"status={state or '?'}",
            "hint": "Дождись готовности Unity Editor (editor status = ready) и повтори.",
        }], info
    return "ready", [], info


def _value_has_failure(value: object) -> bool:
    """Искать success:false в JSON-ответе CLI, включая вложенные оболочки."""
    if isinstance(value, dict):
        if value.get("success") is False:
            return True
        return any(_value_has_failure(item) for item in value.values())
    if isinstance(value, list):
        return any(_value_has_failure(item) for item in value)
    return False


def _read_editor_status(call: Callable[..., dict], cli: str, root: Path) -> tuple[dict, dict | None]:
    outcome = call(cli, root, ["editor", "status"])
    status = find_dict(outcome, is_editor_status)
    return outcome, status


def _editor_hint(outcome: dict) -> str:
    message = outcome_error(outcome) if callable(outcome_error) else ""
    if not message:
        message = str(outcome.get("error") or outcome.get("stderr") or outcome.get("stdout") or "").strip()
    return message[-500:]


def prepare_branch_switch(
    root: Path | str,
    *,
    cli: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    invoke_timeout: float = DEFAULT_INVOKE_TIMEOUT,
    interval: float = DEFAULT_INTERVAL,
    auto: bool = False,
    call: Callable[..., dict] | None = None,
    find_cli: Callable[[], str | None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """Подготовить живой Unity к смене ветки; вернуть (код выхода, JSON-полезная нагрузка)."""
    root = Path(root).resolve()
    call = call or cli_call
    find_cli = find_cli or find_unity_cli
    mode = "auto" if auto else "manual"
    base: dict[str, Any] = {
        "at": _now(),
        "mode": mode,
        "project": str(root),
        "menu": MENU_PATH,
    }

    def skipped(reason: str, **extra: Any) -> tuple[int, dict[str, Any]]:
        return EXIT_OK, {**base, "ok": True, "status": "skipped", "reason": reason, **extra}

    def blocked(reason: str, *, hint: str = "", code: int = EXIT_BLOCKED, **extra: Any) -> tuple[int, dict[str, Any]]:
        payload = {
            **base,
            "ok": False,
            "status": "timeout" if code == EXIT_TIMEOUT else "blocked",
            "reason": reason,
            **extra,
        }
        if hint:
            payload["hint"] = hint
        return code, payload

    if not is_unity_project(root):
        return skipped("not-unity-project")

    script_present = (root / GUARD_SCRIPT).is_file()
    if auto and not script_present:
        # Старые проекты без guard-скрипта не ломаем: защита появится после apply/bootstrap.
        return skipped("guard-script-missing")

    cli_exe = cli or find_cli()
    if not cli_exe:
        if lockfile_present(root):
            return blocked("unreachable", hint=HINT_UNREACHABLE, detail="unity CLI не найден")
        return skipped("no-editor", detail="unity CLI не найден")
    base["unity_cli"] = cli_exe

    deadline = clock() + max(0.0, float(timeout))
    preflight: dict[str, Any] | None = None
    last_status: dict[str, Any] | None = None
    last_error = ""
    saw_live_editor = False

    while True:
        outcome, status = _read_editor_status(call, cli_exe, root)
        if status is not None:
            saw_live_editor = True
            verdict, blockers, info = evaluate_editor_status(status)
            if verdict == "blocked":
                first = blockers[0]
                return blocked(
                    first["code"],
                    hint=first.get("hint", ""),
                    blockers=blockers,
                    editor=info,
                )
            if verdict == "ready":
                preflight = info
                break
            last_status = info
            last_error = "редактор занят: " + json.dumps(info, ensure_ascii=False)
        else:
            editor_hint = outcome.get("no_editor") or looks_like_no_editor(
                str(outcome.get("stdout") or "") + "\n" + str(outcome.get("stderr") or "")
            )
            if editor_hint:
                if lockfile_present(root):
                    return blocked(
                        "unreachable",
                        hint=HINT_UNREACHABLE,
                        detail=_editor_hint(outcome) or "editor status не видит редактор",
                    )
                return skipped("no-editor", detail=_editor_hint(outcome))
            last_error = _editor_hint(outcome) or "editor status не вернул статус"
            if outcome.get("code") not in (0, None) and not outcome.get("transient"):
                if lockfile_present(root):
                    return blocked("unreachable", hint=HINT_UNREACHABLE, detail=last_error)
                return skipped("no-editor", detail=last_error)

        if clock() >= deadline:
            if saw_live_editor or lockfile_present(root):
                return blocked(
                    "timeout",
                    code=EXIT_TIMEOUT,
                    hint="Дождись окончания компиляции/импорта или разбери редактор через blocker_guard.py.",
                    editor=last_status,
                    detail=last_error,
                )
            return skipped("no-editor", detail=last_error or "редактор не подключён")

        remaining = max(0.0, deadline - clock())
        sleep(max(0.05, min(float(interval), remaining)))

    if not (root / GUARD_SCRIPT).is_file():
        if auto:
            return skipped("guard-script-missing")
        return blocked("guard-script-missing", hint=HINT_SCRIPT, editor=preflight)

    outcome = call(
        cli_exe, root, ["editor", "invoke_menu"], ["--path", MENU_PATH], timeout=float(invoke_timeout),
    )
    if outcome.get("timed_out"):
        return blocked(
            "timeout",
            code=EXIT_TIMEOUT,
            hint=HINT_INVOKE,
            editor=preflight,
            detail=f"editor invoke_menu не ответил за {invoke_timeout:g} с",
        )
    if outcome.get("no_editor"):
        if lockfile_present(root):
            return blocked(
                "unreachable",
                hint=HINT_UNREACHABLE,
                detail=_editor_hint(outcome) or "редактор пропал во время invoke_menu",
            )
        return skipped("no-editor", detail=_editor_hint(outcome) or "редактор закрыт")

    values = outcome.get("values") or []
    if outcome.get("code") not in (0, None):
        return blocked(
            "invoke-failed",
            hint=HINT_INVOKE,
            editor=preflight,
            detail=_editor_hint(outcome) or f"editor invoke_menu завершился с кодом {outcome.get('code')}",
        )
    if not values:
        return blocked(
            "invoke-failed",
            hint=HINT_INVOKE,
            editor=preflight,
            detail="editor invoke_menu не вернул JSON-ответ",
        )
    if _value_has_failure(values):
        return blocked(
            "invoke-failed",
            hint=HINT_INVOKE,
            editor=preflight,
            detail=_editor_hint(outcome) or "editor invoke_menu вернул success=false",
        )

    return EXIT_OK, {
        **base,
        "ok": True,
        "status": "prepared",
        "editor": preflight,
        "invoke": {"command": "editor invoke_menu", "path": MENU_PATH, "response": values},
    }


def _emit(payload: dict[str, Any]) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Подготовка живого Unity Editor к смене ветки")
    parser.add_argument("--project-path", default=".", help="корень Unity-проекта")
    parser.add_argument("--unity-cli", help="путь к unity.exe (иначе из UNITY_CLI/PATH)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="таймаут ожидания готовности редактора, с")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL, help="пауза между опросами editor status, с")
    parser.add_argument("--invoke-timeout", type=float, default=DEFAULT_INVOKE_TIMEOUT, help="таймаут editor invoke_menu, с")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="режим task start: без Assets/Editor/PrepareBranchSwitch.cs — no-op, а не ошибка",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        root = Path(args.project_path).expanduser().resolve()
        if not root.is_dir():
            _emit({"ok": False, "status": "error", "reason": f"нет каталога проекта: {root}"})
            return EXIT_USAGE
        code, payload = prepare_branch_switch(
            root,
            cli=args.unity_cli,
            timeout=args.timeout,
            invoke_timeout=args.invoke_timeout,
            interval=args.interval,
            auto=args.auto,
        )
    except KeyboardInterrupt:
        _emit({"ok": False, "status": "interrupted"})
        return EXIT_USAGE
    _emit(payload)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
