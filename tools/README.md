# tools/

CLI-инструменты процесса. Этот файл — контракт тулкита, реализация — в `tools/*.py`.

Правило: если проверка может быть кодом, она должна быть кодом. Модель вызывает
команду и получает JSON, а не рассуждает о том, что правильно.

**Фокус — не отбирать, проверять фактом.** Отбирать OS-фокус у пользователя запрещено;
возврат фокуса силой — тоже перехват. `unity_guard.py`, `blocker_guard.py` и любые другие
инструменты не вызывают `SetForegroundWindow`, `ShowWindow`/`ShowWindowAsync`, не посылают
OS-ввод и не активируют окна. Обычные live-команды Pipeline в уже открытом Unity
(`editor invoke_menu`, `capture editor_window`, screen-снимки, `script eval`/`run`, live
PlayMode/`test run` под `PlayModeFocusGuard`) разрешены: это не OS-ввод. Фактическую смену
foreground фиксируют FocusLogger и FocusGuard — это только пассивный журнал: подозрительная
смена фокуса пишется в журнал, но ничего не отменяет, не блокирует, не уведомляет и не
озвучивается; текущие агенты и задачи продолжаются, latch не требуется. FocusGuard
установленного оркестратора — пассивный журнал v3: политика `record-only`, `status()`
отдаёт `latch: null`, `focus_guard_ack` — no-op, подтверждение или снятие не требуется.
Остановка всех агентов — только по прямой команде человека `СТОП`/`STOP` в чате.

## Состав

| Скрипт | Зачем | Статус |
|---|---|---|
| `modular_common.py` | общий слой: корень проекта, `.modular.json`, определение модуля по пути | **готово** |
| `errors.py` | лог компиляции/тестов → ошибки по модулям | **готово** |
| `task.py` | `start` / `base` / `commit` / `pr` | **готово** |
| `affected.py` | изменённые модули + транзитивные зависимые | **готово** |
| `gate.py` | полный гейт после мержа: команды проекта → JSON + состояние | **готово** |
| `repomap.py` | карта кода под бюджет токенов | **готово** |
| `api_snapshot.py` | публичная поверхность модуля | **готово** |
| `sentinel.py` | метка сборки из артефакта | **готово** |
| `requirements.py` | сверка требований проекта (версии и lock-файлы) с файлами | **готово** |
| `surface.py` | общий разбор публичной поверхности C# | **готово** |
| `bootstrap_project.py` | новый приватный Unity-проект: Unity CLI, рамка, пакеты, GitHub, гейт | **готово** |
| `blocker_guard.py` | окна/адресный снимок целевого HWND (`probe`), подтверждённая кнопка (`dismiss --confirm`), ожидание Unity (`unity-wait`), цикл `watch` с JSONL-логом и `focus-changed` (фокус НЕ возвращается), снятие только разрешённых модалок, архив recovery-бэкапов перед `No` | **готово** |
| `unity_guard.py` | пассивный наблюдатель фокуса вокруг CLI: `focus_before`/`focus_after`, код 90 при смене фокуса у успешной команды; ничего не возвращает и не активирует | **готово** |
| `unity_branch_guard.py` | подготовка открытого Unity к смене ветки: `ready`/`stopped`/не compiling → `editor invoke_menu --path Tools/Modular/PrepareBranchSwitch`; без редактора/вне Unity — no-op | **готово** |
| `unity_batch.py` | скрытый запуск Unity/команд на Windows (`STARTUPINFO` + `SW_HIDE`), таймаут и код выхода | **готово** |
| `run_tests.py` | прогон EditMode/PlayMode по `test_plan` (live или скрытый batch), свежий XML-отчёт; `--fast --module` — быстрый фильтрованный прогон модуля | **готово** |
| `import_unitypackage.py` | идемпотентная распаковка `.unitypackage` в `Assets/` (TMP Essential Resources: `--tmp-essential`) | **готово** |

## `task.py`

```
tools/task.py start 7 --base dev          # ветка tasks/7-<slug> от dev, tasks/#7/spec.md
tools/task.py start 7 8 --base dev --branch tasks/batch-7-8  # общая ветка партии
tools/task.py start 7 --base dev --no-unity-guard   # осознанный обход подготовки Unity-сцены
tools/task.py base  7                     # ветка содержит базу? нет — отказ с git rebase
tools/task.py commit 7 8 --subject "..."  # коммит: несколько задач/модулей, Task: #7, #8
tools/task.py commit 7 --scope repo --subject "bootstrap"   # инфраструктура нового проекта
tools/task.py pr    7 8                   # один PR партии в ветку из лейбла target
tools/task.py backmerge 1.4               # обратный перенос линии: задача, ветка от dev, merge
```

База берётся из лейбла `target`: `target:dev` → `dev`, `target:1.4` → `release/1.4`.
Без `gh` можно только с явными `--base`/`--title`. `commit` отказывает, если в индексе
смешаны модули и инфраструктура или файл больше лимита; несколько модулей и задач в
одном коммите допустимы. Гейт для коммита и PR не требуется.
Артефакты задач (`tasks/#<N>/…`) едут в том же коммите, что и модули, как и контракты
модулей (объявлены в шапке `CLAUDE.md` модуля полем `contract`).
`start` и `backmerge` перед `git switch` вызывают `unity_branch_guard.py` в auto-режиме:
не-Unity, CI и проекты без `Assets/Editor/PrepareBranchSwitch.cs` не затронуты; при
подключённом Unity с dirty-сценой/PlayMode/модалкой команда отказывает до смены ветки.

## `gate.py`

```
tools/gate.py                             # все объявленные команды
tools/gate.py --only build,test
tools/gate.py --affected --base dev       # плюс затронутые модули
```

Команды — из `.modular.json` → `commands.build/test/lint/api_snapshot`.
`test_results` (например `TestResults/*.xml`) включает разбор XML-отчёта: `tests`
в ответе и падение в отчёте валит гейт. Для Unity-проекта с подключённым живым
редактором гейт идёт в live-режиме: `build` — `asset refresh` + опрос
`script recompile_status`, `test` — `test run --async-tests true` + опрос `test status`;
результат тестов попадает в `tests`, XML при этом не сверяется. Если редактор открыт,
но Pipeline не отвечает, гейт красный и на batch не откатывается. Без живого редактора
работают обычные `commands.*`; для новых проектов batch запускается скрыто через
`unity_batch.py`/`run_tests.py`. Пишет
`<git-dir>/modular-gate.json` с HEAD и результатом для проверки и логов; `task commit`
его не требует. Полный гейт запускается один раз после мержа в целевую ветку.
Код выхода 0 — зелено, 1 — красно, 2 — ошибка использования.

## `unity_batch.py`

```
tools/unity_batch.py "C:\...\Unity.exe" -batchmode -nographics -quit -projectPath . -logFile -
tools/unity_batch.py --timeout 600 --cwd <проект> "C:\...\Unity.exe" -batchmode ...
```

На Windows запускает процесс со скрытым окном (`STARTF_USESHOWWINDOW` + `SW_HIDE`):
batchmode не поднимает окно и не забирает фокус. Код выхода — код процесса, 124 — таймаут
с остановкой дерева процессов. Для Python: `popen_hidden`, `run_hidden`,
`kill_process_tree`. Из `.modular.json` новые проекты вызывают helper в `commands.build`.

## `run_tests.py`

Раннер `commands.test`: выполняет все объявленные в `.modular.json` → `test_plan` прогоны
(`unity`, `results_dir`, `runs` с `name`/`platform`/`results`/`log`/`timeout_seconds`,
по умолчанию EditMode и PlayMode) и падает при ошибке или таймауте любого из них. Отчёт
прошлого прогона удаляется до старта. Когда живой редактор закрыт или идёт CI, Unity
запускается скрыто (`unity_batch.popen_hidden`), прогон ограничен `timeout_seconds`, и
зелёным считается только разобранный XML без падений и хотя бы с одним тестом. При
подключённом живом редакторе тот же план идёт через `unity command 'test run'
--async-tests true` и опрос `test status --detail full`, а `TestResults/<run>.xml` раннер
пишет из live-результатов в формате NUnit (`test status` при упавших тестах возвращает
ошибку без данных — результаты берутся из статус-файла Pipeline). Если редактор открыт, а
Pipeline не отвечает, раннер красный и на batch не откатывается. Если в проекте свой
runner — оставьте его, но запускайте Unity в нём через `unity_batch.popen_hidden`
(или `run_hidden`).

Быстрый режим модуля:

```
python tools/run_tests.py --fast --module Tetris
python tools/run_tests.py --fast --filter-type assembly --filter Tetris.Tests.EditMode
```

Это отдельный прогон одного фильтра (по умолчанию EditMode), с артефактами
`*-fast.xml`/`*-fast.log`; при открытом живом редакторе — через `unity command 'test run'`
с фильтром, при закрытом — скрытым batch. Быстрый прогон не пишет состояние гейта и не
является полным гейтом. Команда шаблона: `.modular.json` → `commands.test_module`.

## `import_unitypackage.py`

```
python tools/import_unitypackage.py <путь к .unitypackage>
python tools/import_unitypackage.py --tmp-essential
```

`.unitypackage` — tar.gz с каталогами по GUID (`pathname`, `asset`, `asset.meta`). Скрипт
раскладывает архив в `Assets/` идемпотентно: файл с тем же содержимым не перезаписывается,
поэтому повторный запуск ничего не меняет. `--tmp-essential` берёт TMP Essential Resources
из `Library/PackageCache/com.unity.ugui@*/Package Resources/`. После распаковки —
`unity command 'asset refresh'`.

## `affected.py`

```
tools/affected.py --base dev              # по git diff против origin/dev
tools/affected.py --files Modules/Combat/X.cs
```

Возвращает `changed_modules` и `affected_modules` — изменённые плюс те, кто от них
зависит (`uses` в шапке `CLAUDE.md`). Направление важное: правка в зависимом модуле
тянет его потребителей, а не наоборот.

## `repomap.py`

```
tools/repomap.py --tokens 800                 # карта под бюджет
tools/repomap.py --tokens 800 --focus Combat  # фокус + зависимости/зависимые
```

Карта собирается из шапок `CLAUDE.md` и публичной поверхности C# (только `public`/
`protected`), режется по бюджету: сначала модули, потом типы, потом члены.

## `api_snapshot.py`

```
tools/api_snapshot.py --write     # записать api/<Module>.txt
tools/api_snapshot.py --check     # упасть на дрейфе контракта
```

## `sentinel.py`

```
tools/sentinel.py --log build.log --expect abc123
```

Ищет `BUILD_LABEL: <значение>`; если файл целиком одно слово — считает его меткой.

## `requirements.py`

```
tools/requirements.py                 # сверить версии и lock-файлы
tools/requirements.py --run-verify    # плюс выполнить команду verify
```

## `errors.py`

```
tools/errors.py --log build.log            # из файла
<команда сборки> 2>&1 | tools/errors.py    # из stdin
```

Понимает три формата: `Assets/Foo.cs(12,34): error CS0103: ...`, Roslyn-вариант
`Assets/Foo.cs:12: error CS...` и строки инструментов вида `error CS2001: ...`.
Дубликаты схлопывает, путь приводит к относительному, модуль определяет по
`module_roots` из `.modular.json`.

Ответ:

```json
{
  "ok": false,
  "counts": {"errors": 2, "warnings": 1},
  "by_module": {"Combat": 2},
  "errors": [
    {"module": "Combat", "file": "Assets/Modules/Combat/Scripts/DamageCalculator.cs",
     "line": 14, "column": 9, "code": "CS0103", "severity": "error",
     "message": "The name 'ApplyCrit' does not exist in the current context"}
  ],
  "warnings": []
}
```

Код выхода: `0` — ошибок нет, `1` — есть, `2` — ошибка использования.

## `blocker_guard.py`

```
tools/blocker_guard.py probe [--process Unity] [--out-dir <каталог>]
tools/blocker_guard.py dismiss --title "<подстрока>" --button "<текст>" --confirm
tools/blocker_guard.py unity-wait --project-path . --timeout 900
tools/blocker_guard.py watch --project-path . --timeout 300 [--allow-scene-reload]
```

Windows-only. Сторож для зависших GUI: перечисляет видимые окна и сохраняет снимок
целевого окна через `PrintWindow` (не всего экрана/foreground), `dismiss` нажимает кнопку
только после явного `--confirm`, `unity-wait` ждёт `qa status` и сам снимает известные
безопасные модалки: `URP Material upgrade` → `OK`; `Recovering Scene Backups` → сначала
архив `Temp/__Backupscenes` в `Logs/blockers/scene-backups-*` с SHA-256 и `manifest.json`,
затем `No` (не восстанавливать устаревший временный бэкап; `Yes` не нажимается). Если архив
не сохранён/не проверен, `No` не нажимается: код 2 и `backup_check`. Неизвестную модалку
не нажимает: сохраняет снимок её окна и кнопки, код выхода 2. После снятия
URP-модалки `ProjectSettings/URPProjectSettings.asset` меняется — это фикс, его коммитят.

`watch` циклически следит за диалогами Unity, пишет JSONL-лог событий и скриншоты в
`Logs/blockers/`, фиксирует смену OS-фокуса событием `focus-changed`, но НЕ возвращает
фокус и НЕ активирует окна (клик — адресный `PostMessage` диалогу/кнопке), и
останавливается с кодом 2 на неизвестном диалоге (не нажимая его). Смена OS-фокуса —
только запись `focus-changed` в журнал (пассивный FocusGuard v3 установленного
оркестратора: политика `record-only`, `latch: null`, `focus_guard_ack` — no-op,
подтверждение или снятие не требуется, без отмены агентов и уведомлений); агент
продолжает работу. Остановка всех агентов — только по прямой команде человека
`СТОП`/`STOP` в чате. Лимит попыток не даёт закликивать неисчезающий
диалог. `watch` не запускается автоматически в фоне.

Диалог «The open scene(s) have been modified externally» с кнопкой Reload распознаётся, но
по умолчанию не входит в белый список: `unity-wait`/`watch` не нажимают Reload без явного
`--allow-scene-reload`, а с флагом — только если `editor status` подтверждает `ready`,
`playMode: stopped`, `compiling: false`, `sceneDirty: false` (нет поля — Reload запрещён).
Без флага диалог фиксируется скриншотом/JSONL-логом и кодом 2; `Ignore` не нажимается
автоматически никогда.

## `unity_branch_guard.py`

```
tools/unity_branch_guard.py --project-path . [--timeout 30] [--interval 1] [--auto]
```

Перед сменой ветки: если к Unity-проекту подключён живой редактор, ждёт `ready`,
проверяет `playMode: stopped`, `compiling: false` и `sceneDirty: false` (если поле есть),
вызывает `unity command 'editor invoke_menu' --path "Tools/Modular/PrepareBranchSwitch"`.
Редакторский скрипт проекта-потребителя `Assets/Editor/PrepareBranchSwitch.cs` (меню
`Tools/Modular/PrepareBranchSwitch`) отказывает в batch/PlayMode/компиляции/Prefab
Stage/dirty-сцене и переводит редактор на пустую untitled-сцену, оставляя его открытым;
`editor focus` и batch не используются. Вне Unity/без редактора — успешный no-op.
Коды: 0 — prepared/skipped, 2 — блокер/отказ, 3 — таймаут, 4 — ошибка использования.
`--auto` при отсутствии `Assets/Editor/PrepareBranchSwitch.cs` делает no-op (старые проекты
не ломаются).

## Требования к исполнению

- Python 3.8+, только стандартная библиотека;
- JSON в stdout, человекочитаемое — в stderr;
- код выхода 0 = ok, 1 = провал проверки, 2 = неправильное использование;
- в git пишет только `task.py` и только через хуки;
- пути считаются от корня репозитория, конфиг — `.modular.json` в корне.
