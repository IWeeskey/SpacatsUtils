# CLAUDE.md — Spacats Utils

Единая входная инструкция для ИИ-агента и разработчика по пакету `Spacats Utils` (язык — русский; имена классов, файлов, полей и путей — как в коде).

## Назначение пакета и архитектурный подход
`Spacats Utils` (`com.spacats.utils`, `package.json`, версия `1.0.33`) — лёгкий набор Unity-утилит и переиспользуемых компонентов для проектов Spacats:
- ядро контроллеров: `Singleton<T>`, `Controller`, `ControllersHub` (`Scripts/Controllers/**`);
- система твинов `MonoTween` (`Scripts/MonoTween/**`);
- глобальная пауза `PauseController` и зависимые компоненты (`Scripts/PauseController/**`);
- загрузка сцен `SceneController`/`SceneLoaderHelper` (`Scripts/SceneController/**`);
- разноплановые утилиты `Scripts/Misc/**`;
- ассеты и примеры: `Fonts/`, `Configs/`, `Input/`, `Arts/`, `Examples~/`.

Архитектурный подход:
- **Хаб + контроллеры.** `ControllersHub` (`Singleton<ControllersHub>`, `[DefaultExecutionOrder(-20)]`) — единый реестр и диспетчер: регистрирует `Controller`-компоненты, проверяет уникальность по точному типу и `UniqueTag`, сортирует по `ExecuteOrder` (меньше — раньше), маршрутизирует `CUpdate`/`CLateUpdate`/`CSharedUpdate`/`COnSceneGUI` и события сцен, поднимает статические события `OnHub*`.
- **Префиксные хуки вместо Unity-колбэков.** У `Singleton<T>` переопределяются `S*`-методы, у `Controller` — `C*`-методы; приватные Unity-колбэки в базовых классах обеспечивают регистрацию, подписки, фильтрацию Edit/Play Mode (`ExecuteInEditor`) и логирование (`ShowLogs`/`ShowSLogs`/`ShowCLogs`).
- **Режим редактора.** Базовые классы помечены `[ExecuteInEditMode]`; контроллеры с `ExecuteInEditor == true` получают `C*`-вызовы и в Edit Mode, а `SSharedUpdate(true)`/`COnSceneGUI` позволяют обновляться из `SceneView.duringSceneGui`.
- **Поведение по сценам.** `PersistsAtScenes` у `Controller`: пустой список — контроллер живёт через все сцены (в Play Mode хаб в `DontDestroyOnLoad`), непустой — уничтожается при загрузке сцены, имени которой нет в списке.
- **Без собственных зависимостей в манифесте, но с Input System в asmdef.** См. раздел «Ассембли и зависимости».

## Расположение пакета и установка
- Текущий репозиторий является корнем пакета: здесь лежат `package.json`, `spacatsutilspackage.asmdef`, `README.md`, `CLAUDE.md`, `Scripts/`, `Docs/` и т. д. В проекте пакет может быть встроен как локальный/embedded-пакет (например, в `Assets/SpacatsUtils`) или установлен через Package Manager.
- Установка по `README.md`: Unity → `Window → Package Manager` → `+` → `Add package from git URL...` → `https://github.com/IWeeskey/SpacatsUtils.git` → `Add`. После установки скрипты и ассеты находятся в `Packages`, примеры доступны через Samples (см. ниже).
- В `tools/` лежит CLI процесса оркестратора (контракт — `tools/README.md`), а команд сборки и тестов пакета нет: Unity-проекта, `ProjectSettings/ProjectVersion.txt` и тестовых сборок в репозитории нет, Unity не запускается.

## Структура каталогов
- `package.json` — манифест пакета: `name: com.spacats.utils`, `version: 1.0.33`, `displayName: Spacats Utils`, `unity: 2019.1`, `dependencies: {}`, `samples[0]` = `{ displayName: "Spacats Utils Examples", description: "Examples", path: "Examples~/Spacats Utils Examples" }`, автор `Ivan Weeskey (Ivan Kurdakov S.)`.
- `spacatsutilspackage.asmdef` — описание сборки `spacatsutils` (см. ниже).
- `Scripts/` — исходный код пакета (по подпапкам-модулям, см. карту кода).
- `Docs/EN/` — английская документация (`1..3`), `Docs/RU/` — русская документация (`0..4`).
- `README.md` — описание пакета, установка, ссылки на документацию.
- `CLAUDE.md` — этот файл.
- `Fonts/JetBrainsMono_2_304/` — шрифты JetBrains Mono 2.304 (`fonts/ttf` — 32 `.ttf`, `fonts/variable` — 2 `.ttf`), лицензия `OFL.txt` и `AUTHORS.txt`.
- `Configs/EnumEditAsset.asset` — экземпляр `EnumEditAsset` (ссылается на `Scripts/Misc/TestEnum.cs`, `NewTagsToAdd: [dsfhgfgd]`).
- `Input/InputActions.inputactions` — ассет Input System с картами `Debug`, `Gameplay`, `UI`.
- `Arts/` — логотипы `SpaCats Logo.png`, `SpaCats LogoSmall.png` (и резервный `SpaCats LogoSmall.png~`).
- `Examples/` — локальная рабочая папка (в текущем рабочем дереве пуста).
- `Examples~/Spacats Utils Examples/` — примеры пакета, 8 папок: `ControllersHub`, `IterationsTest`, `MonoTween`, `PauseController`, `PhysicsAOI`, `SceneLoading`, `Singleton`, `TimeTracker+FPS`.
- `tasks/` — брифы и спеки текущих задач (служебные материалы партии, не часть API пакета); `work/` — локальные логи/заметки.
- `tools/` — CLI процесса оркестратора (`tools/README.md` — контракт).
- `.modular.json` — конфигурация процесса (модули, ветки, лимиты, команды гейта).
- `.githooks/` — git-хуки процесса (`pre-commit`, `commit-msg`, `pre-push`, установщик `install.ps1`); `.github/ISSUE_TEMPLATE/` — шаблоны задач и багов.
- `Docs/commit-style.md` — формат коммитов и трейлеров.
- Во всех каталогах/файлах Unity есть/должны быть `.meta`; вручную их не создают (см. правила для агента).

## Пайплайн `Examples` / `Examples~`
- `Examples/` — рабочая папка для сцен, тестов и черновиков примеров в процессе работы.
- `Examples~/` — та же папка в состоянии «перед коммитом»: Unity игнорирует каталоги с суффиксом `~` при импорте пакета, поэтому в репозиторий попадает только `Examples~`.
- В репозитории отслеживается только `Examples~/Spacats Utils Examples` (все примеры и их `.meta`); `package.json` → `samples[0].path` = `"Examples~/Spacats Utils Examples"`.
- **Коммитить `Examples` со сценами нельзя.** Переносите готовые примеры/сцены в `Examples~` (инструментом переноса с `.meta`, а не пересозданием файлов), `Examples/` оставляйте пустой рабочей папкой.
- Импорт примеров у потребителя: Package Manager → Samples пакета `Spacats Utils` → импорт `Spacats Utils Examples`; скрипты примеров компилируются в проекте потребителя и лежат только в `Examples~`.

## Тулкит, ветки и процесс
- `tools/` (контракт — `tools/README.md`, Python 3.8+, только стандартная библиотека, JSON в stdout):
  - `task.py` — команды процесса: `start`/`base`/`commit`/`pr`/`backmerge` (ветки задач, коммиты по формату, PR партии);
  - `gate.py` — полный гейт: объявленные в `.modular.json` команды → JSON и состояние в `.git/modular-gate.json`;
  - `modular_common.py` — общий слой: корень проекта, `.modular.json`, определение модуля по пути;
  - `affected.py` — изменённые модули и транзитивные зависимые;
  - `repomap.py` — карта кода под бюджет токенов;
  - `api_snapshot.py` — публичная поверхность модуля (`--write`/`--check`);
  - `requirements.py` — сверка требований/версий и lock-файлов;
  - `errors.py` — разбор лога компиляции/тестов в ошибки по модулям;
  - `sentinel.py` — метка сборки из артефакта;
  - `surface.py` — общий разбор публичной поверхности C#;
  - `unity_batch.py` — скрытый запуск Unity/команд на Windows (`STARTUPINFO` + `SW_HIDE`), таймаут и код выхода;
  - `run_tests.py` — прогон EditMode/PlayMode по `test_plan` (live или скрытый batch), свежий XML-отчёт;
  - `unity_branch_guard.py` — подготовка открытого Unity к смене ветки; вне Unity/без редактора — no-op;
  - `unity_guard.py` — пассивный наблюдатель фокуса вокруг CLI (`focus_before`/`focus_after`), фокус не возвращает и окна не активирует;
  - `blocker_guard.py` — сторож зависших GUI/модалок Unity (`probe`, `dismiss --confirm`, `unity-wait`, `watch`);
  - `import_unitypackage.py` — идемпотентная распаковка `.unitypackage` в `Assets/`;
  - `bootstrap_project.py` — создание нового приватного Unity-проекта (Unity CLI, рамка, пакеты, GitHub, гейт);
  - `gh_token.py` — печать `GH_TOKEN` для команд `gh`.
- `.modular.json`: `module_roots: []` (модулей пока нет, вся работа идёт `--scope repo`), `protected_branches: ["main","dev"]`, `task_branch_prefix: "tasks/"`, `release_prefix: "release/"`, `max_file_mb: 40`, `max_modules_per_task: 3`, `test_results` пуст, `commands.build`/`commands.test`/`commands.lint` пустые; объявлена одна команда `api_snapshot: python tools/api_snapshot.py --check`.
- Ветки: `main` — стабильная линия; `dev` — линия разработки и база задач с меткой `target:dev`; `tasks/<N>-<slug>` — ветки партий. Прямой коммит и push в `main`/`dev` запрещены хуками `.githooks/pre-commit` и `.githooks/pre-push` (`core.hooksPath = .githooks`, установка — `.githooks/install.ps1`).
- Коммит — только через `python tools/task.py commit <N> ... [--scope repo]`; формат заголовка, тела и трейлеров `Task:`/`Agent:` — `Docs/commit-style.md`; `Co-Authored-By`/`Signed-off-by` запрещены. При работе с `gh` — `$env:GH_TOKEN = (python tools/gh_token.py)`.
- Артефакты задач — `tasks/#<N>/spec.md` и `tasks/#<N>/brief-<модуль>.md`; `work/` — локальные логи и заметки, в git не идёт (`.gitignore`).
- Проверка — `python tools/gate.py`: сейчас объявлена только `api_snapshot`, модулей нет, поэтому проверка пустая и зелёная (`"ok": true`, код 0).

## Карта кода по каталогам `Scripts/*`
- `Scripts/Controllers/`
  - `Singleton.cs` — `Singleton<T>`: ленивый `Instance`/`HasInstance`/`IsInstance`, `Awake` с `DontDestroyOnLoad` и уничтожением дубликатов, подписки на `SceneManager.sceneLoaded`/`sceneUnloaded` и `SceneView.duringSceneGui`, `S*`-хуки (`SAwake`, `SOnEnable`, `SOnDisable`, `SOnDestroy`, `SOnApplicationQuit`, `SSetDefaultParameters`, `SOnSceneUnloading`, `SOnSceneLoaded`, `SFixedUpdate`, `SUpdate`, `SLateUpdate`, `SSharedUpdate`, редакторский `SingletonOnSceneGUI`), `AlwaysOnTop`/`CheckHierarchy`, `ShowLogs`/`ShowSLogs`/`TryToShowLog`.
  - `Controller.cs` — `Controller`: `UniqueTag`, `ExecuteInEditor`, `ShowLogs`, `ShowCLogs`, `ExecuteOrder`, `PersistsAtScenes`, событие `OnControllerRegistered`, `C*`-хуки (`CAwake`, `COnEnable`, `COnDisable`, `COnRegisteredEnable`, `COnRegisteredDisable`, `COnDestroy`, `COnApplicationQuit`, `COnRegister`, `CCreate`, `CDispose`, `COnSceneUnloading`, `COnSceneLoaded`, `TryCreate`, `TryDispose`, `ForceFinishJobs`, `CUpdate`, `CLateUpdate`, `CSharedUpdate`, `COnSceneGUI`), регистрация/разрегистрация в хабе, `RefreshName`, `CheckHierarchy`, `ExternalOnSceneLoaded`, `DestroyController`.
  - `ControllersHub.cs` — `ControllersHub : Singleton<ControllersHub>`: `_controllers`, статические события `OnHubUpdate`/`OnHubFixedUpdate`/`OnHubLateUpdate`/`OnHubSharedUpdate`/`OnHubClear`/`OnHubSceneUnloading`/`OnHubSceneLoaded`, переопределения `S*`, `RegisterController`/`UnRegisterController`, `IsUnique`, `GetController<T>`, `Clear`, сортировка и иерархия (`SortControllersBackwards`, `ApplyHierarchyOrderToChildren`), `HandleDestroyLogic`, отложенный `FinishOnSceneLoaded` через `BasicIEnumerators.WaitNextFrame(..., 2)`.
  - `Editor/ControllersHubEditor.cs` — редакторский инспектор; класс в коде называется `ControllersHubnEditor` (опечатка сохранена), вкладки `Settings`/`Info`/`Default`.
- `Scripts/MonoTween/`
  - `MonoTweenUnit.cs` — `MonoTweenUnit`: конструктор `(delay, duration, onStart, onLerp, onEnd, applyGlobalPause = true, repeatCount = 0, stepsCount = 0, useUnscaledTime = false)`, свойства/поля (`Delay`, `Duration`, `RepeatCount`, `StepsCount`, `ApplyGlobalPause`, `UseUnscaledTime`, `ChainIndex`, `UnitID`, `OnStart`/`OnLerp`/`OnEnd`/`OnChain`, `IsStarted`/`IsRunning`/`IsComplete`/`IsBroken`), `Start`, `Break`, `Reset`, `SelfPauseON`, `SelfPauseOFF`, `Update`.
  - `MonoTweenController.cs` — `MonoTweenController : Controller`: `Instance`/`HasInstance`, `IsPaused`, `ActiveTweensCount`, `TweensListCount`, `PerformMeasurements`, `SkipWhileEditor`, `UpdateTimeMS`, `UpdateTimeString`, `StartSingle`, `BreakSingle`, `BreakAll`, `StartChain`, `StopChain`, `PauseChain`, `GetBlankWaitFor`, пул `_tweens`/`_activeCount` и `UpdateLogic`.
  - `Editor/MonoTweenControllerEditor.cs` — `MonoTweenControllerEditor`, вкладки `Mono Tween Settings`/`Controller Settings`.
- `Scripts/PauseController/`
  - `PauseController.cs` — `PauseController : Controller`: `Instance`/`HasInstance`, статические `IsPaused`, `OnPauseSwitched`, `PauseON`, `PauseOFF`, `SwitchPause` (работают только в Play Mode).
  - `PauseDependent/AnimatorPause.cs` — `AnimatorPause` (пауза `Animator` на том же GameObject).
  - `PauseDependent/ParticlePause.cs` — `ParticlePause` (пауза `ParticleSystem` на том же GameObject).
  - `PauseDependent/TrailPause.cs` — `TrailPause` (растяжение/восстановление `TrailRenderer`; `TimeRecoverySpeed`, `FinishTrail`, `ResumeFromeFinish`).
  - `Editor/PauseControllerEditor.cs` — `PauseControllerEditor` (статус и кнопки `Switch Pause`/`Pause ON`/`Pause OFF`).
- `Scripts/SceneController/`
  - `SceneController.cs` — `SceneController : Controller`: `Instance`, `LoadingSceneName`, `IsLoading`, события `OnLoadStarted`/`OnLoading`/`OnLoadFinished`, `LoadSceneImmediate(sName, delay = 0f)`, `LoadSceneAsync(sName)`, `COnSceneLoaded`, `COnSceneUnloading`.
  - `SceneLoaderHelper.cs` — `SceneLoaderHelper`: `IsLoading`, `LoadScene`, `IsSceneLoaded`, `LoadSceneAsync` (корутина с `allowSceneActivation = false`), `MarkActiveSceneDirty`, `SaveActiveScene`.
  - `Editor/SceneControllerEditor.cs` — `SceneControllerEditor` (`ExecuteOrder`, `IsLoading`, `LoadingSceneName`).
- `Scripts/Misc/`
  - `TimeTracker.cs` — `TimeTracker`: `Start(tag)`, `Finish(tag, showLogs = true)` (Stopwatch, FNV/форматирование FPS).
  - `GUIButtons.cs` — `GUIButtons`: IMGUI-кнопки, `PerformLogic`, `ExecuteInEditor`, `ButtonCount`, `OnButtonClick`, `GetButtonLabel`.
  - `GUIFps.cs` — `GUIFps : Controller`: FPS/память/тайминги (`LogicEnabled`, `ShowExtra`, `PosX`/`PosY`, `FontSize`, `FontColor`, `MonoFont`).
  - `GUILogViewer.cs` — `GUILogViewer : Controller`: `Instance`, `LoggingEnabled`, `OpenLog`/`CloseLog`/`ClearLog`, `IsOpened`, `MonoFont`.
  - `GUIPermanentMessage.cs` — `GUIPermanentMessage : Controller`: `Instance`/`HasInstance`, `Message`, `SetMessageLine`, `ClearAll`, `LogicEnabled`, поля отображения.
  - `PlaneGridObjectCreator.cs` — `PlaneGridObjectCreator`: `GenerateImmediate`, `CreateInstant`, `Clear`, `ClearChildren`, `OnObjectInstantiated`, настройки сетки (`Chance`, `ImmediateSize`, `PlaymodeSize`, `Gap`, `MinEulers`/`MaxEulers`, `Prefab`, `Parent`, `IEnumeratorCreation`).
  - `EnumEditAsset.cs` — `EnumEditAsset` (только `#if UNITY_EDITOR`): `_enumScriptFile`, `NewTagsToAdd`, `AddToEnum`, `Hash32`.
  - `MouseMoverXZ.cs` — `MouseMoverXZ`: движение по XZ за мышью через `InputActionReference`/`InputSystem.actions` (`Gameplay/MouseMove`).
  - `ScreenShotCapture.cs` — `ScreenShotCapture : Controller`: `Instance`/`HasInstance`, `PerformLogic`, `SavePath`, `NamePrefix`, `SuperSize`, `EditorCaptureScreen`, обработка `Debug/CaptureScreenshot`, `Debug/PauseEditor`, `Debug/PauseGame`.
  - `BasicIEnumerators.cs` — `BasicIEnumerators`: `WaitNextFrame(Action onNextFrame, int framesToSkip = 1)`.
  - `TestEnum.cs` — `TestEnum { None = 0 }`.
  - `Editor/EnumEditAssetEditor.cs` — `EnumEditAssetEditor` (кнопка `Validate and Add`).
  - `Editor/GUIFpsEditor.cs` — `GUIFpsEditor`.
  - `Editor/GUILogViewerEditor.cs` — `GUILogViewerEditor`.
  - `Editor/GUIPermanentMessageEditor.cs` — `GUIPermanentMessageEditor`.
  - `Editor/PlaneGridObjectCreatorEditor.cs` — `PlaneGridObjectCreatorEditor` (кнопки `Create Immediate`, `Clear`).

## Ассембли и зависимости
- `spacatsutilspackage.asmdef`:
  - `name`: `spacatsutils`, `rootNamespace`: `""`;
  - `references`: `["Unity.InputSystem"]` — единственная внешняя ссылка;
  - `autoReferenced`: `true`, `overrideReferences`: `false`, `allowUnsafeCode`: `false`, `precompiledReferences`: `[]`, `includePlatforms`/`excludePlatforms`: `[]`, `defineConstraints`: `[]`, `versionDefines`: `[]`, `noEngineReferences`: `false`.
- `package.json`: `name: com.spacats.utils`, `version: 1.0.33`, `unity: 2019.1`, `dependencies: {}`. Зависимость от Input System в манифесте не объявлена, но asmdef ссылается на `Unity.InputSystem`, а `MouseMoverXZ.cs` и `ScreenShotCapture.cs` используют `UnityEngine.InputSystem` (включая `InputSystem.actions`) вне `#if UNITY_EDITOR` — для компиляции пакета в проекте должен быть установлен совместимый Input System.
- Есть фактическое расхождение: заявленный `unity: 2019.1` не соответствует используемым API (`FindFirstObjectByType` в `Singleton.cs`, target-typed `new()` в `MonoTweenController.cs`, `InputSystem.actions`); `README.md` указывает проверку на `2022.3.39f1` и `2023.2.20f1`. Не «исправляйте» это в документации выдуманными версиями — фиксируйте факт по файлам.

## Карта документации
Реальные пути и области (относительно корня репозитория):
- `README.md` — краткое описание пакета, установка, ссылки на всю документацию и примечание о `Examples`/`Examples~`.
- `CLAUDE.md` — этот регламент и карта кода.
- `Docs/EN/1 Singleton, Controller, ControllersHub.md` — английское описание ядра контроллеров (жизненный цикл, хуки, редактор, последовательности, примеры).
- `Docs/EN/2 MonoTween.md` — английское описание `MonoTweenUnit`/`MonoTweenController`.
- `Docs/EN/3 Other utilities.md` — английское описание `Scripts/Misc/**`, `PauseController`/`PauseDependent`, `SceneController`/`SceneLoaderHelper` и инспекторов.
- `Docs/RU/0 Обзор пакета и аудит.md` — обзор пакета, карта модулей/связей, сильные/слабые стороны, несоответствия и следующие этапы.
- `Docs/RU/1 Singleton, Controller, ControllersHub.md` — русское ядро контроллеров.
- `Docs/RU/2 MonoTween.md` — русский `MonoTween`.
- `Docs/RU/3 Other utilities.md` — русские утилиты, пауза, сцена.
- `Docs/RU/4 Ассеты, шрифты, конфиги и примеры.md` — JetBrains Mono, `Configs/EnumEditAsset.asset`, `Input/InputActions.inputactions`, `Arts/`, все 8 папок `Examples~`.
- Исходники и ассеты — `Scripts/**`, `Fonts/**`, `Configs/**`, `Input/**`, `Arts/**`, `Examples~/**`.

## Соглашения ведения документации
- О поведении писать **только по коду** (`Scripts/**`) и фактическим файлам; при расхождении English/Russian документации с кодом исправлять документ под код, а не наоборот.
- Каждый публичный/защищённый член классов, инспектор и пример из области документа должны быть упомянуты с реальными именами, сигнатурами и значениями по умолчанию.
- Имена классов/файлов/методов/полей сверять с исходниками; сохранять существующие опечатки имён в коде (например, `ControllersHubnEditor`, `ResumeFromeFinish`) и отмечать их.
- `Docs/EN/1..3` и `Docs/RU/1..3` должны покрывать одну и ту же семантику; `Docs/RU/0` и `Docs/RU/4` описывают обзор/ассеты; ссылки делать относительными и проверять существование целевых файлов.
- При изменении кода/поведения/ассетов обновлять соответствующие документы в той же правке.
- `.meta` вручную не создавать; новые файлы/переносы в Unity вести так, чтобы `.meta` не терялись.

## Правила для агента
1. **Не коммитить `Examples` со сценами/тестами:** рабочая папка — `Examples/`, в репозиторий переносится только `Examples~` (см. пайплайн); коммиты и ветки — только по указанию менеджера и только через `python tools/task.py commit` в ветке партии; прямой коммит/push в `main`/`dev` запрещён хуками.
2. **Не создавать `.meta` вручную:** их генерирует Unity; для переноса/переименования файлов использовать инструмент переноса, сохраняющий `.meta`.
3. **О поведении писать только по коду:** не придумывать API, классы, команды, сценарии или инструменты, отсутствующие в репозитории; утверждения сверять с файлами.
4. **Unity ради документации не запускать:** проверка документации статическая (сверка с кодом и файлами); без прямой задачи не открывать/не перезапускать редактор и не запускать тесты.
5. Не выходить за границы правки конкретной задачи; не изменять код/ассеты/примеры/`.meta`, если задача только документационная.
6. Для задач с примерами и ссылками проверять, что все упомянутые пути и ссылки ведут на существующие файлы в рабочем дереве.
