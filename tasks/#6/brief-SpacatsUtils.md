# Бриф SpacatsUtils — задача #6

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#6/spec.md`, issue #6. Ветка партии: `tasks/1-docs-audit` (база `dev`) — уже создана и активна, переключать ветку не нужно.

Порядок в партии: `#6` последняя, после `#2–#4`, `#5`, `#1`. Содержание партии (правки `#1–#5`) создано предшественниками и лежит в рабочем дереве; `#6` его не создаёт, а коммитит и отправляет.

Сообщение-БЛОКЕР — одно: что проверялось, что не сошлось или что упало, дословный вывод ошибки (`task.py`/git/`gate.py`), что нужно от человека. Прежде чем сообщить БЛОКЕР, шаги не повторяй, коммиты не пересоздавай, файлы не откатывай.

## Шаг 0 — проверка окружения (без правок)

```powershell
python --version                    # Python 3.8 или новее (python-тулкит — требование всех шагов)
git branch --show-current          # tasks/1-docs-audit
git config core.hooksPath          # .githooks
git config core.commentChar        # ;
git config commit.cleanup          # strip
git remote -v                      # origin https://github.com/IWeeskey/SpacatsUtils.git
git status --porcelain             # правки #1–#5 и инфраструктура (см. ниже)
git log --oneline origin/dev..HEAD  # уже созданные коммиты партии, если запуск повторный
```

Ожидаемое содержимое `git status --porcelain` до начала работы: `CLAUDE.md`, `README.md`, `Docs/EN/1..3`, `Docs/RU/0..4`, `tasks/`, `tools/`, `.modular.json`, `.gitignore`, `.gitattributes`, `.githooks/`, `.github/`, `Docs/commit-style.md`.

Остановки на этом шаге:

- `python --version` не выполняется или версия ниже 3.8 → стоп, БЛОКЕР: ничего не коммитить, `git add` не выполнять.
- `core.hooksPath` не `.githooks` → выполни `pwsh -File .githooks/install.ps1` и проверь снова; если и после этого не `.githooks` — БЛОКЕР. Нет файла `.githooks/install.ps1` или установка хуков отказала — БЛОКЕР, хуки вручную не подменять.
- Ветка не `tasks/1-docs-audit` или `origin` не настроен → БЛОКЕР: ветку не пересоздавать и не переименовывать, в другую ветку не переключаться.
- В `git status --porcelain` нет ожидаемых правок `#1–#5` (`CLAUDE.md`, `README.md`, `Docs/EN/1..3`, `Docs/RU/0..4`, `tasks/`) → стоп, БЛОКЕР «партия #1–#5 не выполнена»: предшественники не закончены или партия уже закоммичена (последнее проверяется по `git log --oneline origin/dev..HEAD`).

Повторный запуск: если `git log --oneline origin/dev..HEAD` уже содержит коммит шага 2 и/или шаг 3, работать по правилу «Повторный запуск» ниже; отсутствие правок `#1–#5` в `git status` в этом случае — не поломка, а признак того, что их уже закоммитили.

## Правило повторного запуска (действует для шагов 2–4)

Перед шагом 2 сверь `git log --oneline origin/dev..HEAD`:

- нет ни одного из двух коммитов → выполняется шаги 2, 3, 4;
- есть коммит инфраструктуры (`#6 chore(repo): ...`) → шаг 2 пропусти, `git add` для него не выполняй, начни с шага 3;
- есть оба коммита (`#6 chore(repo): ...` и `#1,#2,#3,#4,#5,#6 docs(repo): ...`) → пропусти шаги 1–3 и выполни только шаг 4 (гейт и push).

Уже существующий коммит не пересоздаётся: `--amend`, `reset`, повторный `git commit` и повторный `git add` тех же файлов не применять. Если коммитов больше двух или состав коммитов не из этих двух — БЛОКЕР о расхождении, лишнее не удалять.

## Шаг 1 — правка CLAUDE.md

Правится только `CLAUDE.md` (корень). Документы, принятые ревью в `#1–#5`, не переписывай.

1. Строку `- В репозитории нет собственных CLI-скриптов сборки/тестов; не выдумывайте команды запуска.` заменить фактом: в `tools/` лежит CLI процесса оркестратора (контракт — `tools/README.md`), а команд сборки и тестов пакета нет — Unity-проекта, `ProjectSettings/ProjectVersion.txt` и тестовых сборок в репозитории нет, Unity не запускается.
2. В «Структура каталогов» добавить строки: `tools/` (CLI процесса), `.modular.json` (конфигурация процесса), `.githooks/` и `.github/ISSUE_TEMPLATE/`, `Docs/commit-style.md`.
3. Добавить раздел «Тулкит, ветки и процесс» — только фактические значения, сверенные с файлами:
   - состав `tools/` перечислить по `ls tools` (`task.py`, `gate.py`, `modular_common.py`, `affected.py`, `repomap.py`, `api_snapshot.py`, `requirements.py`, `errors.py`, `sentinel.py`, `surface.py`, `unity_batch.py`, `run_tests.py`, `unity_branch_guard.py`, `unity_guard.py`, `blocker_guard.py`, `import_unitypackage.py`, `bootstrap_project.py`, `gh_token.py`), по одной строке назначения на файл;
   - `.modular.json`: `module_roots: []` (модулей пока нет, вся работа идёт `--scope repo`), `protected_branches: ["main","dev"]`, `task_branch_prefix: "tasks/"`, `max_file_mb: 40`, `max_modules_per_task: 3`, объявлена одна команда `api_snapshot: python tools/api_snapshot.py --check`, поля `commands.build`/`test`/`lint` пустые;
   - ветки: `main` — стабильная линия, `dev` — линия разработки и база задач с меткой `target:dev`, `tasks/<N>-<slug>` — ветки партий; прямой коммит и push в `main`/`dev` запрещены хуками `.githooks/pre-commit` и `.githooks/pre-push`;
   - коммит только через `python tools/task.py commit <N> ... [--scope repo]`, формат и трейлеры — `Docs/commit-style.md`; при работе с `gh` — `$env:GH_TOKEN = (python tools/gh_token.py)`;
   - артефакты задач — `tasks/#<N>/spec.md` и `tasks/#<N>/brief-<модуль>.md`; `work/` — локальные логи и в git не идёт;
   - проверка — `python tools/gate.py` (сейчас объявлена только `api_snapshot`, модулей нет: проверка пустая и зелёная).
4. В «Правила для агента» пункт 1 уточнить: коммиты и ветки — только по указанию менеджера и только через `python tools/task.py commit` в ветке партии; прямой коммит/push в `main`/`dev` запрещён хуками.

## Шаг 2 — коммит инфраструктуры

Выполняется, только если коммита инфраструктуры ещё нет (см. «Повторный запуск»).

```powershell
git add tools .modular.json .gitignore .gitattributes .githooks .github Docs/commit-style.md
python tools/task.py commit 6 --scope repo --type chore --subject "тулкит оркестратора, конфигурация модулей и git-хуки" --body "Партия #1–#5 не была зафиксирована: tools/, .modular.json и хуки лежали в рабочем дереве без коммита.

1. Repo
   - tools/ — канонический тулкит оркестратора
   - .modular.json — module_roots пуст, защищённые ветки main/dev, команда api_snapshot
   - .gitignore, .gitattributes, .githooks/, .github/ISSUE_TEMPLATE/, Docs/commit-style.md — рамка процесса

Проверки: python tools/gate.py — ok"
```

Отказ `task.py commit` на этом шаге:

- причина — длина `--subject` (лимит 100 символов) → сократи `--subject`, формат `#6 chore(repo): ...` не ломай, повтори команду;
- причина иная (в индексе смешаны модули и инфраструктура, файл больше `max_file_mb: 40`, пустой индекс, неизвестная причина) → стоп, БЛОКЕР с дословным выводом `task.py`. Лимиты `.modular.json` не обходить, `tools/**` не править, `git commit` напрямую не вызывать; файлы из индекса не сбрасывать (`reset`/`restore` запрещены).

## Шаг 3 — коммит документации партии

Выполняется, только если коммита документации ещё нет (см. «Повторный запуск»).

```powershell
git add CLAUDE.md README.md Docs tasks
python tools/task.py commit 1 2 3 4 5 6 --scope repo --type docs --subject "аудит и документация пакета, раздел о тулките в CLAUDE.md" --body "Партия #1–#5 принята ревью, но не была закоммичена; здесь её результат и обновлённый CLAUDE.md.

1. Repo
   - CLAUDE.md — раздел о тулките, ветках и коммитах вместо устаревшего «нет CLI-скриптов»
   - README.md, Docs/EN/1..3, Docs/RU/0..4 — результат аудита задач #1–#5
   - tasks/#1..#6 — спеки и брифы партии

Проверки: python tools/gate.py — ok"
```

`git add Docs` включает `Docs/commit-style.md`, уже закоммиченный на шаге 2: изменений в нём нет, повторно он не попадёт.

Отказ `task.py commit` — по тем же правилам, что на шаге 2: сокращать только `--subject` при отказе из-за длины; при любой иной причине — БЛОКЕР с выводом `task.py`, файлы не сбрасывать.

## Шаг 4 — проверки и отправка ветки

```powershell
git status --porcelain              # пусто (work/ игнорируется)
git log --oneline origin/dev..HEAD  # ровно два коммита: chore(repo) и docs(repo)
python tools/gate.py                # JSON с "ok": true, код выхода 0
git push -u origin tasks/1-docs-audit
```

- `git log` показывает не два коммита, а больше или состав другой → стоп, БЛОКЕР о расхождении, коммиты не править.
- `python tools/gate.py` вернул код 1 или JSON с `"ok": false` → стоп, БЛОКЕР с полным JSON-выводом; гейт не обходить: `.modular.json` и `tools/**` не менять, команды не подменять, коммиты не пересоздавать. Код 2 у `gate.py` — ошибка использования, тоже БЛОКЕР с выводом команды.
- `git push` отклонён (сеть, аутентификация, хук `pre-push`) → БЛОКЕР с дословным выводом git; созданные коммиты не пересоздаются и не переписываются, ветка не удаляется; после устранения причины человеку/агенту нужно повторить только push.

Хук `pre-push` пропускает `tasks/*` и запрещает push в `main`/`dev`. Ветку не удалять, в `main`/`dev` не пушить, PR не создавать — PR делает интегратор.

## Границы правки

- Править: `CLAUDE.md`; добавить в индекс перечисленные файлы.
- Не трогать: `Scripts/**`, `Examples~/**`, `Examples/`, `package.json`, `spacatsutilspackage.asmdef`, любые `.meta`, `Fonts/**`, `Configs/**`, `Input/**`, `Arts/**`, содержимое `tasks/#1..#5/` и принятые ревью `Docs/EN/1..3`, `Docs/RU/0..4`, `README.md`.
- Не создавать `.meta`, не запускать Unity, не переписывать `.modular.json` и `tools/**`, не использовать `git commit`/`--amend`/`reset` напрямую.

## Ожидаемый результат

Ветка `tasks/1-docs-audit` содержит ровно два новых коммита (инфраструктура, документация) и отправлена в `origin`; `python tools/gate.py` зелёный; `CLAUDE.md` описывает фактический тулкит, ветвление и правила коммита без выдуманных файлов и команд; при любом отказе — БЛОКЕР с причиной вместо обхода проверки.