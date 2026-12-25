#!/usr/bin/env python3
"""bootstrap_project.py — создать новый Unity-проект в приватном GitHub.

    tools/bootstrap_project.py --repo IWeeskey/MyGame
    tools/bootstrap_project.py --repo MyGame --description "..." --unity-version 6000.3.8f1

Создаёт проект через Unity CLI, раскладывает рамку и tools оркестратора, ставит
Unity-пакеты (Pipeline, Test Framework, UGUI, QA Bridge), создаёт стартовый модуль
Core, ветки main/dev, метки GitHub, README и Docs и прогоняеет начальный гейт.

Репозиторий всегда приватный. Нужны git, gh (токен берётся из credential manager),
Unity CLI и установленный Unity Editor. Вывод — JSON в stdout, код 0 при успехе.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import Fatal, emit, ensure_gh_token, fail  # noqa: E402

PRODUCT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = PRODUCT_ROOT / "templates" / "project"
UNITY_EDITOR_TEMPLATES = PRODUCT_ROOT / "templates" / "unity"
QA_BRIDGE_REF = "v0.4.1"
QA_BRIDGE_GIT = (
    "https://github.com/IWeeskey/dsh-modular-orchestrator.git"
    "?path=/unity/com.iweeskey.qa-bridge#" + QA_BRIDGE_REF
)
QA_BRIDGE_PACKAGE = "com.iweeskey.qa-bridge"
TYPOGRAPHY_REF = "v0.8.0"
TYPOGRAPHY_GIT = (
    "https://github.com/IWeeskey/dsh-modular-orchestrator.git"
    "?path=/unity/com.iweeskey.ui-typography#" + TYPOGRAPHY_REF
)
TYPOGRAPHY_PACKAGE = "com.iweeskey.ui-typography"
UNITY_PACKAGES = {
    "com.unity.pipeline": "1.1.0",
    "com.unity.test-framework": "1.6.0",
    "com.unity.ugui": "2.0.0",
}
DEFAULT_UNITY_TEMPLATE = "com.unity.template.3d"
REPO_PART = re.compile(r"^[A-Za-z0-9._-]+$")

LABELS = (
    ("target:dev", "0E8A16", "Задача для текущей разработки"),
    ("type:feature", "A2EEEF", "Новая возможность"),
    ("type:bug", "D73A4A", "Исправление поведения"),
    ("type:refactor", "5319E7", "Перестройка кода без изменения поведения"),
    ("type:perf", "FBCA04", "Оптимизация производительности"),
    ("type:docs", "0075CA", "Документация"),
    ("type:test", "0E8A16", "Проверка поведения, не изменение продукта"),
    ("type:build", "C5DEF5", "Сборка и пайплайн"),
    ("type:chore", "FEF2C0", "Инфраструктура и обслуживание"),
)


@dataclass(frozen=True)
class ProjectSpec:
    owner: str
    name: str
    actor: str
    description: str
    path: Path
    unity_version: str
    unity_template: str
    unity_editor: Path
    include_qa_bridge: bool
    python_version: str

    @property
    def repo(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def project_name(self) -> str:
        return self.path.name


def command(args: list[str], cwd: Path | None = None, timeout: int | None = None) -> subprocess.CompletedProcess:
    """Внешняя команда без падений: текст UTF-8, ошибка в объекте результата."""
    try:
        return subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise Fatal(f"не найдена команда: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise Fatal(f"команда превысила таймаут {timeout} с: {' '.join(map(str, args))}") from exc


def require_ok(proc: subprocess.CompletedProcess, what: str) -> str:
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()
        if len(tail) > 2000:
            tail = tail[-2000:]
        raise Fatal(f"{what} завершилась с кодом {proc.returncode}: {tail}")
    return proc.stdout.strip()


def text_tail(text: str, limit: int = 1200) -> str:
    text = (text or "").strip()
    return text[-limit:] if len(text) > limit else text


def parse_repo(value: str, actor: str) -> tuple[str, str]:
    raw = value.strip()
    if raw.endswith(".git"):
        raw = raw[:-4]
    if "/" in raw:
        owner, name = raw.split("/", 1)
    else:
        owner, name = actor, raw
    if not owner or not name or not REPO_PART.fullmatch(owner) or not REPO_PART.fullmatch(name):
        raise Fatal(f"некорректное имя репозитория: {value}")
    return owner, name


def gh_login() -> str:
    proc = command(["gh", "api", "user", "--jq", ".login"], timeout=60)
    return require_ok(proc, "gh api user").strip()


def default_target(repo_name: str) -> Path:
    cwd = Path.cwd().resolve()
    parent = cwd.parent if (cwd / ".git").exists() else cwd
    return parent / repo_name


def find_unity_cli(explicit: str | None) -> Path:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get("UNITY_CLI")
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
            return path.resolve()
    raise Fatal(
        "Unity CLI не найден. Установи Unity CLI и добавь его в PATH, "
        "либо передай --unity-cli <путь>."
    )


def version_key(version: str) -> tuple:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)([a-z])(\d+)", version)
    if not match:
        return (0, 0, 0, "", 0)
    return tuple(int(part) for part in match.groups()[:3]) + (match.group(4), int(match.group(5)))


def installed_editors(cli: Path) -> list[dict]:
    proc = command([str(cli), "editors", "--installed", "--json"], timeout=90)
    output = require_ok(proc, "Unity CLI editors --installed")
    try:
        payload = json.loads(output)
        data = payload.get("data", payload)
    except json.JSONDecodeError as exc:
        raise Fatal(f"Unity CLI вернул не JSON: {text_tail(output)}") from exc
    if not isinstance(data, list):
        raise Fatal("Unity CLI не вернул список установленных редакторов")
    return [item for item in data if isinstance(item, dict) and item.get("version")]


def pick_editor(cli: Path, unity_version: str | None) -> tuple[str, Path]:
    editors = installed_editors(cli)
    if not editors:
        raise Fatal("Unity Editor не установлен: `unity editors --installed` пуст")
    if unity_version:
        matches = [item for item in editors if item.get("version") == unity_version]
        if not matches:
            versions = ", ".join(sorted((str(item["version"]) for item in editors), key=version_key))
            raise Fatal(f"Unity {unity_version} не установлен; доступны: {versions}")
        chosen = matches[0]
    else:
        defaults = [item for item in editors if item.get("default")]
        chosen = defaults[0] if defaults else max(editors, key=lambda item: version_key(str(item["version"])))
    location = Path(str(chosen.get("location") or ""))
    if not location.is_file():
        raise Fatal(f"Unity {chosen['version']} найден, но нет редактора: {location}")
    return str(chosen["version"]), location


def copy_filtered(source: Path, destination: Path) -> None:
    shutil.copytree(
        source,
        destination,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )


def unity_editor_templates() -> list[Path]:
    """Все Editor-guard шаблоны Unity: PlayModeFocusGuard, PrepareBranchSwitch и будущие."""
    if not UNITY_EDITOR_TEMPLATES.is_dir():
        raise Fatal(f"нет каталога Editor-шаблонов Unity: {UNITY_EDITOR_TEMPLATES}")
    templates = sorted(UNITY_EDITOR_TEMPLATES.glob("*.cs"))
    if not templates:
        raise Fatal(f"в {UNITY_EDITOR_TEMPLATES} нет Editor-guard скриптов (*.cs)")
    return templates


def install_framework(target: Path) -> None:
    """Скопировать рамку проекта, tools и Editor guard из пакета оркестратора."""
    if not TEMPLATE_ROOT.is_dir():
        raise Fatal(f"нет шаблона проекта: {TEMPLATE_ROOT}")
    for name in ("CLAUDE.md", ".gitattributes", ".modular.json"):
        source = TEMPLATE_ROOT / name
        if not source.is_file():
            raise Fatal(f"в шаблоне проекта нет {name}")
        shutil.copy2(source, target / name)
    for name in ("Docs", ".github", ".githooks"):
        source = TEMPLATE_ROOT / name
        if source.is_dir():
            copy_filtered(source, target / name)
    tools_source = PRODUCT_ROOT / "tools"
    if not tools_source.is_dir():
        raise Fatal(f"нет каталога tools: {tools_source}")
    copy_filtered(tools_source, target / "tools")
    guard_dir = target / "Assets" / "Editor"
    guard_dir.mkdir(parents=True, exist_ok=True)
    for guard in unity_editor_templates():
        shutil.copy2(guard, guard_dir / guard.name)


def write_gitignore(target: Path) -> None:
    (target / ".gitignore").write_text(
        """Library/
Temp/
Logs/
obj/
Build/
Builds/
UserSettings/
MemoryCaptures/
*.csproj
*.sln
*.user
.vs/
.idea/
.vsconfig
.cache/
TestResults/
__pycache__/
*.pyc

.DS_Store
Thumbs.db
""",
        encoding="utf-8",
    )


def update_manifest(target: Path, include_qa_bridge: bool) -> dict:
    path = target / "Packages" / "manifest.json"
    if not path.is_file():
        raise Fatal("Unity не создал Packages/manifest.json")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    dependencies = manifest.setdefault("dependencies", {})
    if not isinstance(dependencies, dict):
        raise Fatal("Packages/manifest.json: dependencies должен быть объектом")
    dependencies.update(UNITY_PACKAGES)
    if include_qa_bridge:
        dependencies[QA_BRIDGE_PACKAGE] = QA_BRIDGE_GIT
    dependencies[TYPOGRAPHY_PACKAGE] = TYPOGRAPHY_GIT
    manifest["dependencies"] = dict(sorted(dependencies.items()))
    # QA Bridge ставится только как зависимость. Его собственные PlayMode-тесты требуют
    # старого UnityEngine.Input и не должны попадать в тестовый прогон проекта
    # (activeInputHandler: 1). В testables живут только тестовые сборки проекта.
    testables = sorted({
        str(item)
        for item in manifest.get("testables", [])
        if str(item) not in (QA_BRIDGE_PACKAGE, TYPOGRAPHY_PACKAGE)
    })
    if testables:
        manifest["testables"] = testables
    else:
        manifest.pop("testables", None)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest["dependencies"]


def write_modular_config(target: Path, editor: Path) -> None:
    config_path = target / ".modular.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["module_roots"] = ["Assets/Modules"]
    config["protected_branches"] = ["main", "dev"]
    config["test_results"] = "TestResults/*.xml"
    # test_plan — единый источник платформы для batch-раннера (tools/run_tests.py) и
    # live-гейта (unity command test run). Build и тесты запускаются скрыто: batchmode
    # не должен поднимать окно и забирать фокус.
    config["test_plan"] = {
        "unity": str(editor),
        "results_dir": "TestResults",
        "runs": [
            {
                "name": "editmode",
                "platform": "EditMode",
                "results": "editmode.xml",
                "log": "editmode.log",
                "timeout_seconds": 600,
            }
        ],
    }
    config["commands"] = {
        "build": f'python tools/unity_batch.py "{editor}" -batchmode -nographics -quit -projectPath . -logFile -',
        "test": "python tools/run_tests.py",
        "test_module": "python tools/run_tests.py --fast --module {module}",
        "lint": "python tools/requirements.py",
        "api_snapshot": "python tools/api_snapshot.py --check",
    }
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def package_version_for_docs(name: str, version: str) -> tuple[str, str]:
    if name == QA_BRIDGE_PACKAGE and version.startswith("https://"):
        return f"Git `{QA_BRIDGE_REF}`", "приватный Git"
    if name == TYPOGRAPHY_PACKAGE and version.startswith("https://"):
        return f"Git `{TYPOGRAPHY_REF}`", "приватный Git"
    return f"`{version}`", "`Packages/manifest.json`"


def package_ref(name: str, version: str) -> str:
    """Короткая ссылка на Git-пакет для машинного отчёта bootstrap."""
    if not version.startswith("https://"):
        return version
    if name == QA_BRIDGE_PACKAGE:
        return QA_BRIDGE_REF
    if name == TYPOGRAPHY_PACKAGE:
        return TYPOGRAPHY_REF
    return version


def write_requirements(spec: ProjectSpec, dependencies: dict) -> None:
    table = ["| Пакет | Версия | Зачем | Источник |", "|---|---|---|---|"]
    reasons = {
        "com.unity.pipeline": "Unity CLI, скриншоты и команды QA Bridge",
        "com.unity.test-framework": "EditMode/PlayMode прогоны",
        "com.unity.ugui": "UGUI и зависимость QA Bridge",
        QA_BRIDGE_PACKAGE: "адаптер Контура 2 (UGUI) и Profiler guard",
        TYPOGRAPHY_PACKAGE: "глобальные типографические роли (TMP), профиль и редакторское окно",
    }
    for name, version in sorted(dependencies.items()):
        if name.startswith("com.unity.modules."):
            continue
        version_text, source = package_version_for_docs(name, str(version))
        table.append(f"| `{name}` | {version_text} | {reasons.get(name, 'зависимость проекта')} | {source} |")
    profiler_check = (
        "`unity command 'qa profiler' --action status`"
        if spec.include_qa_bridge
        else "вручную в Unity Editor (окно Profiler закрыто, запись выключена)"
    )
    content = f"""# Требования к проекту

```yaml
requires:
  stack: unity
  engine_version: {spec.unity_version}
  script_runtime: "Mono / IL2CPP"
  platforms: [Windows]
  package_lock: Packages/packages-lock.json
  python: "{spec.python_version}"
  node: null
  verify: python tools/gate.py --only build
```

## 1. Движок и рантайм

- Unity **{spec.unity_version}**;
- бэкенд скриптов: Mono (IL2CPP — при сборке);
- платформа: Windows;
- **Profiler выключен по умолчанию**: включать только для отладки
  производительности/памяти/draw calls и сразу выключать; проверка —
  {profiler_check}.

## 2. Пакеты и версии

{chr(10).join(table)}

Версии сверяются с `Packages/packages-lock.json`; lock-файл коммитится.
Все созданные агентом пакеты и репозитории должны жить в приватном Git.

## 3. Инструменты разработки

| Инструмент | Версия | Обязателен |
|---|---|---|
| Unity | {spec.unity_version} | да |
| Unity CLI | установлен | для `unity command` |
| Python | {spec.python_version} | да, для `tools/` |
| git | установлен | да |
| gh | установлен | для задач в GitHub |

## 4. Окружение

- `GH_TOKEN` берётся из credential manager через `python tools/gh_token.py`;
- секреты вне репозитория.

## 5. Как проверить

```
python tools/gate.py
```

## 6. Чего не хватает прямо сейчас

- всё необходимое для стартового гейта установлено.
"""
    (spec.path / "Docs" / "requirements.md").write_text(content, encoding="utf-8")


def write_architecture(spec: ProjectSpec) -> None:
    content = f"""# Архитектура проекта

{spec.description}

## Слои и корни

```
{spec.project_name}/
  CLAUDE.md              ← правила менеджера
  Docs/                  ← требования, модули, сценарии, решения
  Assets/Modules/Core/   ← стартовый модуль
  Assets/Art/            ← единый общий арт-корень
  Assets/Fonts/          ← Source/ (шрифты человека) и Generated/ (TMP-шрифты пакета)
  tools/                 ← CLI оркестратора
```

- **требования** — `Docs/requirements.md`, читаются первым файлом;
- **модуль** = папка со своим `CLAUDE.md`; в нём код, `Docs/` и тесты;
- **контракт** — публичный документ модуля `Docs/modules/<Module>.md`;
- **сценарий** — кросс-модульный поток в `Docs/scenarios/`.

## Ассеты и арт

Все runtime-картинки проекта лежат в **одном общем арт-корне**, вне кодовых модулей.
В Unity это `Assets/Art/`; код остаётся в `Assets/Modules/<M>/`, а ассеты — общий
проектный ресурс, на который модули только ссылаются. Дублировать PNG в модулях и
раскладывать их по именам кодовых модулей нельзя.

```
Assets/Art/                          ← единый арт-корень проекта
  Sprites/                           ← всё, что рендерится как Sprite
    UI/                              ← все арты интерфейса: плашки, рамки, попапы, кнопки, иконки
    World/                           ← игровое поле/окружение (2D и 3D)
      <WorldName>/                   ← у каждого мира/биома/локации своя подпапка
    Characters/<Character>/
    Common/                          ← только общее для нескольких доменов
  Textures/                          ← Texture2D для материалов; НЕ атласы
    World/<WorldName>/<Material>/    ← albedo, normal, roughness, mask, AO, height, ...
    Characters/<Character>/<Material>/
    Effects/<EffectName>/            ← текстуры эффектов/частиц; отдельно, не в атлас
  Atlases/                           ← настроенные SpriteAtlas-ассеты
    UI/
    World/<WorldName>/
```

1. **Один корень.** Все спрайты, текстуры, атласы — только под `Assets/Art/…`;
   в модулях кода и их `Docs/` картинок нет. В не-Unity проектах — `Art/Sprites/…`,
   `Art/Textures/…`, `Art/Atlases/…`.
2. **Назначение → глобальный домен → мир/материал.** Верхнее деление — `Sprites/`
   или `Textures/`, затем `UI`, `World`, `Characters`, `Common`, затем
   `<WorldName>/<Material>/<EffectName>`. Названия кодовых модулей (`Core`, `Inventory`)
   для папок арта не используются. В 3D каждый мир получает свою ветку.
3. **Все спрайты — Sprite и в настроенном атласе.** Всё, что используется как
   `Image`/`SpriteRenderer`, импортируется как `Sprite (2D and UI)`; для Sliced задаются
   border-ы, для Tiled — бесшовные периоды. Каждый такой спрайт входит в настроенный
   `SpriteAtlas` из `Assets/Art/Atlases/<Domain>/` (например, `Atlases/UI/…`) с
   `includeInBuild`. Настройки и проверка швов — в скилле `unity-ui-slicing`.
   Спрайт вне атласа — незавершённая задача.
4. **Текстуры материалов — не атласы.** `albedo`, `normal`, `metallic`, `roughness`,
   `AO`, `mask`, `height` и т. п. лежат в `Textures/<Domain>/<World>/<Material>/`
   (или у персонажа/материала), импортируются как `Texture2D` с нужными sRGB/linear,
   Normal Map и т. п. и **не** пакуются в SpriteAtlas.
5. **Эффекты — отдельно и не в атлас.** Текстуры частиц, трейлов, вспышек и т. п. лежат
   в `Textures/Effects/<EffectName>/`; они не `Sprites` и не пакуются в атласы.
6. **Общий ресурс, не собственность модуля.** Задача, меняющая `Assets/Art`, указывает
   арт-домен; `modular-ui-art-worker` может менять согласованный арт-домен (и свой
   модуль), остальные воркеры арт без задачи не трогают. Два агента не правят один
   арт-домен или атлас одновременно — как со сценами и префабами.
7. **Unity-специфика.** Переносить ассеты только с `.meta`, не пересоздавать файл;
   в другом движке — эквивалентные настройки импорта/атласов и та же структура папок.

## Шрифты и типографика

Шрифты — общий проектный ресурс, но отдельный корень:

```
Assets/Fonts/
  Source/                  ← .ttf/.otf; кладёт человек
  Generated/               ← TMP_FontAsset; создаёт пакет, руками не править
Assets/Settings/TypographyProfile.asset   ← глобальный профиль «роль → шрифт»
```

1. Исходные шрифты — только в `Assets/Fonts/Source/` (рекурсивно), не в модулях.
   Сгенерированные TMP-ассеты — в `Assets/Fonts/Generated/`; вручную их не правят.
2. Профиль `Assets/Settings/TypographyProfile.asset` назначает шрифт ролям.
   Стартовые роли: `Title`, `Subtitle`, `Body`, `Button`, `Caption`, `Label`; список
   расширяется (`Tooltip`, `PopupTitle`, `Accent`, …). На TMP-тексте — компонент
   `TypographyRole`; ссылку на шрифт в `TMP_Text` вручную не меняют. Размер, цвет и
   выравнивание остаются локальными.
3. Пакет `com.iweeskey.ui-typography` (TMP-first) даёт окно
   `Tools → Modular → Typography`: синхронизация шрифтов из `Source/`, создание
   недостающих TMP-ассетов в `Generated/`, назначение шрифтов ролям и применение.
   Профиль и папки создаются автоматически; пакет уже подключён зависимостью проекта.
4. `TypographyRole` берёт шрифт из профиля при включении/валидации. Роль без шрифта —
   предупреждение, а не молчаливый системный шрифт.
5. Поддерживается TextMeshPro (`TMP_Text` / `TMP_FontAsset`); legacy `Text` не входит.
   Для отсутствующих глифов используй fallback-шрифты TMP.

## Модули

- `Core` (`Assets/Modules/Core`) — стартовый модуль проекта; держит
  `CoreInfo.ProjectName` и показывает минимальную раскладку модуля.

Карта строится командой `python tools/repomap.py`; шапки `CLAUDE.md` — источник
истины для связей.

## Правила

1. Зависимости модулей — DAG, циклы запрещены.
2. Модуль знает только контракт соседа, а не его внутренности.
3. Публичная поверхность меняется только вместе с `Docs/modules/<Module>.md`.
4. Одна задача — не больше трёх модулей.
5. Сцены и префабы правит один агент за раз.
6. Логика и UI разделены presenter'ом; presenter тестируется без сцены.
7. Код — только в `Scripts/` модуля (исключение — `Tests/`).
8. Unity Profiler по умолчанию выключен; включать только на время отладки.
9. Задачи группируются по модулям: один активный агент на модуль; все задачи модуля —
   одному агенту одним пакетом; независимые модули — параллельно в общей ветке партии.
10. Ветка, коммит и PR могут содержать несколько задач разных модулей; в коммите
    перечислены все `#N`. Воркеры тесты не запускают; полный гейт — один раз после
    мержа партии в целевую ветку, не до PR.

## Сборка и проверки

Команды и таймауты объявлены в `.modular.json`. Полный гейт — `python tools/gate.py` —
запускается один раз после мержа партии в целевую ветку; до PR его не запускают, а
воркеры тесты не запускают. При подключённом живом Unity Editor гейт идёт в live-режиме
и не закрывает редактор; без него коллективные команды запускают Unity скрыто
(`tools/unity_batch.py`/`tools/run_tests.py`), чтобы batchmode не забирал фокус.
"""
    (spec.path / "Docs" / "architecture.md").write_text(content, encoding="utf-8")


def write_readme(spec: ProjectSpec, dependencies: dict) -> None:
    packages = ", ".join(f"`{name}`" for name in sorted(dependencies) if not name.startswith("com.unity.modules."))
    qa_paragraph = ""
    profiler_note = "вручную в Unity Editor (окно Profiler закрыто, запись выключена)"
    if spec.include_qa_bridge:
        profiler_note = "`unity command 'qa profiler' --action status` → `isOff: true`"
        qa_paragraph = """
Unity Pipeline даёт команды `unity command '...'`; QA Bridge предоставляет
`qa ui`, `qa click/tap/scroll/drag/pinch/pointer`, `qa viewport` и
`qa profiler --action status|off`. Клавиатурный ввод в QA Bridge намеренно не
входит: текстовые поля заполняются кодом. Подробности — в README пакета
`com.iweeskey.qa-bridge`.
"""
    typography_paragraph = """
`com.iweeskey.ui-typography` даёт глобальные роли шрифтов для TMP: исходные `.ttf`/`.otf`
кладутся в `Assets/Fonts/Source`, TMP-шрифты генерируются в `Assets/Fonts/Generated`,
профиль `Assets/Settings/TypographyProfile.asset` назначает шрифт ролям
`Title`/`Subtitle`/`Body`/`Button`/`Caption`/`Label`. Окно — `Tools → Modular → Typography`;
на тексте — компонент `TypographyRole`. Шрифт текста не задаётся вручную в каждом
`TMP_Text`. Подробности — в README пакета.
"""
    content = f"""# {spec.project_name}

{spec.description}

Unity **{spec.unity_version}** · UI: UGUI · шаблон: `{spec.unity_template}` ·
репозиторий: `{spec.repo}`.

## Быстрый старт

1. Открой проект в Unity {spec.unity_version}; редактор подтянет пакеты из
   `Packages/manifest.json`.
2. Запусти гейт (с открытым редактором он идёт в live-режиме, без него — скрытым batch):

   ```powershell
   python tools/gate.py
   ```

3. Для работы менеджера DSH открой сессию `modular-manager` с рабочим каталогом —
   корнем этого проекта. Задачи — обычные GitHub issues с меткой `target:dev`
   (и, при желании, `type:*`).

## Структура

- `CLAUDE.md` — правила менеджера;
- `Docs/` — требования, архитектура, тестирование, контракты модулей;
- `Assets/Modules/Core/` — стартовый модуль;
- `Assets/Fonts/Source/` и `Assets/Fonts/Generated/` — шрифты и TMP-ассеты типографики;
- `tools/` — CLI оркестратора (`task`, `gate`, `repomap`, `requirements`, ...);
- `api/` — снимки публичной поверхности модулей;
- `.githooks/` — локальные проверки коммитов и push.

## Пакеты

Установлены: {packages}.
{qa_paragraph}
{typography_paragraph}

## Git

- ветки: `main` — выпуск, `dev` — интеграция; партия задач — общая ветка от `dev`
  (`tasks/<N>-<slug>` или `tasks/batch-<slug>`, имя задаёт менеджер);
- ветки партий не удаляются;
- коммиты: `#<N>[,<N>...] <type>(<scope>[,<scope>...]): <что>` без соавторства;
- после клонирования включи хуки: `pwsh .githooks/install.ps1`;
- тело коммита и проверки — `Docs/commit-style.md`, `tools/gate.py`;
- метки созданы: `target:dev` и `type:feature|bug|refactor|perf|docs|test|build|chore`.

Пример задачи:

```powershell
gh issue create --label target:dev --label type:feature `
  --title "..." --body "..."
```

## Profiler

Profiler Unity выключен по умолчанию. Включать только для отладки
производительности, памяти, draw calls и сразу выключать; проверка — {profiler_note}.

## Документация

- [Требования](Docs/requirements.md)
- [Архитектура](Docs/architecture.md)
- [Тестирование](Docs/testing.md)
- [Контракт Core](Docs/modules/Core.md)
"""
    (spec.path / "README.md").write_text(content, encoding="utf-8")


def write_starter_module(spec: ProjectSpec) -> None:
    module = spec.path / "Assets" / "Modules" / "Core"
    scripts = module / "Scripts"
    tests = module / "Tests" / "EditMode"
    docs = module / "Docs"
    for path in (scripts, tests, docs, spec.path / "Docs" / "modules", spec.path / "api"):
        path.mkdir(parents=True, exist_ok=True)
    literal = json.dumps(spec.project_name, ensure_ascii=False)

    (module / "CLAUDE.md").write_text(
        f"""# Модуль Core

```yaml
module: Core
id: core
path: Assets/Modules/Core
owner: {spec.actor}
uses: []
requires: []
contract: Docs/modules/Core.md
test:
  editmode: unity-editmode
  playmode: null
```

## Что делает модуль

Стартовый модуль проекта. Хранит стабильное имя проекта для других модулей и
служит образцом раскладки: `Scripts/`, `Docs/`, `Tests/`.

## Раскладка

```
Core/
  CLAUDE.md
  Scripts/        ← код модуля
  Docs/           ← внутреннее устройство
  Tests/EditMode/ ← тестовая сборка
```

## Ассеты и шрифты

Картинки и шрифты лежат не в модуле, а в общих корнях проекта по
`Docs/architecture.md`: `Assets/Art/` (спрайты/текстуры/атласы) и `Assets/Fonts/`
(`Source/`, `Generated/`). Не копируй их в модуль. Текст использует компонент
`TypographyRole`; глобальный профиль — `Assets/Settings/TypographyProfile.asset`.

## Тесты и отладка

- EditMode-тест проверяет публичный контракт;
- тесты проверяют поведение и риски, а не каждый метод: один тест на критерий приёмки
  или регрессию; запрещены тривиальные и дублирующие тесты;
- PlayMode не нужен: чистая логика;
- отладочный лог в прод не попадает.

## Правила для исполнителя

1. Правь только файлы внутри этого каталога.
2. Начни с `Docs/modules/Core.md` и `Docs/style.md` в корне.
3. Шелл есть, но в пакетной работе Unity-тесты не запускай: один общий прогон делает менеджер/интегратор после пачки. `tools/gate.py` и полный гейт не запускай. Живой Unity Editor не закрывай и не перезапускай; `editor quit` и `editor focus` не вызывай, Unity напрямую не запускай.
4. Тесты пиши по модулю после завершения всех правок модуля; тест должен уметь падать. Не переключай ветки, не коммить и не делай PR — это делает менеджер.
5. Обнови контракт и внутреннюю документацию в той же правке.
6. Публичные сигнатуры не меняй без требования в задаче.
""",
        encoding="utf-8",
    )
    (docs / "architecture.md").write_text(
        """# Устройство Core

`CoreInfo` — статический класс с публичной константой имени проекта. Состояния
и зависимостей от движка нет; модуль не знает о сценах и UI.

Публичный контракт и пример использования — `Docs/modules/Core.md`.
""",
        encoding="utf-8",
    )
    (scripts / "Core.asmdef").write_text(
        json.dumps(
            {
                "name": "Core",
                "rootNamespace": "Core",
                "references": [],
                "includePlatforms": [],
                "excludePlatforms": [],
                "allowUnsafeCode": False,
                "overrideReferences": False,
                "precompiledReferences": [],
                "autoReferenced": True,
                "defineConstraints": [],
                "versionDefines": [],
                "noEngineReferences": False,
            },
            indent=4,
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts / "CoreInfo.cs").write_text(
        f"""namespace Core
{{
    public static class CoreInfo
    {{
        public const string ProjectName = {literal};
    }}
}}
""",
        encoding="utf-8",
    )
    (tests / "Core.Tests.EditMode.asmdef").write_text(
        json.dumps(
            {
                "name": "Core.Tests.EditMode",
                "rootNamespace": "Core.Tests",
                "references": ["Core", "UnityEngine.TestRunner", "UnityEditor.TestRunner"],
                "includePlatforms": ["Editor"],
                "excludePlatforms": [],
                "allowUnsafeCode": False,
                "overrideReferences": True,
                "precompiledReferences": ["nunit.framework.dll"],
                "autoReferenced": False,
                "defineConstraints": ["UNITY_INCLUDE_TESTS"],
                "versionDefines": [],
                "noEngineReferences": False,
            },
            indent=4,
        )
        + "\n",
        encoding="utf-8",
    )
    (tests / "CoreInfoTests.cs").write_text(
        f"""using NUnit.Framework;

namespace Core.Tests
{{
    public sealed class CoreInfoTests
    {{
        [Test]
        public void ProjectName_MatchesBootstrapName()
        {{
            Assert.AreEqual({literal}, CoreInfo.ProjectName);
        }}
    }}
}}
""",
        encoding="utf-8",
    )
    (spec.path / "Docs" / "modules" / "Core.md").write_text(
        f"""# Core

## Зачем

Стартовый модуль проекта `{spec.project_name}`: даёт стабильное имя проекта и
пример минимального модуля с публичным контрактом.

## Зависимости

uses: —

## Как начать

Тип доступен сразу, инициализация не нужна.

## Контракт

- C1: `CoreInfo.ProjectName` равно `{literal}`.

## Публичный API

- `Core.CoreInfo` — `public const string ProjectName`.

## Ограничения

Модуль не зависит от сцен, UI и других модулей.
""",
        encoding="utf-8",
    )


def write_python_version(spec: ProjectSpec) -> None:
    (spec.path / ".python-version").write_text(spec.python_version + "\n", encoding="utf-8")


def prepare_files(spec: ProjectSpec, dependencies: dict) -> None:
    install_framework(spec.path)
    write_gitignore(spec.path)
    write_python_version(spec)
    write_modular_config(spec.path, spec.unity_editor)
    write_requirements(spec, dependencies)
    write_architecture(spec)
    write_readme(spec, dependencies)
    write_starter_module(spec)


def init_git(spec: ProjectSpec) -> None:
    for key in ("user.name", "user.email"):
        probe = command(["git", "config", "--get", key], cwd=spec.path, timeout=30)
        if probe.returncode != 0 or not probe.stdout.strip():
            raise Fatal(f"git config {key} не задан: настрой пользователя Git перед bootstrap")
    if (spec.path / ".git").exists():
        raise Fatal(f"в {spec.path} уже есть .git")
    proc = command(["git", "init", "-b", "main"], cwd=spec.path, timeout=60)
    require_ok(proc, "git init")


def commit_initial(spec: ProjectSpec) -> None:
    """Первый коммит нужен гейту: его состояние привязано к HEAD."""
    add = command(["git", "add", "-A"], cwd=spec.path, timeout=120)
    require_ok(add, "git add")
    commit = command(
        ["git", "-c", "core.hooksPath=", "commit", "-m", "chore: bootstrap project framework"],
        cwd=spec.path,
        timeout=120,
    )
    if commit.returncode != 0:
        raise Fatal(f"git commit не прошёл: {text_tail(commit.stderr or commit.stdout)}")


def gh_repo_exists(owner: str, name: str) -> bool:
    proc = command(["gh", "repo", "view", f"{owner}/{name}", "--json", "name"], timeout=60)
    if proc.returncode == 0:
        return True
    message = f"{proc.stdout}\n{proc.stderr}"
    if any(marker in message for marker in ("Could not resolve to a Repository", "Not Found", "HTTP 404")):
        return False
    raise Fatal(f"не удалось проверить репозиторий {owner}/{name}: {text_tail(message)}")


def run_initial_gate(spec: ProjectSpec, timeout: int) -> dict | None:
    snapshot = command(
        [sys.executable, str(spec.path / "tools" / "api_snapshot.py"), "--write"],
        cwd=spec.path,
        timeout=120,
    )
    require_ok(snapshot, "api_snapshot.py --write")
    proc = command(
        [sys.executable, str(spec.path / "tools" / "gate.py"), "--timeout", str(timeout)],
        cwd=spec.path,
        timeout=timeout + 60,
    )
    stdout = proc.stdout.strip()
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        payload = None
    if proc.returncode != 0 or not payload or not payload.get("ok"):
        detail = ""
        if payload:
            bad = [c for c in payload.get("checks", []) if not c.get("ok")]
            detail = "; ".join(f"{c['name']}: {text_tail(str(c.get('output_tail', '')), 400)}" for c in bad)
        if not detail:
            detail = text_tail(stdout or proc.stderr, 1000)
        raise Fatal(f"начальный гейт красный: {detail or 'см. лог'}")
    return payload


def create_remote(spec: ProjectSpec, dependencies: dict, gate: dict | None) -> dict:
    # Гейт уже импортировал проект и создал .meta/обновил lock; вносим их в тот же
    # начальный коммит.
    add = command(["git", "add", "-A"], cwd=spec.path, timeout=120)
    require_ok(add, "git add")
    amend = command(
        ["git", "-c", "core.hooksPath=", "commit", "--amend", "--no-edit"],
        cwd=spec.path,
        timeout=120,
    )
    if amend.returncode != 0:
        raise Fatal(f"git commit --amend не прошёл: {text_tail(amend.stderr or amend.stdout)}")
    # GitHub repo is created only after local preparation and gate.
    if gh_repo_exists(spec.owner, spec.name):
        raise Fatal(f"репозиторий {spec.repo} уже существует")
    create = command(
        [
            "gh", "repo", "create", spec.repo,
            "--private",
            "--description", spec.description,
        ],
        timeout=180,
    )
    require_ok(create, "gh repo create")
    remote = command(["git", "remote", "add", "origin", f"https://github.com/{spec.repo}.git"], cwd=spec.path, timeout=30)
    require_ok(remote, "git remote add")
    branch_dev = command(["git", "branch", "dev"], cwd=spec.path, timeout=30)
    require_ok(branch_dev, "git branch dev")
    for branch in ("main", "dev"):
        push = command(["git", "push", "-u", "origin", branch], cwd=spec.path, timeout=300)
        if push.returncode != 0:
            raise Fatal(f"git push {branch} не прошёл: {text_tail(push.stderr or push.stdout)}")
    # Issue-шаблоны и PR по умолчанию читаются с default-ветки: это `dev`, а не `main`.
    set_default = command(["gh", "repo", "edit", spec.repo, "--default-branch", "dev"], timeout=60)
    require_ok(set_default, "gh repo edit --default-branch dev")
    for name, color, description in LABELS:
        label = command(
            [
                "gh", "label", "create", name,
                "--repo", spec.repo,
                "--color", color,
                "--description", description,
                "--force",
            ],
            timeout=60,
        )
        if label.returncode != 0:
            raise Fatal(f"не удалось создать метку {name}: {text_tail(label.stderr or label.stdout)}")
    for key, value in (
        ("core.hooksPath", ".githooks"),
        ("core.commentChar", ";"),
        ("commit.cleanup", "strip"),
    ):
        config = command(["git", "config", key, value], cwd=spec.path, timeout=30)
        require_ok(config, f"git config {key}")
    head = command(["git", "rev-parse", "HEAD"], cwd=spec.path, timeout=30)
    return {
        "commit": head.stdout.strip(),
        "gate": gate,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Создать новый Unity-проект в приватном GitHub")
    parser.add_argument("--repo", required=True, help="owner/name или name (владелец — текущий gh user)")
    parser.add_argument("--description", default="", help="Описание GitHub-репозитория")
    parser.add_argument("--path", help="Локальный каталог проекта (по умолчанию соседний с текущим проектом)")
    parser.add_argument("--unity-version", help="Версия Unity Editor; по умолчанию последняя установленная")
    parser.add_argument("--unity-template", default=DEFAULT_UNITY_TEMPLATE, help="Идентификатор шаблона Unity")
    parser.add_argument("--unity-cli", help="Путь к Unity CLI (по умолчанию ищется в PATH/стандартных местах)")
    parser.add_argument("--no-qa-bridge", action="store_true", help="Не устанавливать com.iweeskey.qa-bridge")
    parser.add_argument("--no-gate", action="store_true", help="Не запускать начальный гейт")
    parser.add_argument("--gate-timeout", type=int, default=1800, help="Таймаут гейта, секунды")
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    if not ensure_gh_token():
        raise Fatal("нет GH_TOKEN: проверь git credential manager для github.com")
    if not shutil.which("gh"):
        raise Fatal("gh не найден в PATH")
    if not shutil.which("git"):
        raise Fatal("git не найден в PATH")
    actor = gh_login()
    owner, name = parse_repo(args.repo, actor)
    if gh_repo_exists(owner, name):
        raise Fatal(f"репозиторий {owner}/{name} уже существует")
    cli = find_unity_cli(args.unity_cli)
    version, editor = pick_editor(cli, args.unity_version)
    target = Path(args.path).expanduser().resolve() if args.path else default_target(name)
    if target.exists():
        raise Fatal(f"каталог уже существует: {target}")
    description = args.description.strip() or f"{target.name} — Unity-проект на модульном оркестраторе"
    python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    spec = ProjectSpec(
        owner=owner,
        name=name,
        actor=actor,
        description=description,
        path=target,
        unity_version=version,
        unity_template=args.unity_template,
        unity_editor=editor,
        include_qa_bridge=not args.no_qa_bridge,
        python_version=python_version,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    create = command(
        [
            str(cli), "projects", "new", target.name,
            "--path", str(target.parent),
            "--editor-version", version,
            "--template", args.unity_template,
            "--json",
        ],
        timeout=1800,
    )
    require_ok(create, "Unity projects new")
    if not (target / "ProjectSettings" / "ProjectVersion.txt").is_file():
        raise Fatal("Unity CLI не создал проект: нет ProjectSettings/ProjectVersion.txt")
    dependencies = update_manifest(target, spec.include_qa_bridge)
    prepare_files(spec, dependencies)
    init_git(spec)
    commit_initial(spec)
    gate = None if args.no_gate else run_initial_gate(spec, args.gate_timeout)
    remote = create_remote(spec, dependencies, gate)
    repository = command(
        ["gh", "repo", "view", spec.repo, "--json", "url,defaultBranchRef,visibility,description"],
        timeout=60,
    )
    repo_info: dict = {}
    if repository.returncode == 0:
        try:
            repo_info = json.loads(repository.stdout)
        except json.JSONDecodeError:
            repo_info = {}
    return emit(
        {
            "ok": True,
            "repo": spec.repo,
            "url": repo_info.get("url") or f"https://github.com/{spec.repo}",
            "path": str(target),
            "description": description,
            "unityVersion": version,
            "unityTemplate": args.unity_template,
            "editor": str(editor),
            "branches": ["main", "dev"],
            "defaultBranch": (repo_info.get("defaultBranchRef") or {}).get("name"),
            "visibility": repo_info.get("visibility"),
            "commit": remote["commit"],
            "packages": {
                name: package_ref(name, str(version))
                for name, version in sorted(dependencies.items())
                if not name.startswith("com.unity.modules.")
            },
            "labels": [label for label, _, _ in LABELS],
            "qaBridge": spec.include_qa_bridge,
            "gate": gate,
            "nextSteps": [
                f"Открой новую сессию modular-manager с cwd = {target}.",
                "Добавляй задачи в GitHub issues с меткой target:dev.",
                f"После клонирования на другой машине: pwsh .githooks/install.ps1.",
            ],
        }
    )


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Fatal as exc:
        sys.exit(fail(str(exc)))
