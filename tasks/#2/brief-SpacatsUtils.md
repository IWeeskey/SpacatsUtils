# Бриф SpacatsUtils — задача #2

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#2/spec.md`, issue #2.

## Порядок в партии
Первая волна партии: выполнять до `#5` (README и обзор) и `#1` (CLAUDE.md); между `#2`, `#3`, `#4` порядок любой — их файлы не пересекаются.

## Файлы к правке
- `Docs/RU/1 Singleton, Controller, ControllersHub.md` (новый).
- `Docs/EN/1 Singleton, Controller, ControllersHub.md`.

## Что сделать
1. Прочитать `Scripts/Controllers/Singleton.cs`, `Controller.cs`, `ControllersHub.cs`, `Editor/ControllersHubEditor.cs` и скрипты примеров `Examples~/Spacats Utils Examples/ControllersHub/Scripts/*`, `.../Singleton/Scripts/*`.
2. Написать RU-документ по структуре: обзор трёх типов; `Singleton<T>` (создание/поиск инстанса, `HasInstance`, `IsInstance`, дубликаты, `DontDestroyOnLoad`, подписки на события сцен и `SceneView.duringSceneGui`, все `S*`-хуки из кода, `AlwaysOnTop`/`CheckHierarchy`, `ShowLogs`/`ShowSLogs`, `TryToShowLog`); `Controller` (все `C*`-хуки, регистрация/разрегистрация, `UniqueTag`, `ExecuteInEditor`, `PersistsAtScenes`/`ExternalOnSceneLoaded`, `RefreshName`, `CheckHierarchy`); `ControllersHub` (`RegisterController`/`UnRegisterController`/`Clear`/`IsUnique`/`GetController<T>`, маршрутизация `S*` -> `C*`, `HandleDestroyLogic`, редакторская часть, `SSetDefaultParameters`); последовательности вызовов (Play Mode, загрузка/выгрузка сцены, `OnEnable`/`OnDisable`, выход из Play Mode, domain reload, Edit Mode); практика и примеры кода; ограничения.
3. Сверить EN-документ с кодом: исправить расхождения, добавить неописанные публичные члены и хуки, сохранив текущую структуру.

## Границы правки
Только два файла документации выше. Код, примеры, `.meta` не трогать.

## Ожидаемый результат
RU-документ покрывает ядро контроллеров полностью; EN-документ соответствует коду; оба согласованы между собой.