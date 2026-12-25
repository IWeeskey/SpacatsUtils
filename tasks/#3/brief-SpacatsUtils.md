# Бриф SpacatsUtils — задача #3

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#3/spec.md`, issue #3.

## Порядок в партии
Первая волна партии: выполнять до `#5` (README и обзор) и `#1` (CLAUDE.md); между `#2`, `#3`, `#4` порядок любой — их файлы не пересекаются.

## Файлы к правке
- `Docs/EN/2 MonoTween.md`.
- `Docs/RU/2 MonoTween.md`.

## Что сделать
1. Прочитать `Scripts/MonoTween/MonoTweenUnit.cs`, `MonoTweenController.cs`, `Editor/MonoTweenControllerEditor.cs` и скрипты примеров `Examples~/Spacats Utils Examples/MonoTween/Scripts/*`, `.../IterationsTest/Scripts/*`.
2. Для каждого публичного члена составить фактическое описание по коду и сверить с обоими документами. Закрыть пробелы и исправить ошибки: конструктор и значения по умолчанию, `Start`/`Break`/`SelfPauseON`/`SelfPauseOFF`/`IsComplete`/`IsBroken`/`ChainIndex`/`UnitID`; `Instance`, `StartSingle`, `StartChain`, `PauseChain`, `StopChain`, `BreakAll`, `ActiveTweensCount`, `TweensListCount`, `PerformMeasurements`, `UpdateTimeMS`, `UpdateTimeString`, `IsPaused`; delay/duration/steps/repeat/chain; глобальная пауза (`PauseController.IsPaused`) против локальной; `CSharedUpdate`/`OnDisable`/выгрузка сцены; измерения `TimeTracker`; поведение в редакторе; порядок исполнения.
3. Привести EN и RU к одинаковому покрытию разделов; обновить блоки про примеры (какие сцены и скрипты что показывают).

## Границы правки
Только два документа выше. Код, примеры, `.meta` не трогать.

## Ожидаемый результат
EN и RU документы MonoTween не противоречат коду и совпадают по покрытию; ссылки на примеры ведут на существующие файлы.