# Контракт FocusGuard — урегулирование замечания ревью 1

Дата: 2026-12-25. Партия: `tasks/1-docs-audit`, ветка `tasks/1-docs-audit`, база `dev`, HEAD `6b4bba4` (задача #7).

## Замечание ревью 1

Код-ревью партии (`work/logs/code-review/tasks/1-docs-audit-SpacatsUtils.md`, находка 1) требует вернуть в `tools/README.md:14-17,233-235`, `tools/unity_branch_guard.py:16-17`, `tools/unity_guard.py:9-20` активную модель FocusGuard: «при перехвате все агенты оркестратора останавливаются и ставится latch; не повторять действие». Требование опирается на устаревший текст скилла.

## Проверенные факты

- Установленный обязательный скилл `spacats-code-style` (`C:\AIProjects\dsh-modular-orchestrator\skills\unity\spacats-code-style\SKILL.md`), строки 8 и 12: FocusGuard — только пассивный журнал; подозрительная смена OS-фокуса не отменяет и не блокирует работу, не уведомляет менеджеров, не запускает расследование и не озвучивается; текущие агенты и задачи продолжаются; подтверждение или снятие latch не требуется; остановка всех агентов — только по прямой команде человека `СТОП`/`STOP` в чате; записи FocusGuard не являются заданием.
- Установленный оркестратор `dsh-modular-orchestrator` (`C:\Users\user\.dsh\profiles\desktop\node_modules\dsh-modular-orchestrator`): `package.json` — версия 0.20.0; `lib/focus-guard.js` — `PLUGIN_VERSION = 3` (строка 24), `status()` возвращает `latch: null` (строка 583) и `policy.mode: 'record-only'` (строка 585), `focus_guard_ack` — «Deprecated compatibility no-op», подтверждение не требуется (строки 653-664), запись инцидента — `action: 'record-only'` (строка 524).
- `CHANGELOG.md` того же пакета: 0.11.0 — «FocusGuard только пишет журнал, без расследований и озвучки», режим `record-only` (строки 477-486); 0.10.0 — «Автостоп по фокусу удалён полностью», `stopModularAgents`, latch, `agent/pre-step` reject и `tools.guard` из FocusGuard убраны (строки 503-521).
- Живое состояние `%DSH_HOME%\focus-guard\state.json` (`C:\Users\user\.dsh\focus-guard\state.json`): `v: 3`, поля `latch` нет (`legacyLatchCleared: null`). Записи `%DSH_HOME%\focus-guard\incidents.jsonl`: `action: "record-only"`, `stopped: false` при агентах в статусе `running` — работа продолжалась.

## Вывод

Находка 1 основана на устаревшем скилле и не принимается. Документация в `tools/README.md`, `tools/unity_guard.py`, `tools/unity_branch_guard.py` остаётся пассивной и уточнена по фактическому контракту FocusGuard v3 (`record-only`, `latch: null`, `focus_guard_ack` — no-op). Активный latch и остановка агентов при перехвате в документацию не возвращаются; продуктовый код (`tools/*.py`) не менялся.
