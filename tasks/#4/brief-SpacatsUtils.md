# Бриф SpacatsUtils — задача #4

Модуль: SpacatsUtils (cwd = корень репозитория пакета), пресет `modular-worker`. Спека: `tasks/#4/spec.md`, issue #4.

## Порядок в партии
Первая волна партии: выполнять до `#5` (README и обзор) и `#1` (CLAUDE.md); между `#2`, `#3`, `#4` порядок любой — их файлы не пересекаются.

## Файлы к правке
- `Docs/RU/3 Other utilities.md` (новый).
- `Docs/EN/3 Other utilities.md`.

## Что сделать
1. Прочитать все `.cs` в `Scripts/Misc/**` (включая `Editor/`), `Scripts/PauseController/**` (включая `Editor/` и `PauseDependent/`), `Scripts/SceneController/**` (включая `Editor/`), а также `Configs/EnumEditAsset.asset` и `Input/InputActions.inputactions` — насколько нужно для описания требований и настройки.
2. Написать RU-документ по группам:
   - Misc: `TimeTracker`, `GUIButtons`, `GUIFps`, `GUILogViewer`, `GUIPermanentMessage`, `PlaneGridObjectCreator`, `EnumEditAsset` (+ редактор, ассет), `MouseMoverXZ`, `ScreenShotCapture`, `BasicIEnumerators`, `TestEnum`;
   - `PauseController` + `PauseDependent` (`AnimatorPause`, `ParticlePause`, `TrailPause`) + `Editor/PauseControllerEditor`;
   - `SceneController`, `SceneLoaderHelper`, `Editor/SceneControllerEditor`.
   Для каждого класса: назначение, публичный API, требования к сцене/объекту, поведение в Edit и Play Mode, ограничения.
3. Сверить `Docs/EN/3 Other utilities.md` с кодом: добавить отсутствующие классы/инспекторы, исправить неточности, сохранив структуру.

## Границы правки
Только два документа выше. Код, ассеты, `.meta` не трогать.

## Ожидаемый результат
RU-документ покрывает все классы трёх каталогов; EN-документ согласован с кодом и с RU; имена и сигнатуры в тексте совпадают с кодом.