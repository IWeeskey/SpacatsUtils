#!/usr/bin/env python3
"""gate.py — детерминированный гейт: команды из `.modular.json` → JSON и состояние.

Зачем: «зелёно» должно быть машинным фактом, а не мнением агента. Гейт запускает
объявленные команды (сборка, тесты, линт, снапшот API), складывает результат в JSON,
пишет состояние в git-каталог и возвращает осмысленный код выхода. Это полный гейт:
он запускается один раз после мержа в целевую ветку; `tools/task.py commit` и PR
зелёного состояния не требуют.

    tools/gate.py [--only build,test] [--timeout 1800] [--affected --base dev]

Unity-проект с подключённым живым редактором проверяется **в живом редакторе**: сборка —
`asset refresh` + опрос `script recompile_status`, тесты — `test run --async-tests true`
+ опрос `test status`. Редактор не закрывается и не перезапускается. Если живого
редактора нет, гейт работает по-старому: запускает `commands.build`/`commands.test` из
`.modular.json` (новые проекты запускают batch скрыто через `unity_batch.py`). Если
редактор открыт, но Pipeline не отвечает, гейт возвращает красную ошибку и **не**
откатывается на batch: на открытом проекте batch всё равно не пойдёт.

Выход: JSON в stdout. Код 0 — зелено, 1 — красно, 2 — ошибка использования.

Схема ответа:
    {"ok": true, "mode": "live"|"batch",
     "checks": [{"name": "build", "ok": true, "code": 0, "seconds": 1.2,
                 "output_tail": "..."}], "tests": {...}, "affected": {...}}

Быстрый прогон тестов модуля использует те же live-функции через `run_tests.py --fast`,
но состояние гейта не пишет и полным гейтом не является.

Состояние: <git-dir>/modular-gate.json — {"ok", "head", "checks", "tests", "time"}.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail, git, load_config, run  # noqa: E402

CHECKS = ("build", "test", "lint", "api_snapshot")
MAX_XML_FILES = 3
TAIL_LINES = 40
POLL_SECONDS = 1.0
CLI_CALL_SECONDS = 45
NO_RESPONSE_SECONDS = 120


class LiveError(Exception):
    """Ошибка live-режима: редактор недоступен, занят или не дал результата."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


class LiveConfigError(Exception):
    """Некорректный test_plan/конфиг для live-прогона тестов."""


def git_dir(root: Path) -> Path:
    """Каталог git: состояние гейта не должно попадать в индекс проекта."""
    out = git("rev-parse", "--git-dir", cwd=root)
    path = Path(out)
    return path if path.is_absolute() else root / path


def tail(text: str, lines: int = TAIL_LINES) -> str:
    """Хвост вывода: модели нужен конец лога, а не первые 5000 строк."""
    rows = text.strip().splitlines()
    return "\n".join(rows[-lines:])


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def run_check(name: str, command: str, timeout: int, root: Path) -> dict:
    """Одна shell-проверка гейта: код возврата, время и хвост вывода."""
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=str(root),
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        code = proc.returncode
        output = f"{proc.stdout}\n{proc.stderr}"
    except subprocess.TimeoutExpired as exc:
        code = 124
        stdout = _text(exc.stdout)
        stderr = _text(exc.stderr)
        output = f"{stdout}\n{stderr}\nтаймаут {timeout} с"
    return {
        "name": name,
        "ok": code == 0,
        "code": code,
        "seconds": round(time.monotonic() - started, 2),
        "output_tail": tail(output),
    }


def test_summary(root: Path, pattern: str, since: float | None = None) -> dict | None:
    """Статистика прогона из XML-отчёта NUnit/Unity, а не из хвоста лога.

    Хвост лога Unity — это шум; единственный источник истины о тестах — отчёт
    `TestResults/*.xml`. Гейт обязан видеть падения, даже если команда вернула 0.

    `since` — момент старта проверки `test`: отчёт старше прогона не считается.
    Иначе упавшая на компиляции команда оставляет вчерашний зелёный XML, и гейт
    показывает «тесты прошли», которых не было.
    """
    if not pattern:
        return None
    files = sorted(root.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        return {"error": f"нет отчёта {pattern}: объявлен test_results, но файла нет"}
    fresh = [path for path in files if since is None or path.stat().st_mtime >= since - 1.0]
    if not fresh:
        newest = files[0]
        return {
            "error": (
                f"отчёт {newest.relative_to(root).as_posix()} не обновлён этим прогоном: "
                "тесты не запускались, зелёный отчёт устарел"
            ),
            "stale": newest.relative_to(root).as_posix(),
        }
    passed = failed = skipped = 0
    failures: list[dict] = []
    for path in fresh[:MAX_XML_FILES]:
        try:
            tree = ElementTree.parse(path)
        except (ElementTree.ParseError, OSError) as exc:
            return {"error": f"{path}: {exc}"}
        for case in tree.iter("test-case"):
            result = (case.get("result") or "").lower()
            if result == "failed":
                failed += 1
                message = ""
                for node in case.iter("message"):
                    message = (node.text or "").strip()
                    break
                failures.append({"name": case.get("fullname") or case.get("name") or "?", "message": message})
            elif result in ("passed",):
                passed += 1
            else:
                skipped += 1
    return {
        "file": str(fresh[0].relative_to(root)).replace("\\", "/"),
        "total": passed + failed + skipped,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "failures": failures,
    }


# --- live-режим Unity -----------------------------------------------------


def find_unity_cli() -> str | None:
    """Путь к Unity CLI: env UNITY_CLI, PATH, стандартный каталог установки."""
    candidates: list[str] = []
    env = os.environ.get("UNITY_CLI", "").strip()
    if env:
        candidates.append(env)
    which = shutil.which("unity")
    if which:
        candidates.append(which)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(str(Path(local_app_data) / "Unity" / "bin" / "unity.exe"))
    candidates.append(str(Path.home() / "AppData" / "Local" / "Unity" / "bin" / "unity.exe"))
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path.resolve())
    return None


def is_unity_project(root: Path, config) -> bool:
    """Unity-проект узнаём по ProjectVersion, test_plan или batch-команде Unity."""
    if (root / "ProjectSettings" / "ProjectVersion.txt").is_file():
        return True
    if config.data.get("test_plan") is not None:
        return True
    for command in config.commands.values():
        if "unity.exe" in str(command).lower() and "batchmode" in str(command).lower():
            return True
    return False


def lockfile_present(root: Path) -> bool:
    """Открытый редактор (или batch-процесс) держит Temp/UnityLockfile."""
    return (root / "Temp" / "UnityLockfile").exists()


def parse_json_values(text: str) -> list:
    """Достать JSON-значения из stdout/stderr CLI: один объект, NDJSON или с префиксом."""
    if not text:
        return []
    stripped = text.strip()
    if not stripped:
        return []
    try:
        return [json.loads(stripped)]
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    values: list = []
    index = 0
    while index < len(text):
        starts = [pos for pos in (text.find("{", index), text.find("[", index)) if pos != -1]
        if not starts:
            break
        start = min(starts)
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            index = start + 1
            continue
        values.append(value)
        index = end
    return values


def result_dicts(outcome: dict) -> list[dict]:
    """Результаты команд из вывода CLI: разворачивает оболочки success/result/data."""
    queue = list(outcome.get("values") or [])
    found: list[dict] = []
    while queue:
        item = queue.pop(0)
        if isinstance(item, dict):
            if isinstance(item.get("success"), bool):
                inner = item.get("result")
                if inner is None:
                    inner = item.get("data")
                if isinstance(inner, (dict, list)):
                    queue.append(inner)
                continue
            found.append(item)
        elif isinstance(item, list):
            queue.extend(item)
    return found


def _collect_error_messages(value: object, out: list[str]) -> None:
    if isinstance(value, dict):
        errors = value.get("errors")
        if isinstance(errors, list):
            for item in errors:
                if isinstance(item, dict):
                    message = item.get("message") or item.get("error")
                    if message:
                        out.append(str(message))
                elif item:
                    out.append(str(item))
        for key in ("error", "errorDetails"):
            message = value.get(key)
            if isinstance(message, str) and message.strip():
                out.append(message.strip())
        if value.get("success") is False and not any(key in value for key in ("error", "errorDetails", "errors")):
            message = value.get("message")
            if isinstance(message, str) and message.strip():
                out.append(message.strip())
    elif isinstance(value, list):
        for item in value:
            _collect_error_messages(item, out)


def outcome_error(outcome: dict) -> str:
    """Понятный текст ошибки CLI: структурированные поля, иначе stderr/stdout."""
    parts: list[str] = []
    for value in outcome.get("values") or []:
        _collect_error_messages(value, parts)
    unique: list[str] = []
    for part in parts:
        if part not in unique:
            unique.append(part)
    if not unique:
        text = (outcome.get("stderr") or "").strip() or (outcome.get("stdout") or "").strip()
        if text:
            unique.append(text)
    result = "; ".join(unique)
    return result[-2000:] if len(result) > 2000 else result


def looks_like_no_editor(text: str) -> bool:
    lower = text.lower()
    markers = (
        "no pipeline instance found",
        "status_no_instances",
        "no unity editor instances",
        "no unity editor found",
        "make sure unity editor is running",
        "not connected to a unity editor",
    )
    return any(marker in lower for marker in markers)


def is_transient(outcome: dict) -> bool:
    """Временная ошибка (занят, домен-релоад, соединение), которую можно повторить."""
    if outcome.get("timed_out"):
        return True
    if outcome.get("code") == 0 and outcome.get("values"):
        return False
    lower = "\n".join(
        str(outcome.get(key) or "") for key in ("stdout", "stderr", "error")
    ).lower()
    markers = (
        "server busy",
        "busyreason",
        "the editor is busy",
        "still settling",
        "settling after startup",
        "retryable",
        "request timed out",
        "timed out",
        "connection refused",
        "econnrefused",
        "econnreset",
        "socket hang up",
        "fetch failed",
        "networkerror",
        "temporarily unavailable",
        "no response",
    )
    if any(marker in lower for marker in markers):
        return True

    # После asset refresh/смены ветки Pipeline может ответить 400/5xx, пока Unity
    # перезагружает домен: это временный отказ, а не ошибка команды. 400 считаем
    # временным только для ответа Pipeline; 5xx/429/408 — для любого HTTP-ответа.
    http = re.search(r"\bhttp\s+(\d{3})\b", lower)
    if http:
        status = int(http.group(1))
        if status in (408, 425, 429) or 500 <= status < 600:
            return True
        if status == 400 and "pipeline" in lower:
            return True
    if "pipeline server returned" in lower and re.search(r"\b400\b", lower):
        return True
    return False


def cli_call(cli: str, root: Path, tokens: list[str], params: list[str] | None = None, timeout: int = CLI_CALL_SECONDS) -> dict:
    """Одна команда Unity Pipeline через CLI. Не бросает исключений наружу."""
    # Имя команды CLI принимает одним аргументом: `unity command "test run" ...`,
    # а не двумя токенами `test run` (иначе ищется команда `test`).
    command = [cli, "command", " ".join(tokens), "--project-path", str(root), *(params or []), "--format", "json"]
    timed_out = False
    try:
        proc = subprocess.run(
            command,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        code = 124
        timed_out = True
        stdout = _text(exc.stdout)
        stderr = _text(exc.stderr)
    except FileNotFoundError as exc:
        code = 127
        stdout = ""
        stderr = f"не найдена команда: {exc}"
    except OSError as exc:
        code = 126
        stdout = ""
        stderr = f"не удалось запустить Unity CLI: {exc}"
    outcome = {
        "code": code,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "values": parse_json_values(stdout) + parse_json_values(stderr),
    }
    outcome["no_editor"] = looks_like_no_editor(stdout + "\n" + stderr)
    outcome["error"] = outcome_error(outcome)
    outcome["transient"] = is_transient(outcome)
    return outcome


def find_dict(outcome: dict, predicate) -> dict | None:
    for item in result_dicts(outcome):
        if predicate(item):
            return item
    return None


def is_editor_status(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    keys = {str(key).lower() for key in value}
    if "status" not in keys:
        return False
    return any(key in keys for key in ("playmode", "codeloadcount", "compiling", "unityversion", "projectpath", "domainreloadinprogress"))


def is_recompile_status(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    keys = {str(key).lower() for key in value}
    return "status" in keys and any(key in keys for key in ("failed", "compilationfailed", "generation", "errors"))


def is_test_status(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    state = _ci_get(value, "status")
    if not isinstance(state, str):
        return False
    if state.lower() in ("busy", "settling", "blocked_by_dialog"):
        return False
    keys = {str(key).lower() for key in value}
    return any(key in keys for key in ("summary", "results", "message", "id", "allowempty"))


def is_refresh_result(value: object) -> bool:
    return isinstance(value, dict) and any(str(key).lower() == "compiling" for key in value)


def _ci_get(mapping: object, name: str):
    """Поле объекта без учёта регистра: старые Pipeline отдают PascalCase."""
    if not isinstance(mapping, dict):
        return None
    for key, value in mapping.items():
        if isinstance(key, str) and key.lower() == name.lower():
            return value
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def unreachable_message(reason: str) -> str:
    reason = (reason or "").strip()
    return (
        "живой Unity Editor открыт (Temp/UnityLockfile), но Pipeline не отвечает"
        + (f": {reason}" if reason else "")
        + ". Batch-запуск на открытом проекте невозможен; gate не откатывается молча на batch. "
        "Дождитесь готовности редактора (blocker_guard.py unity-wait) или закройте его и повторите гейт."
    )


def probe_live_editor(cli: str, root: Path) -> dict:
    """Подключён ли к проекту живой редактор с Pipeline.

    Возвращает state: live | none | unreachable. `none` — можно идти в batch;
    `unreachable` — редактор держит проект, но CLI не видит Pipeline.
    """
    outcome = cli_call(cli, root, ["editor", "status"])
    status = find_dict(outcome, is_editor_status)
    if status is not None:
        return {"state": "live", "status": status, "error": None}
    if lockfile_present(root):
        return {
            "state": "unreachable",
            "status": None,
            "error": unreachable_message(outcome.get("error") or "editor status не вернул статус"),
        }
    return {"state": "none", "status": None, "error": outcome.get("error") or ""}


def wait_editor_ready(cli: str, root: Path, deadline: float) -> dict:
    """Дождаться, пока редактор не занят и не в Play Mode; диалог — сразу ошибка."""
    last = ""
    while True:
        outcome = cli_call(cli, root, ["editor", "status"])
        status = find_dict(outcome, is_editor_status)
        if status is not None:
            state = str(_ci_get(status, "status") or "").lower()
            busy_reason = str(_ci_get(status, "busyReason") or "").lower()
            play_mode = str(_ci_get(status, "playMode") or "").lower()
            if state == "blocked_by_dialog" or busy_reason == "blocked_by_dialog":
                dialog = _ci_get(status, "dialog")
                detail = f": {dialog}" if dialog else ""
                raise LiveError(
                    "живой Unity Editor заблокирован модальным диалогом" + detail
                    + ". Разберите его через blocker_guard.py probe/unity-wait; gate не трогает редактор и не откатывается на batch."
                )
            if play_mode == "playing" or state == "playing":
                raise LiveError(
                    "живой Unity Editor находится в Play Mode; gate не может безопасно собрать проект и запустить тесты. "
                    "Остановите Play Mode и повторите."
                )
            busy = (
                state in ("busy", "settling", "compiling", "reloading")
                or _ci_get(status, "compiling") is True
                or _ci_get(status, "domainReloadInProgress") is True
            )
            if not busy:
                return status
            last = (
                f"редактор не готов: status={state or '?'}, compiling={_ci_get(status, 'compiling')}, "
                f"domainReloadInProgress={_ci_get(status, 'domainReloadInProgress')}"
            )
        else:
            if outcome.get("no_editor"):
                raise LiveError(
                    "живой Unity Editor не отвечает: "
                    + (outcome.get("error") or "нет подключённого Pipeline")
                    + ". Batch на открытом проекте невозможен."
                )
            last = outcome.get("error") or "editor status не вернул статус"
            if outcome.get("code") != 0 and not outcome.get("transient"):
                raise LiveError(f"editor status: {last}")
        if time.monotonic() >= deadline:
            raise LiveError(f"таймаут ожидания готовности живого Unity Editor: {last}", code=124)
        time.sleep(POLL_SECONDS)


def get_recompile_status(cli: str, root: Path, deadline: float) -> dict:
    """Текущий script recompile_status с ожиданием временных отказов."""
    last = ""
    while True:
        outcome = cli_call(cli, root, ["script", "recompile_status"])
        status = find_dict(outcome, is_recompile_status)
        if status is not None:
            return status
        if outcome.get("no_editor"):
            raise LiveError(
                "живой Unity Editor не отвечает при script recompile_status: "
                + (outcome.get("error") or "нет подключённого Pipeline")
            )
        last = outcome.get("error") or "script recompile_status не вернул статус"
        if outcome.get("code") != 0 and not outcome.get("transient"):
            raise LiveError(f"script recompile_status: {last}")
        if time.monotonic() >= deadline:
            raise LiveError(f"таймаут ожидания script recompile_status: {last}", code=124)
        time.sleep(POLL_SECONDS)


def live_result(name: str, started: float, ok: bool, code: int, lines: list[str], mode: str | None = None) -> dict:
    result = {
        "name": name,
        "ok": ok,
        "code": code,
        "seconds": round(time.monotonic() - started, 2),
        "output_tail": tail("\n".join(str(line) for line in lines if line)),
    }
    if mode:
        result["mode"] = mode
    return result


def run_live_build(cli: str, root: Path, timeout: int) -> dict:
    """Live-сборка: asset refresh → ожидание компиляции → проверка failed/errors."""
    started = time.monotonic()
    deadline = started + timeout
    lines: list[str] = []
    try:
        wait_editor_ready(cli, root, deadline)
        base_status = get_recompile_status(cli, root, deadline)
        # generation в script recompile_status — codeLoadCount на момент записи статуса,
        # то есть до домен-релоада; после успешной компиляции он не увеличивается. Новая
        # компиляция узнаётся по id/updatedUtc, а не по generation.
        base_compile_id = _ci_get(base_status, "id")
        base_updated = _ci_get(base_status, "updatedUtc")

        refresh = None
        while True:
            outcome = cli_call(cli, root, ["asset", "refresh"])
            refresh = find_dict(outcome, is_refresh_result)
            if outcome.get("code") == 0 and refresh is not None:
                break
            if outcome.get("no_editor"):
                raise LiveError(
                    "живой Unity Editor не отвечает при asset refresh: "
                    + (outcome.get("error") or "нет подключённого Pipeline")
                )
            if not outcome.get("transient"):
                raise LiveError(f"asset refresh: {outcome.get('error') or 'команда не выполнена'}")
            if time.monotonic() >= deadline:
                raise LiveError(f"таймаут asset refresh: {outcome.get('error') or ''}", code=124)
            time.sleep(POLL_SECONDS)
        started_compile = bool(_ci_get(refresh, "compiling"))
        lines.append(f"live: asset refresh → compiling={started_compile}")

        last = None
        while time.monotonic() < deadline:
            outcome = cli_call(cli, root, ["script", "recompile_status"])
            current = find_dict(outcome, is_recompile_status)
            if current is not None:
                last = current
                state = str(_ci_get(current, "status") or "").lower()
                failed = (
                    bool(_ci_get(current, "failed"))
                    or bool(_ci_get(current, "compilationFailed"))
                    or state == "failed"
                )
                raw_errors = _ci_get(current, "errors")
                errors = raw_errors if isinstance(raw_errors, list) else []
                if state in ("triggered", "compiling", "reloading"):
                    started_compile = True
                elif state in ("completed", "up_to_date", "failed"):
                    if failed:
                        lines.append(
                            f"live: компиляция не удалась (status={state}, generation={_ci_get(current, 'generation')})"
                        )
                        error_lines = [str(item) for item in errors if str(item).strip()]
                        if error_lines:
                            lines.extend(error_lines)
                        else:
                            lines.append(json.dumps(current, ensure_ascii=False))
                        return live_result("build", started, False, 1, lines, mode="live")
                    generation = _as_int(_ci_get(current, "generation"))
                    compile_id = _ci_get(current, "id")
                    updated = _ci_get(current, "updatedUtc")
                    fresh = True
                    if base_compile_id or base_updated:
                        fresh = (
                            (bool(compile_id) and compile_id != base_compile_id)
                            or (bool(updated) and updated != base_updated)
                        )
                    if started_compile and not fresh:
                        lines.append(
                            f"live: ждём завершения новой компиляции (status={state}, generation={generation})"
                        )
                    else:
                        lines.append(
                            f"live: компиляция успешна (status={state}, generation={_ci_get(current, 'generation')})"
                        )
                        return live_result("build", started, True, 0, lines, mode="live")
                elif state == "idle" and not started_compile:
                    lines.append("live: asset refresh не запускал компиляцию, ошибок сборки нет")
                    return live_result("build", started, True, 0, lines, mode="live")
            else:
                if outcome.get("no_editor"):
                    raise LiveError(
                        "живой Unity Editor не отвечает при script recompile_status: "
                        + (outcome.get("error") or "нет подключённого Pipeline")
                    )
                if outcome.get("code") != 0 and not outcome.get("transient"):
                    raise LiveError(f"script recompile_status: {outcome.get('error') or 'команда не выполнена'}")
            time.sleep(POLL_SECONDS)
        detail = json.dumps(last, ensure_ascii=False) if last is not None else "статус компиляции не получен"
        raise LiveError(f"таймаут {timeout} с ожидания завершения компиляции. {detail}", code=124)
    except LiveError as exc:
        lines.append(str(exc))
        return live_result("build", started, False, exc.code, lines, mode="live")


def platform_mode(platform: object) -> str | None:
    value = str(platform or "").strip().lower().replace("_", "").replace("-", "")
    if value in ("editmode", "editor", "edit"):
        return "editor"
    if value in ("playmode", "play"):
        return "playmode"
    if value in ("all", "both"):
        return "all"
    return None


def mode_platform(mode: str) -> str:
    return {"editor": "EditMode", "playmode": "PlayMode", "all": "All"}.get(mode, mode)


def infer_live_test_mode(command: str) -> str:
    """Для проекта без test_plan: платформа из batch-команды, иначе все тесты."""
    match = re.search(r"-testPlatform\s+[\"']?([A-Za-z]+)", command or "")
    if match:
        mode = platform_mode(match.group(1))
        if mode:
            return mode
    if "-runTests" in (command or ""):
        return "editor"
    return "all"


def live_test_runs(config, default_timeout: int) -> list[dict]:
    """Список live-прогонов: из test_plan, иначе один прогон по commands.test."""
    data = config.data
    if "test_plan" in data and data.get("test_plan") is not None:
        plan = data.get("test_plan")
        if not isinstance(plan, dict):
            raise LiveConfigError("test_plan: ожидался объект с runs")
        raw_runs = plan.get("runs")
        if not isinstance(raw_runs, list) or not raw_runs:
            raise LiveConfigError("test_plan.runs: нет ни одного прогона")
        runs: list[dict] = []
        for index, item in enumerate(raw_runs):
            if not isinstance(item, dict):
                raise LiveConfigError(f"test_plan.runs[{index}]: ожидался объект прогона")
            name = str(item.get("name") or f"run{index + 1}").strip()
            platform = str(item.get("platform") or "").strip()
            mode = platform_mode(platform)
            if mode is None:
                raise LiveConfigError(
                    f"test_plan.runs[{index}].platform: неизвестная платформа {platform!r} "
                    "(нужно EditMode, PlayMode или All)"
                )
            run_timeout = item.get("timeout_seconds", default_timeout)
            if isinstance(run_timeout, bool) or not isinstance(run_timeout, int) or run_timeout <= 0:
                raise LiveConfigError(
                    f"test_plan.runs[{index}].timeout_seconds: нужно целое число секунд больше нуля"
                )
            runs.append(
                {"name": name, "platform": platform or mode_platform(mode), "mode": mode, "timeout": run_timeout}
            )
        return runs

    command = str(config.commands.get("test") or "")
    mode = infer_live_test_mode(command)
    return [{"name": "test", "platform": mode_platform(mode), "mode": mode, "timeout": default_timeout}]


def find_operation_id(outcome: dict) -> str | None:
    """id асинхронного test run из operation-хэндла (operation.id или status.args.id)."""

    def search(value: object) -> str | None:
        if isinstance(value, dict):
            operation = _ci_get(value, "operation")
            if isinstance(operation, dict):
                run_id = _ci_get(operation, "id")
                if isinstance(run_id, str) and run_id:
                    return run_id
                status = _ci_get(operation, "status")
                args = _ci_get(status, "args") if isinstance(status, dict) else None
                run_id = _ci_get(args, "id") if isinstance(args, dict) else None
                if isinstance(run_id, str) and run_id:
                    return run_id
            for child in value.values():
                if isinstance(child, (dict, list)):
                    found = search(child)
                    if found:
                        return found
        elif isinstance(value, list):
            for child in value:
                found = search(child)
                if found:
                    return found
        return None

    for value in outcome.get("values") or []:
        found = search(value)
        if found:
            return found
    return None


def find_test_status(outcome: dict, run_id: str | None) -> dict | None:
    candidates: list[dict] = []
    for item in result_dicts(outcome):
        if not is_test_status(item):
            continue
        status_id = _ci_get(item, "id")
        if run_id is not None and isinstance(status_id, str) and status_id != run_id:
            continue
        candidates.append(item)
    for item in candidates:
        if run_id is not None and _ci_get(item, "id") == run_id:
            return item
    return candidates[0] if candidates else None


def test_counts(status: dict) -> dict:
    """Нормализовать summary/results test status: passed/failed/skipped/inconclusive."""
    summary = _ci_get(status, "summary")
    summary = summary if isinstance(summary, dict) else {}
    results = _ci_get(status, "results")
    results = results if isinstance(results, list) else []

    from_results = {"passed": 0, "failed": 0, "skipped": 0, "inconclusive": 0}
    failures: list[dict] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        state = str(_ci_get(item, "status") or "").lower()
        if state == "passed":
            from_results["passed"] += 1
        elif state == "failed":
            from_results["failed"] += 1
            name = _ci_get(item, "fullName") or _ci_get(item, "name") or "?"
            message = str(_ci_get(item, "message") or "")
            failures.append({"name": str(name), "message": message})
        elif state == "inconclusive":
            from_results["inconclusive"] += 1
        elif state:
            from_results["skipped"] += 1

    def pick(name: str) -> int:
        value = _as_int(_ci_get(summary, name))
        return value if value is not None else from_results[name]

    passed = pick("passed")
    failed = pick("failed")
    skipped = pick("skipped")
    inconclusive = pick("inconclusive")
    total = _as_int(_ci_get(summary, "total"))
    if total is None or (total == 0 and passed + failed + skipped + inconclusive > 0):
        total = passed + failed + skipped + inconclusive
    if failed and not failures:
        failures.append({"name": "<unknown>", "message": "failed count reported without per-test results"})
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "inconclusive": inconclusive,
        "failures": failures,
    }


def test_outcome(
    run: dict,
    started: float,
    ok: bool,
    code: int,
    counts: dict | None = None,
    error: str | None = None,
    timeout: bool = False,
    run_id: str | None = None,
) -> dict:
    counts = counts or {}
    return {
        "name": run["name"],
        "platform": run["platform"],
        "mode": run["mode"],
        "ok": ok,
        "code": code,
        "total": counts.get("total", 0),
        "passed": counts.get("passed", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
        "inconclusive": counts.get("inconclusive", 0),
        "failures": counts.get("failures", []),
        "seconds": round(time.monotonic() - started, 2),
        "error": None if ok else error,
        "timeout": timeout,
        "id": run_id,
    }


def execute_live_test(cli: str, root: Path, run: dict, deadline: float) -> dict:
    """Один live-прогон: test run --async-tests true → опрос test status --id."""
    started = time.monotonic()
    run_id: str | None = None
    params = ["--mode", run["mode"], "--async-tests", "true"]
    if run.get("filter"):
        params += [
            "--filter-type",
            str(run.get("filter_type") or "testName"),
            "--filter",
            str(run["filter"]),
        ]
    try:
        wait_editor_ready(cli, root, deadline)

        started_run = None
        while True:
            outcome = cli_call(cli, root, ["test", "run"], params)
            if outcome.get("code") == 0:
                started_run = outcome
                break
            if outcome.get("no_editor"):
                return test_outcome(
                    run, started, False, 1,
                    error="живой Unity Editor не отвечает при test run: "
                    + (outcome.get("error") or "нет подключённого Pipeline"),
                )
            if not outcome.get("transient"):
                return test_outcome(
                    run, started, False, 1,
                    error=f"test run не запущен: {outcome.get('error') or 'команда не выполнена'}",
                )
            if time.monotonic() >= deadline:
                return test_outcome(
                    run, started, False, 124,
                    error=f"таймаут запуска test run: {outcome.get('error') or ''}", timeout=True,
                )
            time.sleep(POLL_SECONDS)

        run_id = find_operation_id(started_run)
        if not run_id:
            return test_outcome(
                run, started, False, 1,
                error="test run не вернул operation.id асинхронного прогона; live-режим не может ждать результат",
            )

        last_status: dict | None = None
        last_error = ""
        no_response_since = time.monotonic()
        while True:
            if time.monotonic() >= deadline:
                break
            outcome = cli_call(cli, root, ["test", "status"], ["--id", run_id, "--detail", "failures"])
            status = find_test_status(outcome, run_id)
            if status is not None:
                no_response_since = time.monotonic()
                last_status = status
                state = str(_ci_get(status, "status") or "").lower()
                if state == "completed":
                    counts = test_counts(status)
                    if counts["total"] == 0:
                        return test_outcome(
                            run, started, False, 2, counts,
                            error="прогон не выполнил ни одного теста", run_id=run_id,
                        )
                    if counts["failed"] > 0:
                        names = ", ".join(item["name"] for item in counts["failures"][:3])
                        suffix = "…" if len(counts["failures"]) > 3 else ""
                        return test_outcome(
                            run, started, False, 1, counts,
                            error=f"упали тесты: {names}{suffix}", run_id=run_id,
                        )
                    return test_outcome(
                        run, started, True, 0, counts, error="", run_id=run_id,
                    )
                if state == "error":
                    message = str(_ci_get(status, "message") or "прогон завершился ошибкой")
                    return test_outcome(
                        run, started, False, 1, error=f"test status: ошибка прогона: {message}", run_id=run_id,
                    )
                if state == "cancelled":
                    return test_outcome(run, started, False, 130, error="прогон тестов отменён", run_id=run_id)
                if state == "no_tests":
                    return test_outcome(run, started, False, 1, error="test status: прогон не найден", run_id=run_id)
                if state == "superseded":
                    return test_outcome(
                        run, started, False, 1, error="прогон тестов вытеснен другим прогоном", run_id=run_id,
                    )
                if state == "running" or not state:
                    last_error = "прогон ещё выполняется"
                else:
                    last_error = f"неизвестный статус test status: {state!r}"
            else:
                if outcome.get("no_editor"):
                    last_error = "редактор не отвечает (нет подключённого Pipeline)"
                elif outcome.get("transient"):
                    last_error = outcome.get("error") or "временная ошибка test status"
                else:
                    last_error = outcome.get("error") or "test status не вернул результат"
                if time.monotonic() - no_response_since >= NO_RESPONSE_SECONDS:
                    return test_outcome(
                        run, started, False, 1,
                        error=f"test status не отвечает {NO_RESPONSE_SECONDS} с: {last_error}", run_id=run_id,
                    )
            if time.monotonic() >= deadline:
                break
            time.sleep(POLL_SECONDS)

        # Не оставлять долгий прогон в редакторе после таймаута. Отмена — best effort.
        cancelled = False
        try:
            cancel = cli_call(cli, root, ["test", "cancel"], timeout=15)
            cancelled = cancel.get("code") == 0
        except Exception:
            cancelled = False
        detail = f"статус: {str(_ci_get(last_status, 'status') or '?')}" if last_status else (last_error or "ответа нет")
        suffix = "; test cancel отправлен" if cancelled else ""
        return test_outcome(
            run, started, False, 124,
            error=f"таймаут ожидания тестов ({run['platform']}): {detail}{suffix}", timeout=True, run_id=run_id,
        )
    except LiveError as exc:
        return test_outcome(run, started, False, exc.code, error=str(exc), timeout=exc.code == 124, run_id=run_id)


def run_live_tests(
    cli: str,
    root: Path,
    config,
    timeout: int,
    runs: list[dict] | None = None,
) -> tuple[dict, dict]:
    """Live-тесты по test_plan или commands.test. Возвращает (check, tests_summary).

    `runs` — готовый список live-прогонов (например, отфильтрованный быстрый
    прогон модуля из `run_tests.py --fast`); без него план берётся из конфига.
    """
    started = time.monotonic()
    deadline = started + timeout
    if runs is None:
        try:
            runs = live_test_runs(config, timeout)
        except LiveConfigError as exc:
            lines = [f"live: ошибка конфигурации тестов: {exc}"]
            return live_result("test", started, False, 1, lines, mode="live"), {"mode": "live", "error": str(exc)}

    outcomes: list[dict] = []
    for run in runs:
        now = time.monotonic()
        if now >= deadline:
            outcomes.append(test_outcome(
                run, now, False, 124,
                error=f"таймаут {timeout} с: прогон не запускался", timeout=True,
            ))
            continue
        run_deadline = min(deadline, now + run["timeout"])
        outcomes.append(execute_live_test(cli, root, run, run_deadline))

    total = sum(item["total"] for item in outcomes)
    passed = sum(item["passed"] for item in outcomes)
    failed = sum(item["failed"] for item in outcomes)
    skipped = sum(item["skipped"] + item["inconclusive"] for item in outcomes)
    failures: list[dict] = []
    errors: list[str] = []
    lines: list[str] = []
    for item in outcomes:
        line = (
            f"{'ok' if item['ok'] else 'failed'} {item['name']} ({item['platform']}): "
            f"тестов {item['total']} (успешно {item['passed']}, провалено {item['failed']}, "
            f"пропущено {item['skipped'] + item['inconclusive']}), {item['seconds']:.1f} с"
        )
        if item["error"]:
            line += f" — {item['error']}"
            errors.append(f"{item['name']}: {item['error']}")
        lines.append(line)
        failures.extend(item["failures"])

    ok = all(item["ok"] for item in outcomes)
    if ok:
        code = 0
    elif any(item["timeout"] for item in outcomes):
        code = 124
    else:
        code = 1
    check = live_result("test", started, ok, code, lines, mode="live")
    tests = {
        "mode": "live",
        "source": "unity command test status",
        "runs": outcomes,
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "failures": failures,
    }
    if errors:
        tests["error"] = "; ".join(errors)
    return check, tests


# --- выбор проверок и режима ----------------------------------------------


def selected_checks(wanted: list[str], config, live: bool) -> list[tuple[str, str]]:
    """Проверки к запуску. В live test_plan сам по себе включает проверку test."""
    commands = config.commands
    plan_present = config.data.get("test_plan") is not None
    selected: list[tuple[str, str]] = []
    for name in wanted:
        command = str(commands.get(name) or "").strip()
        include = bool(command) or (live and name == "test" and plan_present)
        if include:
            selected.append((name, command))
    return selected


def affected_modules(config, base: str | None) -> dict | None:
    """Затронутые модули — тем же инструментом, что и остальной пайплайн."""
    script = Path(__file__).resolve().parent / "affected.py"
    args = [sys.executable, str(script)]
    if base:
        args += ["--base", base]
    proc = subprocess.run(args, cwd=str(config.root), capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def write_state(root: Path, payload: dict) -> Path:
    """Состояние гейта привязано к HEAD: правка после гейта его обнуляет."""
    state = {
        "ok": payload["ok"],
        "head": git("rev-parse", "HEAD", cwd=root),
        "checks": [{"name": c["name"], "ok": c["ok"]} for c in payload["checks"]],
        "tests": payload.get("tests"),
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    path = git_dir(root) / "modular-gate.json"
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def emit_payload(payload: dict, config, args) -> int:
    if args.affected:
        payload["affected"] = affected_modules(config, args.base)
    state_path = write_state(config.root, payload)
    payload["state"] = str(state_path.relative_to(config.root)).replace("\\", "/")
    return emit(payload, 0 if payload["ok"] else 1)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Гейт: команды проекта → JSON и состояние")
    parser.add_argument("--only", help="список проверок через запятую: build,test,lint,api_snapshot")
    parser.add_argument("--timeout", type=int, default=1800, help="таймаут одной проверки, секунды")
    parser.add_argument("--affected", action="store_true", help="добавить в ответ затронутые модули")
    parser.add_argument("--base", help="база для расчёта затронутых модулей")
    args = parser.parse_args(argv)

    try:
        config = load_config()
    except Fatal as exc:
        return fail(str(exc))

    wanted = [c.strip() for c in args.only.split(",")] if args.only else list(CHECKS)
    unknown = [c for c in wanted if c not in CHECKS]
    if unknown:
        return fail(f"неизвестные проверки: {', '.join(unknown)} (есть: {', '.join(CHECKS)})")

    commands = config.commands
    plan_present = config.data.get("test_plan") is not None
    declared = any(str(commands.get(name) or "").strip() for name in wanted) or ("test" in wanted and plan_present)
    if not declared:
        return fail("в .modular.json нет команд для гейта: заполни commands.build/test/lint")

    mode = "batch"
    cli: str | None = None
    if any(name in ("build", "test") for name in wanted) and is_unity_project(config.root, config):
        cli = find_unity_cli()
        if cli:
            probe = probe_live_editor(cli, config.root)
        elif lockfile_present(config.root):
            probe = {"state": "unreachable", "error": unreachable_message(
                "Unity CLI не найден (UNITY_CLI, PATH, %LOCALAPPDATA%/Unity/bin/unity.exe)"
            )}
        else:
            probe = {"state": "none", "error": "Unity CLI не найден"}
        if probe["state"] == "live":
            mode = "live"
        elif probe["state"] == "unreachable":
            selected = selected_checks(wanted, config, live=True)
            if not selected:
                return fail("в .modular.json нет команд для гейта: заполни commands.build/test/lint")
            checks: list[dict] = []
            for name, command in selected:
                if name in ("build", "test"):
                    checks.append({
                        "name": name, "ok": False, "code": 1, "seconds": 0.0,
                        "output_tail": tail(probe["error"]), "mode": "live",
                    })
                else:
                    checks.append(run_check(name, command, args.timeout, config.root))
            payload: dict = {"ok": False, "mode": "live", "checks": checks}
            if any(name == "test" for name, _ in selected):
                payload["tests"] = {"mode": "live", "error": probe["error"]}
            return emit_payload(payload, config, args)

    selected = selected_checks(wanted, config, live=(mode == "live"))
    if not selected:
        return fail("в .modular.json нет команд для гейта: заполни commands.build/test/lint")

    checks = []
    test_started: float | None = None
    live_tests: dict | None = None
    for name, command in selected:
        if mode == "live" and name == "build":
            checks.append(run_live_build(cli or "", config.root, args.timeout))
        elif mode == "live" and name == "test":
            check, live_tests = run_live_tests(cli or "", config.root, config, args.timeout)
            checks.append(check)
        else:
            if name == "test":
                test_started = time.time()
            checks.append(run_check(name, command, args.timeout, config.root))

    payload = {"ok": all(c["ok"] for c in checks), "mode": mode, "checks": checks}

    if mode == "live":
        # Live-прогон не пишет XML: его результат — в tests.runs; старый XML не сверяем.
        if live_tests is not None:
            payload["tests"] = live_tests
            if live_tests.get("failed", 0) > 0 or "error" in live_tests:
                payload["ok"] = False
    elif test_started is not None:
        # `test` без XML-отчёта — доверяем только коду возврата; с отчётом — он главный,
        # и он обязан быть этого прогона (`since`), а не от прошлой недели.
        summary = test_summary(config.root, str(config.data.get("test_results") or ""), since=test_started)
        if summary is not None:
            payload["tests"] = summary
            if summary.get("failed", 0) > 0 or "error" in summary:
                payload["ok"] = False

    return emit_payload(payload, config, args)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
