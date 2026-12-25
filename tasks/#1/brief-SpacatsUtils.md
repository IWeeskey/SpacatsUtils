# Бриф SpacatsUtils — задача #1

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#1/spec.md`, issue #1.

## Порядок в партии
Последняя из задач с содержанием партии (следом идёт `#6` — коммитит и отправляет результат партии): выполнять после `#2`, `#3`, `#4`, `#5` (общий порядок партии: `#2–#4` → `#5` → `#1` → `#6`). К старту `#1` в рабочем дереве уже лежат `Docs/RU/0..4`; если каталог `Docs/RU/` содержит не все пять документов — не подставлять несуществующие пути, а зафиксировать расхождение и дождаться своих предшественников.

## Файлы к правке
- `CLAUDE.md` (новый, корень репозитория).

## Что сделать
1. Прочитать `README.md`, `package.json`, `spacatsutilspackage.asmdef`, состав `Scripts/**` и `Docs/**`, состав `Examples~/Spacats Utils Examples` (подпапки и сцены).
2. Написать `CLAUDE.md` по структуре из спеки. В карте кода перечислить классы по каталогам:
   - `Scripts/Controllers`: `Singleton`, `Controller`, `ControllersHub`, `Editor/ControllersHubEditor`;
   - `Scripts/MonoTween`: `MonoTweenUnit`, `MonoTweenController`, `Editor/MonoTweenControllerEditor`;
   - `Scripts/PauseController`: `PauseController`, `PauseDependent/{AnimatorPause, ParticlePause, TrailPause}`, `Editor/PauseControllerEditor`;
   - `Scripts/SceneController`: `SceneController`, `SceneLoaderHelper`, `Editor/SceneControllerEditor`;
   - `Scripts/Misc`: `TimeTracker`, `GUIButtons`, `GUIFps`, `GUILogViewer`, `GUIPermanentMessage`, `PlaneGridObjectCreator`, `EnumEditAsset`, `MouseMoverXZ`, `ScreenShotCapture`, `BasicIEnumerators`, `TestEnum`, `Editor/*`.
3. В карте документации указать реальные пути: `Docs/EN/1..3`, `Docs/RU/0..4`, `README.md`, `CLAUDE.md` — кто какую область ведёт; пути сверить с файлами в каталоге `Docs/` (не выдумывать номера и названия).
4. В правилах для агента закрепить: не коммитить `Examples`; не создавать `.meta` вручную; о поведении писать только по коду; Unity ради документации не запускать.

## Границы правки
Только `CLAUDE.md`. `README.md` и `Docs/**` не трогать.

## Ожидаемый результат
`CLAUDE.md` в корне как единственная входная инструкция агента по пакету; все факты и относительные ссылки проверены по файлам, существующим в рабочем дереве.