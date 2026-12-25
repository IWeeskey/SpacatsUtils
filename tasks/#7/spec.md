# Задача #7 — подтвердить пассивный контракт FocusGuard и зафиксировать правки ревью в ветке партии

GitHub issue: #7 (метки `target:dev`, `type:docs`). Тип работы: документация и фиксация результата партии. Ветка партии: `tasks/1-docs-audit` (база `dev`) — уже создана; HEAD на начало работы `6b4bba4`, совпадает с `origin/tasks/1-docs-audit`.

Порядок в партии: `#7` — последняя, после `#1`, `#2`, `#3`, `#4`, `#5`, `#6`, которые уже выполнены и закоммичены в ветку (`6e9a469` chore, `6b4bba4` docs). `#7` не переписывает их результат, а урегулирует замечание ревью и коммитит принятые правки прошлого круга; это единственная задача партии, которая ещё приносит изменения в ветку (`#1–#6` уже в коммитах).

## Что

Код-ревью партии (`work/logs/code-review/tasks/1-docs-audit-SpacatsUtils.md`, находка 1) требует вернуть в `tools/README.md:14-17,233-235`, `tools/unity_branch_guard.py:16-17`, `tools/unity_guard.py:9-20` активную модель FocusGuard («при перехвате все агенты оркестратора останавливаются и ставится latch; не повторять действие»). Требование опирается на устаревший текст скилла.

Фактический контракт установленного оркестратора проверен постановщиком и подтверждён:
- установленный обязательный скилл `spacats-code-style` (`skills/unity/spacats-code-style/SKILL.md` установленного `dsh-modular-orchestrator`, строки 8 и 12): FocusGuard — только пассивный журнал; подозрительная смена OS-фокуса пишется в журнал и ничего не отменяет, не блокирует, не уведомляет и не запускает расследование; текущие агенты и задачи продолжаются; `latch` не нужен, подтверждение/снятие не требуется; остановка всех агентов — только по прямой команде человека `СТОП`/`STOP` в чате; записи FocusGuard не являются заданием;
- установленный оркестратор (`~/.dsh/profiles/desktop/node_modules/dsh-modular-orchestrator`, `package.json` — версия 0.20.0; `lib/focus-guard.js`: `PLUGIN_VERSION = 3`, `status()` возвращает `latch: null` и `policy.mode: 'record-only'`, `focus_guard_ack` — no-op; `CHANGELOG.md`: 0.11.0 — «FocusGuard только пишет журнал», автостоп и latch удалены в 0.10.0);
- живое состояние `%DSH_HOME%\focus-guard\state.json` — `v: 3`, поля `latch` нет; записи `incidents.jsonl` имеют `action: "record-only"`, `stopped: false` при агентах в статусе `running` (работа продолжалась).

Вывод: находка 1 ревью не принимается, возвращать активный latch и «остановку всех агентов при перехвате» в документацию запрещено.

## Наблюдаемый результат

1. `tools/README.md` (раздел «Фокус — не отбирать, проверять фактом» и абзац про `watch`/`blocker_guard`) уточняет фактический контракт: FocusGuard установленного оркестратора — пассивный журнал v3, политика `record-only`, `latch: null`, `focus_guard_ack` — no-op, подтверждение/снятие не требуется; остановка — только по прямой команде человека. Существующий пассивный текст сохраняется.
2. Создан `tasks/1-docs-audit/focus-guard-contract.md` — коммитируемая записка об урегулировании: замечание ревью, проверенные источники (скилл строки 8/12; установленный оркестратор 0.20.0, FocusGuard v3 `record-only`, `latch: null`, no-op ack; `CHANGELOG.md` 0.11.0), вывод «замечание основано на устаревшем скилле, документация остаётся пассивной», ссылки на `tools/README.md`, `tools/unity_guard.py`, `tools/unity_branch_guard.py` и явный запрет возвращать активный latch.
3. Одним коммитом `#7 docs(repo): ...` (через `python tools/task.py commit 7 --scope repo --type docs`) закоммичены: девять уже принятых правок прошлого круга (`.gitattributes`, `.githooks/hooks/checks.py`, `Docs/RU/0 Обзор пакета и аудит.md`, `tools/README.md`, `tools/bootstrap_project.py`, `tools/import_unitypackage.py`, `tools/task.py`, `tools/unity_branch_guard.py`, `tools/unity_guard.py`), уточнение `tools/README.md`, `tasks/1-docs-audit/focus-guard-contract.md`, отчёт критика плана текущего круга `tasks/1-docs-audit/plan-review.md`, обновлённый постановщиком указатель сценария партии `tasks/#6/spec.md`, `tasks/#7/spec.md`, `tasks/#7/brief-SpacatsUtils.md`.
4. Ветка отправлена в `origin` (`git push -u origin tasks/1-docs-audit`), `python tools/gate.py` даёт `"ok": true`.

## Наблюдаемое поведение при отказах

- `python --version` не выполняется или ниже 3.8, ветка не `tasks/1-docs-audit`, `core.hooksPath` не `.githooks`, `origin` не настроен → стоп, БЛОКЕР с конкретным расхождением; коммитов и push нет.
- В `git status --porcelain` отсутствует хотя бы одна из девяти правок прошлого круга → стоп, БЛОКЕР: не создавать и не восстанавливать их самостоятельно; отсутствие там же `tasks/1-docs-audit/plan-review.md` или `tasks/#6/spec.md` остановкой не является — в индекс они просто не попадут.
- Любой из внешних источников шага 1 отсутствует или не читается (нет `C:\AIProjects\dsh-modular-orchestrator\skills\unity\spacats-code-style\SKILL.md`, `package.json`/`lib/focus-guard.js`/`CHANGELOG.md` установленного оркестратора, нет доступа на чтение, `%DSH_HOME%` не задан и `C:\Users\user\.dsh\focus-guard\state.json` не найден) → стоп, БЛОКЕР с путём и причиной («не найден»/«не читается»): документацию не менять, ничего не коммитить; продолжать только после появления источника или явного решения человека.
- Источник показывает активный latch, остановку агентов или обязательный ack → стоп, БЛОКЕР с файлом и строкой: документацию не менять, ничего не коммитить.
- `task.py commit` отказал из-за длины `--subject` → сократить только `--subject`, формат `#7 docs(repo): ...` и трейлеры не ломать, повторить команду; иная причина (смешаны модули и инфраструктура, файл больше `max_file_mb: 40`, пустой индекс) → БЛОКЕР с дословным выводом `task.py`, лимиты не обходить.
- Коммит `#7 docs(repo): ...` уже есть в `git log --oneline origin/dev..HEAD` → `git add` и `task.py commit` не повторять, перейти к `gate.py` и push.
- `python tools/gate.py` вернул код 1 или JSON с `"ok": false` → остановка, БЛОКЕР с полным JSON; гейт не обходить, `.modular.json` и `tools/**` не править, коммиты не пересоздавать.
- `git push` отклонён (сеть, аутентификация, хук `pre-push`) → БЛОКЕР с дословным выводом git; коммиты не пересоздавать; после устранения причины повторить только push.

## Повторный запуск

Повторный запуск идемпотентен на любом шаге: каждый шаг сначала сверяет уже достигнутое состояние и выполняет только недостающее.

- Коммит `#7 docs(repo)` уже есть в `git log --oneline origin/dev..HEAD` → шаги 1–3 не выполняются (правки, `git add` и `task.py commit` не повторяются), выполняются только `python tools/gate.py` и `git push`.
- Коммита нет, но `tools/README.md` уже содержит уточнение контракта v3 (`record-only`, `latch: null`) в обоих местах (раздел «Фокус — не отбирать, проверять фактом» и абзац про `watch`/`blocker_guard`) → шаг 1 не повторяет фразы, только сверяет; если уточнение есть лишь в одном месте — дополняется второе.
- Коммита нет, но `tasks/1-docs-audit/focus-guard-contract.md` уже существует → шаг 2 сверяет файл со списком обязательных фактов: всё на месте — файл не трогается; чего-то нет — файл переписывается целиком нужным содержанием (без дописывания), второй файл не создаётся.

В `origin/dev..HEAD` после завершения должно быть ровно три коммита (`#6 chore(repo)`, `#1,#2,#3,#4,#5,#6 docs(repo)`, `#7 docs(repo)`), не больше.

## Как проверить

Сценарий проверки партии для tester: `qa=manager scenarios=tasks/#7/spec.md`. Это единственный сценарий партии #1–#7, спека #6 ссылается сюда же. Unity не запускается; продуктовый код не меняется.

- [ ] `git log --oneline origin/dev..HEAD` — ровно три коммита: `#6 chore(repo)`, `#1,#2,#3,#4,#5,#6 docs(repo)`, `#7 docs(repo)`; у нового коммита есть трейлер `Task: #7`, нет `Co-Authored-By`/`Signed-off-by`
- [ ] `git status --porcelain` пуст
- [ ] `python tools/gate.py` печатает JSON с `"ok": true`, код выхода 0
- [ ] `git ls-remote --heads origin tasks/1-docs-audit` возвращает HEAD локальной ветки
- [ ] `git diff --name-only 6b4bba4..HEAD` содержит девять файлов прошлого круга (включая `tools/README.md`), `tasks/1-docs-audit/focus-guard-contract.md`, `tasks/1-docs-audit/plan-review.md`, `tasks/#6/spec.md`, `tasks/#7/spec.md`, `tasks/#7/brief-SpacatsUtils.md`; не содержит `Scripts/**`, ассетов, `package.json`, `spacatsutilspackage.asmdef`, `.meta` и файлов `work/`
- [ ] `CLAUDE.md` содержит раздел «Тулкит, ветки и процесс» с фактическими путями `tools/*.py`, описанием `.modular.json`, веток `main`/`dev`/`tasks/*`, меткой `target:dev`, командами `tools/task.py` и `tools/gate.py`, и не содержит устаревшего утверждения «В репозитории нет собственных CLI-скриптов сборки/тестов»
- [ ] `tools/README.md`, `tools/unity_guard.py`, `tools/unity_branch_guard.py` и `tasks/1-docs-audit/focus-guard-contract.md` описывают FocusGuard только пассивным журналом без latch (`record-only`, `latch: null`, «latch не требуется»); нет активной модели «при перехвате остановить всех агентов / поставить или снять latch / не повторять действие»
- [ ] `tasks/1-docs-audit/focus-guard-contract.md` содержит вывод «замечание не принимается» и ссылки на установленный скилл и `record-only`/`latch: null`
- [ ] отчёт исполнителя не выдаёт несостоявшийся шаг за выполненный: при отказе push/`gate.py`/`task.py commit` в отчёте есть БЛОКЕР с текстом ошибки

## Ограничения

- Продуктовый код и ассеты не менять: `Scripts/**`, `Examples~/**`, `Examples/`, `package.json`, `spacatsutilspackage.asmdef`, любые `.meta`, `Fonts/**`, `Configs/**`, `Input/**`, `Arts/**`.
- Не возвращать активный latch и не переписывать принятые ревью документы `Docs/EN/1..3`, `Docs/RU/0..4`, `README.md`, `CLAUDE.md`, `tasks/#1..#5`; `tasks/#6/spec.md` уже обновлён постановщиком (указатель сценария партии) и коммитится в текущем виде; содержимое девяти правок прошлого круга не изменять, кроме уточнения `tools/README.md` по п. 1.
- Коммит только через `python tools/task.py commit`; прямой `git commit`, `--amend`, `reset` запрещены; в `main`/`dev` не коммитить и не пушить; PR не создавать (его делает интегратор).
- Unity не запускать; новые `.meta` вручную не создавать.

## Критерий

В ветке `tasks/1-docs-audit` поверх `6b4bba4` ровно один новый коммит `#7 docs(repo)`, содержащий девять принятых правок прошлого круга, уточнённый `tools/README.md`, `tasks/1-docs-audit/focus-guard-contract.md`, `tasks/1-docs-audit/plan-review.md`, обновлённый `tasks/#6/spec.md` и артефакты `tasks/#7/`; рабочее дерево чисто, ветка отправлена в `origin`, `python tools/gate.py` зелёный, документация описывает FocusGuard только пассивным журналом без latch, замечание ревью урегулировано без возврата к активному latch.