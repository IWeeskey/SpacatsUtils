#!/usr/bin/env python3
"""run_tests.py — прогон Unity Test Framework (EditMode и PlayMode) по плану из `.modular.json`.

Полный прогон выполняет оба объявленных в `test_plan` прогона и падает при ошибке или
таймауте любого из них. При закрытом редакторе (CI, ночной прогон) Unity запускается
скрыто (`unity_batch.popen_hidden`, STARTUPINFO + SW_HIDE), чтобы batchmode не поднимал
окно и не забирал фокус. При подключённом живом редакторе тот же план идёт через live-режим:
`unity command 'test run' --async-tests true`, опрос `test status --detail full`, а
`TestResults/<run>.xml` пишется из live-результатов в формате NUnit (его читают гейт и
`read_report`). Если редактор открыт, но Pipeline не отвечает, раннер красный и на batch
не откатывается.

Зачем: `commands.test` гейта обязан запускать оба прогона и не имеет права принимать
отчёт прошлого запуска за свежий. Поэтому перед каждым прогоном старые отчёт и лог
удаляются, прогон ограничен `timeout_seconds` из плана, а зелёным считается только
разобранный XML без единого `<test-case result="failed">` и хотя бы с одним тестом.

    tools/run_tests.py [--only editmode,playmode]
    tools/run_tests.py --fast --module Tetris [--platform editmode|playmode]
    tools/run_tests.py --fast --filter-type assembly --filter Tetris.Tests.EditMode

План прогонов — `.modular.json` → `test_plan`:

    {"unity": "<путь к Unity.exe>", "results_dir": "TestResults",
     "runs": [{"name": "editmode", "platform": "EditMode", "results": "editmode.xml",
               "log": "editmode.log", "timeout_seconds": 600},
              {"name": "playmode", "platform": "PlayMode", "results": "playmode.xml",
               "log": "playmode.log", "timeout_seconds": 900}]}

Относительные `results` и `log` считаются от `results_dir`, каталоги создаются сами.
Флаг `-quit` к Unity не добавляется: редактор должен завершиться сам после прогона.

Быстрый режим `--fast` — прогон одного модуля по фильтру, не полный гейт. Он берёт
один прогон `test_plan` (по умолчанию EditMode), пишет отдельные `*-fast.xml`/`*-fast.log`,
не трогает `.git/modular-gate.json`. При подключённом живом редакторе идёт через
`unity command 'test run'` с фильтром (`--filter-type assembly --filter <Module>.Tests.EditMode`),
при закрытом — скрытым batch с `-assemblyNames`/`-testFilter`/`-testCategory`.
Ответ быстрого режима дополнительно содержит `fast: true`, `full_gate: false` и `mode`.
`--module` выводит фильтр по соглашению `<Module>.Tests.EditMode|PlayMode`; `--filter`
переопределяет его явным значением, `--filter-type` — `testName`, `assembly` или `category`.

Схема ответа в stdout:
    {"ok": true, "mode": "batch", "runs": [{"name": "editmode", "ok": true, "code": 0,
                           "timeout": false, "seconds": 12.5,
                           "results": "TestResults/editmode.xml",
                           "log": "TestResults/editmode.log", "passed": 4, "failed": 0,
                           "skipped": 0, "error": null}]}

`code` — код возврата Unity в batch-режиме (`null`, если процесс остановлен по таймауту),
в live-режиме — итог прогона (`0` зелёный, `1` провал, `124` таймаут, `130` отмена);
`timeout` — был ли прогон остановлен по таймауту, `error` — причина провала
(`null` у зелёного). В live-режиме `log` пустой: отчёт пишется в `results`, а лог ведёт сам
редактор. Код выхода: 0 — все прогоны зелёные, 1 — есть провал, 2 — ошибка
использования/конфига.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, fail, load_config  # noqa: E402
from unity_batch import kill_process_tree, popen_hidden  # noqa: E402
import gate as gate_tool  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG_NAME = ".modular.json"
RUN_FIELDS = ("name", "platform", "results", "log")
MAX_FAILED_NAMES = 3
FILTER_TYPES = {
    "testname": "testName",
    "assembly": "assembly",
    "category": "category",
}


def text(value: object) -> str:
    """Строковое поле конфига: отсутствующее и пустое — это пусто."""
    return str(value or "").strip()


def load_plan(root: Path) -> dict:
    """Секция `test_plan` из `.modular.json` с проверкой обязательных полей."""
    path = root / CONFIG_NAME
    if not path.is_file():
        raise Fatal(f"нет {CONFIG_NAME} в {root}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Fatal(f"{CONFIG_NAME}: некорректный JSON: {exc}") from exc
    plan = data.get("test_plan") if isinstance(data, dict) else None
    if not isinstance(plan, dict):
        raise Fatal(f"{CONFIG_NAME}: нет секции test_plan с планом прогонов тестов")
    unity = text(plan.get("unity"))
    if not unity:
        raise Fatal("test_plan.unity: не задан путь к редактору Unity")
    if not Path(unity).is_file():
        raise Fatal(f"test_plan.unity: нет файла {unity}")
    results_dir = text(plan.get("results_dir"))
    if not results_dir:
        raise Fatal("test_plan.results_dir: не задан каталог отчётов")
    raw_runs = plan.get("runs")
    if not isinstance(raw_runs, list) or not raw_runs:
        raise Fatal("test_plan.runs: нет ни одного прогона")
    runs: list[dict] = []
    for index, item in enumerate(raw_runs):
        if not isinstance(item, dict):
            raise Fatal(f"test_plan.runs[{index}]: ожидался объект прогона")
        missing = [field for field in RUN_FIELDS if not text(item.get(field))]
        if missing:
            raise Fatal(f"test_plan.runs[{index}]: не хватает полей {', '.join(missing)}")
        timeout = item.get("timeout_seconds")
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            raise Fatal(f"test_plan.runs[{index}].timeout_seconds: нужно целое число секунд больше нуля")
        runs.append(
            {
                "name": text(item["name"]),
                "platform": text(item["platform"]),
                "results": text(item["results"]),
                "log": text(item["log"]),
                "timeout_seconds": timeout,
            }
        )
    return {"unity": unity, "results_dir": results_dir, "runs": runs}


def rel(path: Path, root: Path) -> str:
    """Путь для отчёта: от корня и с прямыми слэшами, как в остальных JSON гейта."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def target(base: Path, value: str) -> Path:
    """Файл прогона: относительный путь считается от каталога отчётов."""
    path = Path(value)
    return path if path.is_absolute() else base / path


def read_report(path: Path) -> dict:
    """Статистика отчёта NUnit/Unity: единственный источник истины о тестах."""
    tree = ElementTree.parse(path)
    passed = failed = skipped = 0
    failures: list[str] = []
    for case in tree.iter("test-case"):
        result = (case.get("result") or "").lower()
        if result == "passed":
            passed += 1
        elif result == "failed":
            failed += 1
            failures.append(case.get("fullname") or case.get("name") or "?")
        else:
            skipped += 1
    return {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "total": passed + failed + skipped,
        "failures": failures,
    }


def stop(proc: subprocess.Popen) -> None:
    """Остановить Unity: на Windows у редактора свои потомки, а проект держит один замок."""
    kill_process_tree(proc)


def execute(run: dict, unity: str, base: Path, root: Path) -> dict:
    """Один прогон: убрать прошлые артефакты, запустить Unity скрыто, разобрать отчёт."""
    results_path = target(base, run["results"])
    log_path = target(base, run["log"])
    timeout = run["timeout_seconds"]
    outcome = {
        "name": run["name"],
        "ok": False,
        "code": None,
        "timeout": False,
        "seconds": 0.0,
        "results": rel(results_path, root),
        "log": rel(log_path, root),
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "error": None,
    }

    # Отчёт прошлого запуска не должен выглядеть результатом этого.
    for path in (results_path, log_path):
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            outcome["error"] = f"не удалось удалить {rel(path, root)}: {exc}"
            return outcome
    for directory in (results_path.parent, log_path.parent):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            outcome["error"] = f"не удалось создать каталог {rel(directory, root)}: {exc}"
            return outcome

    command = [
        unity,
        "-batchmode",
        "-nographics",
        "-runTests",
        "-projectPath",
        str(root),
        "-testPlatform",
        run["platform"],
        "-testResults",
        str(results_path),
        "-logFile",
        str(log_path),
    ]
    filter_value = text(run.get("filter"))
    if filter_value:
        filter_type = text(run.get("filter_type") or "testName").lower()
        if filter_type == "assembly":
            command += ["-assemblyNames", filter_value]
        elif filter_type == "category":
            command += ["-testCategory", filter_value]
        else:
            command += ["-testFilter", filter_value]
    print(f"старт {run['name']}: {run['platform']}, таймаут {timeout} с", file=sys.stderr)

    started = time.monotonic()
    try:
        # Скрытый запуск обязателен: обычный -batchmode показывает окно и на миг забирает фокус.
        proc = popen_hidden(
            command,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        outcome["seconds"] = round(time.monotonic() - started, 2)
        outcome["error"] = f"Unity не запустился: {exc}"
        return outcome

    timed_out = False
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        code = None
        stop(proc)
    outcome["seconds"] = round(time.monotonic() - started, 2)
    outcome["timeout"] = timed_out
    outcome["code"] = code

    reasons: list[str] = []
    if timed_out:
        reasons.append(f"timeout {timeout} с: Unity не завершился и был остановлен")
    elif code != 0:
        reasons.append(f"Unity вернул код {code}")

    report = None
    if results_path.is_file():
        try:
            report = read_report(results_path)
        except (ElementTree.ParseError, OSError) as exc:
            reasons.append(f"отчёт {outcome['results']} не разобран: {exc}")
    else:
        reasons.append(f"нет отчёта {outcome['results']}")
    if report is not None:
        outcome["passed"] = report["passed"]
        outcome["failed"] = report["failed"]
        outcome["skipped"] = report["skipped"]
        if report["total"] == 0:
            reasons.append(f"в отчёте {outcome['results']} нет ни одного теста")
        if report["failed"]:
            names = ", ".join(report["failures"][:MAX_FAILED_NAMES])
            tail = "…" if len(report["failures"]) > MAX_FAILED_NAMES else ""
            reasons.append(f"упали тесты: {names}{tail}")

    outcome["ok"] = not reasons
    outcome["error"] = "; ".join(reasons) or None
    return outcome


def summary_line(outcome: dict) -> str:
    """Одна строка на прогон для человека: статус, время, тесты, отчёт."""
    total = outcome["passed"] + outcome["failed"] + outcome["skipped"]
    report = outcome["results"] or "live"
    line = (
        f"{'ok' if outcome['ok'] else 'failed'} {outcome['name']}: {outcome['seconds']:.1f} с, "
        f"тестов {total} (успешно {outcome['passed']}, провалено {outcome['failed']}, "
        f"пропущено {outcome['skipped']}), отчёт {report}"
    )
    if outcome["error"]:
        line += f" — {outcome['error']}"
    return line


def filter_type_name(value: str) -> str:
    """Нормализовать тип фильтра к значениям Unity Pipeline."""
    normalized = text(value).lower()
    if normalized not in FILTER_TYPES:
        raise Fatal("--filter-type: нужно testName, assembly или category")
    return FILTER_TYPES[normalized]


def fast_artifact(value: str) -> str:
    """Отдельный отчёт быстрого прогона: не перетирает отчёт полного гейта."""
    path = Path(value)
    name = f"{path.stem}-fast{path.suffix}" if path.suffix else f"{path.name}-fast"
    prefix = value[: -len(path.name)] if value.endswith(path.name) else ""
    return prefix + name


def select_fast_runs(runs: list[dict], args) -> list[dict]:
    """Выбрать прогоны быстрого режима: --only или платформа (по умолчанию EditMode)."""
    if args.only:
        return runs
    wanted = gate_tool.platform_mode(args.platform or "EditMode")
    if wanted not in ("editor", "playmode"):
        raise Fatal("--platform: нужно editmode или playmode")
    selected = [run for run in runs if gate_tool.platform_mode(run["platform"]) == wanted]
    if not selected:
        raise Fatal(f"в test_plan нет прогона для платформы {args.platform or 'EditMode'}")
    return selected


def fast_filter_for(run: dict, args, requested_type: str) -> tuple[str, str]:
    """Фильтр быстрого прогона: явный --filter или сборка тестов модуля."""
    if args.filter:
        return requested_type, args.filter
    if args.module:
        mode = gate_tool.platform_mode(run["platform"])
        platform = "PlayMode" if mode == "playmode" else "EditMode"
        return "assembly", f"{args.module}.Tests.{platform}"
    raise Fatal("--fast требует --module или --filter")


def fast_run(run: dict, args, requested_type: str) -> tuple[dict, str, str]:
    """Копия прогона с отдельными артефактами и фильтром."""
    filter_type, filter_value = fast_filter_for(run, args, requested_type)
    fast = dict(run)
    fast["results"] = fast_artifact(run["results"])
    fast["log"] = fast_artifact(run["log"])
    fast["filter_type"] = filter_type
    fast["filter"] = filter_value
    return fast, filter_type, filter_value


def live_fast_state() -> tuple[str, str | None, str | None]:
    """Определить live/batch для быстрого прогона и не откатываться на batch при открытом редакторе."""
    cli = gate_tool.find_unity_cli()
    if cli:
        probe = gate_tool.probe_live_editor(cli, ROOT)
        if probe["state"] == "live":
            return "live", cli, None
        if probe["state"] == "unreachable":
            return "unreachable", cli, probe.get("error") or "живой Unity Editor не отвечает"
    elif (ROOT / "Temp" / "UnityLockfile").exists():
        return (
            "unreachable",
            None,
            "живой Unity Editor открыт, но Unity CLI не найден; batch на открытом проекте невозможен",
        )
    return "batch", None, None


def run_fast_batch(plan: dict, selected: list[dict], args, requested_type: str, base: Path) -> dict:
    """Быстрый прогон скрытым batch: отдельные артефакты, без состояния гейта."""
    outcomes: list[dict] = []
    for run in selected:
        fast, filter_type, filter_value = fast_run(run, args, requested_type)
        outcome = execute(fast, plan["unity"], base, ROOT)
        outcome["filter"] = {"type": filter_type, "value": filter_value}
        print(summary_line(outcome), file=sys.stderr)
        outcomes.append(outcome)
    return {
        "ok": all(item["ok"] for item in outcomes),
        "fast": True,
        "full_gate": False,
        "mode": "batch",
        "module": args.module,
        "runs": outcomes,
    }


def run_fast_live(plan: dict, selected: list[dict], args, requested_type: str, cli: str) -> dict:
    """Быстрый прогон в живом редакторе через те же live-функции gate.py."""
    config = load_config(ROOT)
    default_timeout = max(run["timeout_seconds"] for run in selected)
    try:
        live_runs = gate_tool.live_test_runs(config, default_timeout)
    except gate_tool.LiveConfigError as exc:
        return {
            "ok": False,
            "fast": True,
            "full_gate": False,
            "mode": "live",
            "module": args.module,
            "error": str(exc),
            "runs": [],
        }

    by_name = {item["name"]: item for item in live_runs}
    chosen: list[dict] = []
    originals: list[tuple[dict, str, str]] = []
    for run in selected:
        base_run = by_name.get(run["name"])
        if base_run is None:
            return {
                "ok": False,
                "fast": True,
                "full_gate": False,
                "mode": "live",
                "module": args.module,
                "error": f"нет live-прогона {run['name']} в test_plan",
                "runs": [],
            }
        filter_type, filter_value = fast_filter_for(run, args, requested_type)
        live_run = dict(base_run)
        live_run["filter_type"] = filter_type
        live_run["filter"] = filter_value
        chosen.append(live_run)
        originals.append((run, filter_type, filter_value))

    total_timeout = max(1, sum(max(1, int(item.get("timeout", 0))) for item in chosen))
    _check, tests = gate_tool.run_live_tests(cli, ROOT, config, total_timeout, runs=chosen)
    entries = tests.get("runs") or []
    outcomes: list[dict] = []
    for index, (run, filter_type, filter_value) in enumerate(originals):
        entry = entries[index] if index < len(entries) else None
        if entry is None:
            outcome = {
                "name": run["name"],
                "ok": False,
                "code": None,
                "timeout": False,
                "seconds": 0.0,
                "results": "",
                "log": "",
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "error": "live-прогон не вернул результат",
            }
        else:
            outcome = {
                "name": run["name"],
                "ok": bool(entry.get("ok")),
                "code": entry.get("code"),
                "timeout": bool(entry.get("timeout")),
                "seconds": entry.get("seconds", 0.0),
                "results": "",
                "log": "",
                "passed": int(entry.get("passed", 0)),
                "failed": int(entry.get("failed", 0)),
                "skipped": int(entry.get("skipped", 0)),
                "error": entry.get("error"),
            }
        outcome["filter"] = {"type": filter_type, "value": filter_value}
        print(summary_line(outcome), file=sys.stderr)
        outcomes.append(outcome)

    payload = {
        "ok": all(item["ok"] for item in outcomes),
        "fast": True,
        "full_gate": False,
        "mode": "live",
        "module": args.module,
        "runs": outcomes,
    }
    if tests.get("error"):
        payload["error"] = tests["error"]
    return payload


def field(mapping: object, name: str) -> object:
    """Поле JSON-объекта без учёта регистра: Pipeline отдаёт и camelCase, и PascalCase."""
    if not isinstance(mapping, dict):
        return None
    wanted = name.lower()
    for key, value in mapping.items():
        if str(key).lower() == wanted:
            return value
    return None


def as_float(value: object) -> float:
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


RESULT_NAMES = {
    "passed": "Passed",
    "failed": "Failed",
    "skipped": "Skipped",
    "inconclusive": "Inconclusive",
}


def write_live_report(path: Path, run: dict, results: list, counts: dict, duration: float) -> None:
    """NUnit-совместимый XML живого прогона из `test status --detail full`.

    `test run` в живом редакторе отчёт на диск не пишет, а контракт `test_results` и
    `read_report` читают `TestResults/*.xml` (`test-case/@result`, `@fullname`).
    """
    total = counts["total"]
    verdict = "Passed" if counts["failed"] == 0 else "Failed"
    root = ElementTree.Element(
        "test-run",
        {
            "id": "2",
            "testcasecount": str(total),
            "result": verdict,
            "total": str(total),
            "passed": str(counts["passed"]),
            "failed": str(counts["failed"]),
            "inconclusive": str(counts["inconclusive"]),
            "skipped": str(counts["skipped"]),
            "duration": f"{duration:.3f}",
            "platform": run["platform"],
            "mode": "live",
        },
    )
    suite = ElementTree.SubElement(
        root,
        "test-suite",
        {
            "type": "TestSuite",
            "name": run["name"],
            "result": verdict,
            "total": str(total),
            "passed": str(counts["passed"]),
            "failed": str(counts["failed"]),
            "skipped": str(counts["skipped"]),
        },
    )
    for item in results:
        full_name = str(field(item, "fullName") or field(item, "name") or "?")
        state = str(field(item, "status") or "").lower()
        case = ElementTree.SubElement(
            suite,
            "test-case",
            {
                "name": full_name.rsplit(".", 1)[-1],
                "fullname": full_name,
                "result": RESULT_NAMES.get(state, "Skipped"),
                "duration": f"{as_float(field(item, 'duration')):.3f}",
            },
        )
        if state == "failed":
            failure = ElementTree.SubElement(case, "failure")
            message = ElementTree.SubElement(failure, "message")
            message.text = str(field(item, "message") or "")
    path.parent.mkdir(parents=True, exist_ok=True)
    ElementTree.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def status_from_file(root: Path, run_id: str) -> dict | None:
    """Статус-файл Pipeline для упавшего прогона: CLI отдаёт падение ошибкой без data.

    `test status` пишет статус в `Temp/pipeline_test_status.json`, но при упавших тестах
    возвращает ненулевой код, и CLI теряет полезную нагрузку. Файл удаляется на старте
    нового прогона, поэтому совпадение `id` — признак завершённого именно этого прогона.
    """
    path = root / "Temp" / "pipeline_test_status.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if str(field(data, "id") or "") != run_id:
        return None
    return data


def live_plan_runs(selected: list[dict], config) -> list[dict]:
    """Live-прогоны для выбранных прогонов плана: платформа, режим и таймаут из test_plan."""
    default_timeout = max(run["timeout_seconds"] for run in selected)
    try:
        live_runs = gate_tool.live_test_runs(config, default_timeout)
    except gate_tool.LiveConfigError as exc:
        raise Fatal(str(exc)) from exc
    by_name = {item["name"]: item for item in live_runs}
    chosen: list[dict] = []
    for run in selected:
        base_run = by_name.get(run["name"])
        if base_run is None:
            raise Fatal(f"в test_plan нет live-прогона {run['name']}")
        live_run = dict(base_run)
        live_run["timeout"] = run["timeout_seconds"]
        live_run["timeout_seconds"] = run["timeout_seconds"]
        live_run["results"] = run["results"]
        live_run["log"] = run["log"]
        chosen.append(live_run)
    return chosen


def execute_live(run: dict, cli: str, base: Path, root: Path) -> dict:
    """Один прогон в живом редакторе: test run → опрос test status → NUnit-XML."""
    results_path = target(base, run["results"])
    timeout = run["timeout_seconds"]
    outcome = {
        "name": run["name"],
        "ok": False,
        "code": None,
        "timeout": False,
        "seconds": 0.0,
        "results": rel(results_path, root),
        "log": "",
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "error": None,
        "mode": "live",
    }
    started = time.monotonic()
    deadline = started + timeout

    def finish(error: str | None, code: int | None = None, timed_out: bool = False) -> dict:
        outcome["seconds"] = round(time.monotonic() - started, 2)
        outcome["error"] = error
        outcome["timeout"] = timed_out
        outcome["code"] = code
        outcome["ok"] = error is None
        return outcome

    # Отчёт прошлого запуска не должен выглядеть результатом этого.
    try:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.unlink(missing_ok=True)
    except OSError as exc:
        return finish(f"не удалось подготовить {outcome['results']}: {exc}", 1)

    params = ["--mode", str(run.get("mode") or "editor"), "--async-tests", "true"]
    if run.get("filter"):
        params += [
            "--filter-type",
            str(run.get("filter_type") or "TestName"),
            "--filter",
            str(run["filter"]),
        ]

    try:
        gate_tool.wait_editor_ready(cli, root, deadline)
        print(f"старт {run['name']}: live {run['platform']}, таймаут {timeout} с", file=sys.stderr)

        started_run = None
        while True:
            response = gate_tool.cli_call(cli, root, ["test", "run"], params)
            if response.get("code") == 0:
                started_run = response
                break
            if response.get("no_editor"):
                return finish(
                    "живой Unity Editor не отвечает при test run: "
                    + (response.get("error") or "нет подключённого Pipeline"),
                    1,
                )
            if not response.get("transient"):
                return finish(f"test run не запущен: {response.get('error') or 'команда не выполнена'}", 1)
            if time.monotonic() >= deadline:
                return finish(f"таймаут запуска test run: {response.get('error') or ''}", 124, True)
            time.sleep(gate_tool.POLL_SECONDS)

        run_id = gate_tool.find_operation_id(started_run)
        if not run_id:
            return finish(
                "test run не вернул operation.id асинхронного прогона; live-режим не может ждать результат",
                1,
            )

        last_status: dict | None = None
        last_error = ""
        no_response_since = time.monotonic()
        while True:
            if time.monotonic() >= deadline:
                break
            response = gate_tool.cli_call(cli, root, ["test", "status"], ["--id", run_id, "--detail", "full"])
            status = gate_tool.find_test_status(response, run_id)
            if status is None:
                status = status_from_file(root, run_id)
            if status is not None:
                no_response_since = time.monotonic()
                last_status = status
                state = str(field(status, "status") or "").lower()
                if state == "completed":
                    counts = gate_tool.test_counts(status)
                    raw_results = field(status, "results")
                    results = raw_results if isinstance(raw_results, list) else []
                    outcome["passed"] = counts["passed"]
                    outcome["failed"] = counts["failed"]
                    outcome["skipped"] = counts["skipped"] + counts["inconclusive"]
                    try:
                        write_live_report(
                            results_path, run, results, counts, as_float(field(status, "duration"))
                        )
                    except OSError as exc:
                        return finish(f"отчёт {outcome['results']} не записан: {exc}", 1)
                    reasons: list[str] = []
                    if counts["total"] == 0:
                        reasons.append(f"в отчёте {outcome['results']} нет ни одного теста")
                    if counts["failed"]:
                        names = ", ".join(item["name"] for item in counts["failures"][:MAX_FAILED_NAMES])
                        tail = "…" if len(counts["failures"]) > MAX_FAILED_NAMES else ""
                        reasons.append(f"упали тесты: {names}{tail}")
                    return finish("; ".join(reasons) or None, 1 if reasons else 0)
                if state == "error":
                    message = str(field(status, "message") or "прогон завершился ошибкой")
                    return finish(f"test status: ошибка прогона: {message}", 1)
                if state == "cancelled":
                    return finish("прогон тестов отменён", 130)
                if state == "no_tests":
                    return finish("test status: прогон не найден", 1)
                if state == "superseded":
                    return finish("прогон тестов вытеснен другим прогоном", 1)
                if state == "running" or not state:
                    last_error = "прогон ещё выполняется"
                else:
                    last_error = f"неизвестный статус test status: {state!r}"
            else:
                if response.get("no_editor"):
                    last_error = "редактор не отвечает (нет подключённого Pipeline)"
                elif response.get("transient"):
                    last_error = response.get("error") or "временная ошибка test status"
                else:
                    last_error = response.get("error") or "test status не вернул результат"
                if time.monotonic() - no_response_since >= gate_tool.NO_RESPONSE_SECONDS:
                    return finish(
                        f"test status не отвечает {gate_tool.NO_RESPONSE_SECONDS} с: {last_error}",
                        1,
                    )
            if time.monotonic() >= deadline:
                break
            time.sleep(gate_tool.POLL_SECONDS)

        # Не оставлять долгий прогон в редакторе после таймаута. Отмена — best effort.
        cancelled = False
        try:
            cancel = gate_tool.cli_call(cli, root, ["test", "cancel"], timeout=15)
            cancelled = cancel.get("code") == 0
        except Exception:
            cancelled = False
        detail = (
            f"статус: {str(field(last_status, 'status') or '?')}"
            if last_status
            else (last_error or "ответа нет")
        )
        suffix = "; test cancel отправлен" if cancelled else ""
        return finish(f"таймаут {timeout} с ({run['platform']}): {detail}{suffix}", 124, True)
    except gate_tool.LiveError as exc:
        return finish(str(exc), exc.code, exc.code == 124)


def run_live_plan(selected: list[dict], base: Path, cli: str) -> dict:
    """Полный прогон плана в живом редакторе: EditMode и PlayMode в одном вызове."""
    config = load_config(ROOT)
    live_runs = live_plan_runs(selected, config)
    outcomes: list[dict] = []
    for run in live_runs:
        outcome = execute_live(run, cli, base, ROOT)
        print(summary_line(outcome), file=sys.stderr)
        outcomes.append(outcome)
    return {"ok": all(item["ok"] for item in outcomes), "mode": "live", "runs": outcomes}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Прогон тестов Unity (EditMode и PlayMode) по плану из .modular.json")
    parser.add_argument("--only", help="имена прогонов через запятую, например editmode,playmode")
    parser.add_argument("--fast", action="store_true", help="быстрый фильтрованный прогон модуля; не полный гейт")
    parser.add_argument("--module", help="имя модуля для фильтра сборки <Module>.Tests.EditMode/PlayMode")
    parser.add_argument("--platform", help="платформа быстрого прогона: editmode или playmode (по умолчанию editmode)")
    parser.add_argument("--filter", help="явный фильтр Unity (переопределяет --module)")
    parser.add_argument("--filter-type", default="testName", help="тип фильтра: testName, assembly или category")
    args = parser.parse_args(argv)

    if not args.fast and (args.module or args.filter or args.platform):
        return fail("--module/--filter/--platform доступны только с --fast")

    try:
        plan = load_plan(ROOT)
    except Fatal as exc:
        return fail(str(exc))

    runs = plan["runs"]
    if args.only:
        wanted = [name.strip() for name in args.only.split(",") if name.strip()]
        known = [run["name"] for run in runs]
        unknown = [name for name in wanted if name not in known]
        if unknown:
            return fail(f"неизвестные прогоны: {', '.join(unknown)} (в плане: {', '.join(known)})")
        runs = [run for run in runs if run["name"] in wanted]
    if not runs:
        return fail("план не содержит прогонов для запуска")

    results_dir = Path(plan["results_dir"])
    base = results_dir if results_dir.is_absolute() else ROOT / results_dir

    if args.fast:
        try:
            requested_type = filter_type_name(args.filter_type)
            if not args.module and not args.filter:
                raise Fatal("--fast требует --module или --filter")
            selected = select_fast_runs(runs, args)
            state, cli, error = live_fast_state()
        except Fatal as exc:
            return fail(str(exc))
        if state == "unreachable":
            payload = {
                "ok": False,
                "fast": True,
                "full_gate": False,
                "mode": "live",
                "module": args.module,
                "error": error,
                "runs": [],
            }
            return emit(payload, 1)
        if state == "live":
            payload = run_fast_live(plan, selected, args, requested_type, cli or "")
        else:
            payload = run_fast_batch(plan, selected, args, requested_type, base)
        return emit(payload, 0 if payload["ok"] else 1)

    state, cli, error = live_fast_state()
    if state == "unreachable":
        payload = {"ok": False, "mode": "live", "error": error, "runs": []}
        return emit(payload, 1)
    if state == "live":
        try:
            payload = run_live_plan(runs, base, cli or "")
        except Fatal as exc:
            return fail(str(exc))
        return emit(payload, 0 if payload["ok"] else 1)

    outcomes: list[dict] = []
    for run in runs:
        outcome = execute(run, plan["unity"], base, ROOT)
        print(summary_line(outcome), file=sys.stderr)
        outcomes.append(outcome)

    payload = {"ok": all(item["ok"] for item in outcomes), "mode": "batch", "runs": outcomes}
    return emit(payload, 0 if payload["ok"] else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
