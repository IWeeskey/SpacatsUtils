# Бриф SpacatsUtils — задача #7

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#7/spec.md`, issue #7. Ветка партии: `tasks/1-docs-audit` (база `dev`) — уже создана и активна, переключать ветку не нужно; HEAD `6b4bba4` совпадает с `origin/tasks/1-docs-audit`.

Порядок в партии: `#7` последняя, после `#1–#6` (они уже выполнены и закоммичены). `#7` не создаёт содержание партии: она урегулирует замечание ревью о FocusGuard и коммитит девять уже принятых правок прошлого круга.

Сообщение-БЛОКЕР — одно: что проверялось, что не сошлось или что упало, дословный вывод ошибки (`task.py`/git/`gate.py`), что нужно от человека. Прежде чем сообщить БЛОКЕР, шаги не повторяй, коммиты не пересоздавай, файлы не откатывай, активный latch в документацию не возвращай.

## Шаг 0 — проверка окружения (без правок)

```powershell
python --version                    # Python 3.8 или новее
git branch --show-current           # tasks/1-docs-audit
git config core.hooksPath           # .githooks
git config core.commentChar         # ;
git config commit.cleanup           # strip
git remote -v                       # origin https://github.com/IWeeskey/SpacatsUtils.git
git status --porcelain              # одиннадцать изменённых файлов (список ниже) + неотслеживаемые tasks/#7/
git log --oneline origin/dev..HEAD  # 6e9a469 chore, 6b4bba4 docs; #7 — только при повторном запуске
```

Ожидаемые изменённые файлы до начала работы (одиннадцать):

- девять принятых правок прошлого круга: `.gitattributes`, `.githooks/hooks/checks.py`, `Docs/RU/0 Обзор пакета и аудит.md`, `tools/README.md`, `tools/bootstrap_project.py`, `tools/import_unitypackage.py`, `tools/task.py`, `tools/unity_branch_guard.py`, `tools/unity_guard.py`;
- `tasks/1-docs-audit/plan-review.md` (отчёт критика плана текущего круга) и `tasks/#6/spec.md` (указатель сценария партии) — их уже изменили критик и постановщик, исполнитель их не правит, только коммитит на шаге 3.

Остановки на этом шаге:

- `python --version` не выполняется или версия ниже 3.8 → стоп, БЛОКЕР: ничего не коммитить, `git add` не выполнять.
- `core.hooksPath` не `.githooks` → выполни `pwsh -File .githooks/install.ps1` и проверь снова; если и после этого не `.githooks` или нет `install.ps1` — БЛОКЕР, хуки вручную не подменять.
- Ветка не `tasks/1-docs-audit` или `origin` не настроен → БЛОКЕР: ветку не пересоздавать и не переименовывать, в другую ветку не переключаться.
- Ожидаемых девяти правок нет в `git status --porcelain` (и коммита `#7 docs(repo)` ещё нет) → стоп, БЛОКЕР с расхождением: файлы сам не создавай и не восстанавливай. Отсутствие в `git status` файлов `tasks/1-docs-audit/plan-review.md` или `tasks/#6/spec.md` остановкой не является: в индекс они просто не попадут.
- В `git log --oneline origin/dev..HEAD` больше двух коммитов без `#7` или состав другой → БЛОКЕР о расхождении, лишнее не удалять.

Повторный запуск: если `git log --oneline origin/dev..HEAD` уже содержит коммит `#7 docs(repo)`, шаги 1–3 пропускаются (правки, `git add` и `task.py commit` не повторяй), выполняется только шаг 4. Если коммита нет, шаги 1–3 выполняются с пред-проверками ниже: каждый шаг сверяет уже достигнутое состояние и не дублирует сделанное.

## Шаг 1 — подтвердить контракт и уточнить `tools/README.md`

Прочитай (только чтение, ничего не меняй):
- установленный скилл `C:\AIProjects\dsh-modular-orchestrator\skills\unity\spacats-code-style\SKILL.md` — строки 8 и 12: FocusGuard — пассивный журнал без latch, остановка только по прямой команде человека `СТОП`/`STOP` в чате;
- установленный пакет `C:\Users\user\.dsh\profiles\desktop\node_modules\dsh-modular-orchestrator\package.json` (версия 0.20.0), `lib\focus-guard.js` (`PLUGIN_VERSION = 3`, `status()` → `latch: null`, `policy.mode: 'record-only'`, `focus_guard_ack` — no-op) и `CHANGELOG.md` (0.11.0 — «FocusGuard только пишет журнал», автостоп и latch удалены в 0.10.0);
- живое состояние `%DSH_HOME%\focus-guard\state.json` (сейчас `%DSH_HOME%` = `C:\Users\user\.dsh`: `v: 3`, поля `latch` нет) и последние записи `incidents.jsonl` рядом (`action: "record-only"`, `stopped: false`).

Отказ источника: если любого из этих файлов нет или он не читается (нет пути, нет доступа на чтение), `%DSH_HOME%` не задан и `C:\Users\user\.dsh\focus-guard\state.json` не найден → стоп, БЛОКЕР с путём и причиной («не найден»/«не читается»): документацию не меняй, ничего не коммить; продолжай только после появления источника или явного решения человека. Если источник показывает активный latch / остановку агентов / обязательный ack → тоже стоп, БЛОКЕР с файлом и строкой: документацию не меняй, ничего не коммить.

Пред-проверка (прерванный запуск до коммита): если `tools/README.md` уже содержит и `record-only`, и `latch: null` в обоих местах (раздел «Фокус — не отбирать, проверять фактом» и абзац про `watch`/`blocker_guard`) — не добавляй фразы повторно, только сверь; если уточнение есть только в одном месте — дополни второе, не дублируя текст в первом.

Правка только в `tools/README.md` (два места): в разделе «Фокус — не отбирать, проверять фактом» и в абзаце про `watch`/`blocker_guard` сохрани существующий пассивный текст и уточни фактический контракт одной-двумя фразами: FocusGuard установленного оркестратора — пассивный журнал v3, политика `record-only`, `latch: null`, `focus_guard_ack` — no-op, подтверждение или снятие не требуется; остановка всех агентов — только по прямой команде человека `СТОП`/`STOP` в чате. Ничего другого в `tools/README.md` не переписывай.

Запрещено применять находку 1 ревью: не добавлять «при перехвате все агенты останавливаются и ставится latch», «не повторять действие», «работа без живого watcher запрещена» как активную модель, не возвращать активный latch. Файлы `tools/*.py` и их docstring не править (девять правок прошлого круга только добавляются в индекс в текущем виде).

## Шаг 2 — создать `tasks/1-docs-audit/focus-guard-contract.md`

Файл создаётся, если его нет. Если файл уже существует (прерванный запуск): сверь его со списком ниже; все обязательные факты на месте — не трогай; чего-то нет — перепиши файл целиком нужным содержанием (без дописывания), второй файл и другое имя не создавай.

Содержание (проверяемые факты, не пересказ ревью):

- заголовок и дата; партия `tasks/1-docs-audit`, ветка, база `dev`, HEAD `6b4bba4`;
- замечание ревью 1: требование вернуть активную модель FocusGuard с latch по устаревшему тексту скилла (файлы `tools/README.md:14-17,233-235`, `tools/unity_branch_guard.py:16-17`, `tools/unity_guard.py:9-20`);
- проверенные факты со ссылками: `spacats-code-style/SKILL.md` строки 8 и 12 (пассивный журнал, latch не нужен, подтверждение/снятие не требуется, остановка — только по прямой команде человека `СТОП`/`STOP` в чате); установленный `dsh-modular-orchestrator` 0.20.0, `lib/focus-guard.js` — `PLUGIN_VERSION = 3`, `status()` → `latch: null`, `policy.mode: 'record-only'`, `focus_guard_ack` — no-op; `CHANGELOG.md` 0.11.0 — «FocusGuard только пишет журнал», автостоп и latch удалены в 0.10.0; живое состояние `%DSH_HOME%\focus-guard\state.json` — `v: 3` без `latch`, записи `incidents.jsonl` — `action: "record-only"`, `stopped: false` при агентах `running`;
- вывод: находка 1 основана на устаревшем скилле и не принимается; документация в `tools/README.md`, `tools/unity_guard.py`, `tools/unity_branch_guard.py` остаётся пассивной и уточнена по контракту; активный latch и остановка агентов при перехвате в документацию не возвращаются; продуктовый код не менялся.

## Шаг 3 — коммит

```powershell
git add .gitattributes .githooks/hooks/checks.py "Docs/RU/0 Обзор пакета и аудит.md" tools/README.md tools/bootstrap_project.py tools/import_unitypackage.py tools/task.py tools/unity_branch_guard.py tools/unity_guard.py tasks/1-docs-audit/plan-review.md tasks/#6/spec.md tasks/1-docs-audit/focus-guard-contract.md tasks/#7/spec.md tasks/#7/brief-SpacatsUtils.md
python tools/task.py commit 7 --scope repo --type docs --subject "пассивный контракт FocusGuard и правки ревью партии" --body "Замечание ревью 1 требовало активный latch по устаревшему скиллу; установленный контракт FocusGuard — пассивный журнал без latch.

1. Repo
   - tools/README.md — уточнён контракт FocusGuard v3: record-only, latch: null
   - tasks/1-docs-audit/focus-guard-contract.md — урегулирование замечания ревью
   - tasks/1-docs-audit/plan-review.md, tasks/#6/spec.md — отчёт критика плана и указатель сценария партии
   - .gitattributes, .githooks/hooks/checks.py, Docs/RU/0, tools/*.py — правки прошлого круга
   - tasks/#7 — спека и бриф

Проверки: python tools/gate.py — ok"
```

- `git add` только перечисленных файлов; `git add -A`/`.`, `git commit`, `--amend`, `reset`, `restore` запрещены. Файлы `tasks/1-docs-audit/plan-review.md` и `tasks/#6/spec.md` уже изменены критиком и постановщиком — их содержимое не правь, только добавь в индекс.
- Отказ `task.py commit` из-за длины `--subject` → сократить только `--subject`, формат `#7 docs(repo): ...` и трейлеры не ломать, повторить команду.
- Иная причина отказа (смешаны модули и инфраструктура, файл больше `max_file_mb: 40`, пустой индекс) → стоп, БЛОКЕР с дословным выводом `task.py`; лимиты не обходить, `tools/**` и `.modular.json` не править, файлы из индекса не сбрасывать.

## Шаг 4 — проверки и отправка ветки

```powershell
git status --porcelain              # пусто (work/ игнорируется)
git log --oneline origin/dev..HEAD  # ровно три коммита: #6 chore, #1–#6 docs, #7 docs
python tools/gate.py                # JSON с "ok": true, код выхода 0
git push -u origin tasks/1-docs-audit
```

- `git log` показывает не три коммита или состав другой → стоп, БЛОКЕР о расхождении, коммиты не править.
- `python tools/gate.py` вернул код 1 или JSON с `"ok": false` → стоп, БЛОКЕР с полным JSON; гейт не обходить: `.modular.json` и `tools/**` не менять, команды не подменять, коммиты не пересоздавать; код 2 — ошибка использования, тоже БЛОКЕР с выводом команды.
- `git push` отклонён (сеть, аутентификация, хук `pre-push`) → БЛОКЕР с дословным выводом git; созданные коммиты не пересоздаются и не переписываются, ветка не удаляется; после устранения причины повторить только push.

Хук `pre-push` пропускает `tasks/*` и запрещает push в `main`/`dev`. Ветку не удалять, в `main`/`dev` не пушить, PR не создавать — PR делает интегратор. Проверку партии выполняет менеджер через modular-tester по единственному сценарию `tasks/#7/spec.md` (раздел «Как проверить»); исполнитель её не заменяет.

## Границы правки

- Править: `tools/README.md` (только уточнение контракта в двух местах); создать `tasks/1-docs-audit/focus-guard-contract.md`; добавить в индекс перечисленные на шаге 3 файлы (включая уже изменённые критиком `tasks/1-docs-audit/plan-review.md` и постановщиком `tasks/#6/spec.md` — их содержимое не менять).
- Не менять содержимое девяти правок прошлого круга (кроме уточнения `tools/README.md`), не трогать `Scripts/**`, `Examples~/**`, `Examples/`, `package.json`, `spacatsutilspackage.asmdef`, любые `.meta`, `Fonts/**`, `Configs/**`, `Input/**`, `Arts/**`, принятые ревью `Docs/EN/1..3`, `Docs/RU/0..4`, `README.md`, `CLAUDE.md`, `tasks/#1..#5`.
- Не возвращать активный latch и остановку агентов при перехвате; не править `tools/*.py` и `.modular.json`; не создавать `.meta`, не запускать Unity; не использовать `git commit`/`--amend`/`reset` напрямую.

## Ожидаемый результат

В ветке `tasks/1-docs-audit` поверх `6b4bba4` ровно один новый коммит `#7 docs(repo): пассивный контракт FocusGuard и правки ревью партии`; в нём девять принятых правок прошлого круга, уточнённый `tools/README.md`, `tasks/1-docs-audit/focus-guard-contract.md`, `tasks/1-docs-audit/plan-review.md`, обновлённый `tasks/#6/spec.md` и артефакты `tasks/#7/`; рабочее дерево чисто, ветка отправлена в `origin`, `python tools/gate.py` зелёный; документация описывает FocusGuard только пассивным журналом без latch, устаревший активный latch не возвращён.