### Обзор
Ядро инфраструктуры пакета состоит из трёх классов (пространство имён `Spacats.Utils`):

- `Singleton<T>` (`Scripts/Controllers/Singleton.cs`) — базовый MonoBehaviour-синглтон с `[ExecuteInEditMode]`, расширенным жизненным циклом (`S*`-хуки), управлением иерархией и логированием.
- `Controller` (`Scripts/Controllers/Controller.cs`) — базовый MonoBehaviour для подсистем-контроллеров; сам регистрируется в `ControllersHub`, имеет `C*`-хуки, фильтр `ExecuteInEditor` и список сцен `PersistsAtScenes`.
- `ControllersHub` (`Scripts/Controllers/ControllersHub.cs`) — синглтон-владелец всех `Controller`: реестр, проверка уникальности по `UniqueTag`, маршрутизация обновлений и событий сцен, статические события хаба.

Редакторская часть: `Scripts/Controllers/Editor/ControllersHubEditor.cs` (фактическое имя класса — `ControllersHubnEditor`, атрибут `[CustomEditor(typeof(ControllersHub), true)]`).

---

### `Singleton<T>`

Объявление: `[ExecuteInEditMode] [Serializable] public class Singleton<T> : MonoBehaviour where T : Singleton<T>`.

#### Состояние и доступ к инстансу
- `private static T _instance` — текущий инстанс.
- `protected bool _applicationIsQuitting = false` — флаг выхода из приложения; выставляется в `OnApplicationQuit` и сбрасывается при назначении нового инстанса в `Awake`.
- `public static bool HasInstance => _instance != null` — есть ли инстанс (учитывает переопределённое `UnityEngine.Object` сравнение с `null`).
- `public static T Instance { get; }`:
  1. Если `_instance == null`, вызывается `FindFirstObjectByType<T>()`.
  2. Если и там `null` — создаётся `new GameObject()` с именем `typeof(T).Name`, добавляется компонент `T` через `AddComponent<T>()`; у созданного инстанса вызывается `SSetDefaultParameters()`.
  3. Возвращает `_instance`.
  Важно: `AddComponent<T>()` синхронно вызывает `Awake()` ещё до возврата из `AddComponent`. В `Awake()` `_instance` на тот момент пуст, поэтому инстанс назначается, вызывается `SAwake()`, и только затем `Instance` вызывает `SSetDefaultParameters()`.
- `public bool IsInstance => Instance == this` — сравнивает `this` с текущим инстансом (обращение к `Instance` может лениво создать/найти инстанс).

#### `Awake`, дубликаты и `DontDestroyOnLoad`
Приватный `Awake()`:
- Если `_instance == null || _applicationIsQuitting`:
  - `_instance = this as T;`
  - `_applicationIsQuitting = false;`
  - если `Application.isPlaying`, вызывается `DontDestroyOnLoad(gameObject)`;
  - вызывается `SAwake()`;
  - вызывается `SceneLoaderHelper.MarkActiveSceneDirty()`;
  - выход.
- Иначе, если `IsInstance` — выход.
- Иначе это дубликат: пишется предупреждение `"Trying to instantiate a second instance. Destroying the new one."` (через `TryToShowLog(..., LogType.Warning, true)`), и объект уничтожается: `DestroyImmediate(gameObject)` в Edit Mode или `Destroy(gameObject)` в Play Mode.

Следствия:
- В Play Mode первый экземпляр переносится в `DontDestroyOnLoad`, переживает загрузку сцен.
- Дубликат в Play Mode уничтожается отложенно (до конца кадра), в Edit Mode — немедленно.
- `OnDestroy` у дубликата тоже вызовет `SOnDestroy()` (в `OnDestroy` нет проверки `IsInstance`).

#### Подписки на события и Unity-колбэки
- `OnEnable()`: если `!IsInstance` — выход. Иначе вызывает `SOnEnable()`, подписывается на `SceneManager.sceneUnloaded += HandleSceneUnloaded` и `SceneManager.sceneLoaded += HandleSceneLoaded`, а в редакторе — на `SceneView.duringSceneGui += DuringSceneGui`.
- `OnDisable()`: если `!IsInstance` — выход. Иначе вызывает `SOnDisable()` и отписывается от тех же событий.
- `HandleSceneUnloaded(Scene)` → `SOnSceneUnloading(scene)`.
- `HandleSceneLoaded(Scene, LoadSceneMode)` → `SOnSceneLoaded(scene, mode)`.
- `DuringSceneGui(SceneView)` (только `#if UNITY_EDITOR`) → `SingletonOnSceneGUI(sceneView)`, затем `SSharedUpdate(true)`.
- `Update()`: если `IsInstance` — `SUpdate()`, затем `SSharedUpdate(false)`.
- `FixedUpdate()`: если `IsInstance` — `SFixedUpdate()`.
- `LateUpdate()`: если `IsInstance` — `SLateUpdate()`.
- `OnApplicationQuit()`: `_applicationIsQuitting = true; SOnApplicationQuit();` (без проверки `IsInstance`).
- `OnDestroy()`: `SOnDestroy();` (без проверки `IsInstance`).

#### Хуки `S*` (все `protected virtual`, переопределяются в наследниках)
| Хук | Поведение по умолчанию |
|---|---|
| `SAwake()` | `CheckHierarchy(); TryToShowLog("Awake", LogType.Log, true);` |
| `SOnEnable()` | `CheckHierarchy(); TryToShowLog("OnEnable", LogType.Log, true);` |
| `SOnDisable()` | `CheckHierarchy(); TryToShowLog("OnDisable", LogType.Log, true);` |
| `SOnDestroy()` | `TryToShowLog("OnDestroy", LogType.Log, true);` |
| `SOnApplicationQuit()` | `TryToShowLog("OnApplicationQuit", LogType.Log, true);` |
| `SSetDefaultParameters()` | `TryToShowLog("SetDefaultParameters", LogType.Log, true);` |
| `SOnSceneUnloading(Scene scene)` | `TryToShowLog("OnSceneUnloading", LogType.Log, true);` |
| `SOnSceneLoaded(Scene scene, LoadSceneMode mode)` | `TryToShowLog("OnSceneLoaded", LogType.Log, true);` |
| `SFixedUpdate()` | пусто |
| `SUpdate()` | пусто |
| `SLateUpdate()` | пусто |
| `SSharedUpdate(bool isGuiCall = false)` | пусто; вызывается из `Update` (`false`) и из `DuringSceneGui` в редакторе (`true`) |
| `SingletonOnSceneGUI(SceneView sceneView)` | только `#if UNITY_EDITOR`, пусто |

Также есть `public virtual void CheckHierarchy()`.

#### Иерархия: `AlwaysOnTop` и `CheckHierarchy`
- Поле `public bool AlwaysOnTop = false` (tooltip: «Set this gameobject to be always on top in hierarchy»).
- `public virtual void CheckHierarchy()`: если `!AlwaysOnTop` — выход. Иначе: если есть родитель — `transform.parent = null`; `transform.SetAsFirstSibling()`; `transform.position = Vector3.zero`; `transform.localScale = Vector3.one`; `transform.eulerAngles = Vector3.zero`.
- `CheckHierarchy` вызывается из `SAwake`, `SOnEnable`, `SOnDisable` (если наследник вызывает `base`).

#### Логирование: `ShowLogs`, `ShowSLogs`, `TryToShowLog`
- `public bool ShowLogs = false` — логи собственной логики наследника (не-синглтонные).
- `public bool ShowSLogs = false` — инфраструктурные/жизненные логи синглтона (`isSingletonLog = true`).
- `protected virtual void TryToShowLog(string message, LogType logType = LogType.Log, bool isSingletonLog = false)`:
  - если `isSingletonLog && !ShowSLogs && logType != Error && logType != Exception` — выход;
  - если `!isSingletonLog && !ShowLogs && logType != Error && logType != Exception` — выход;
  - префикс `"[Spacats Singleton: {gameObject.name}] "`;
  - `Warning`/`Assert` → `Debug.LogWarning`, `Error`/`Exception` → `Debug.LogError`, остальные (`Log` и т. п.) → `Debug.Log`.
  - Ошибки и исключения логируются всегда, независимо от флагов.

---

### `Controller`

Объявление: `[ExecuteInEditMode] [Serializable] public class Controller : MonoBehaviour`.

#### Публичные поля и события
- `public string UniqueTag = ""` — тег экземпляра для уникальности среди контроллеров одного типа и для поиска.
- `public bool ExecuteInEditor = false` — разрешать ли `C*`-хуки в Edit Mode (когда не в Play Mode).
- `public bool ShowLogs = false` — логи логики контроллера (не-инфраструктурные).
- `public bool ShowCLogs = false` — инфраструктурные/жизненные логи контроллера (`isControllerLog = true`).
- `public int ExecuteOrder = 0` — порядок исполнения: меньшее значение исполняется раньше (в списке хаба сортировка по убыванию, а обход идёт с конца).
- `public List<string> PersistsAtScenes = new List<string>()` — белый список сцен: если пуст — контроллер persists через все сцены; иначе при загрузке сцены с именем не из списка уничтожается.
- `public delegate void ControllerRegistered(Controller controller);`
- `public static event ControllerRegistered OnControllerRegistered;` — вызывается после успешной регистрации, до `COnRegister()`.

Защищённые поля: `_applicationIsQuitting = false`, `_registered = false`, `_customDataCreated = false`.

#### Хуки `C*` (все `protected virtual`, кроме отмеченных)
| Хук | Поведение по умолчанию |
|---|---|
| `CAwake()` | `TryToShowLog("Awake", LogType.Log, true);` |
| `COnEnable()` | `TryToShowLog("OnEnable", LogType.Log, true);` |
| `COnDisable()` | `TryToShowLog("OnDisable", LogType.Log, true);` |
| `COnRegisteredEnable()` | `TryDispose(); TryCreate(); TryToShowLog("COnRegisteredEnable", LogType.Log, true);` |
| `COnRegisteredDisable()` | `TryDispose(); TryToShowLog("COnRegisteredDisable", LogType.Log, true);` |
| `COnDestroy()` | `TryToShowLog("OnDestroy", LogType.Log, true);` |
| `COnApplicationQuit()` | `TryToShowLog("OnApplicationQuit", LogType.Log, true);` |
| `COnRegister()` | `TryDispose(); TryCreate(); TryToShowLog("OnRegister", LogType.Log, true);` |
| `CCreate()` | `_customDataCreated = true; TryToShowLog("CCreate", LogType.Log, true);` |
| `CDispose()` | `_customDataCreated = false; ForceFinishJobs(); TryToShowLog("CDispose", LogType.Log, true);` |

Публичные `virtual` методы:
- `COnSceneUnloading(Scene scene)` — `ForceFinishJobs(); TryToShowLog("OnSceneUnloading " + scene.name, LogType.Log, true);`
- `COnSceneLoaded(Scene scene, LoadSceneMode mode)` — `TryToShowLog("OnSceneLoaded " + scene.name, LogType.Log, true);`
- `TryCreate()` — если `_customDataCreated` уже true, выход; иначе `CCreate()` и лог `"TryCreate"` (с `isControllerLog = true`).
- `TryDispose()` — если `!_customDataCreated`, выход; иначе `CDispose()` и лог `"TryDispose"`.
- `ForceFinishJobs()` — лог `"ForceFinishJobs"`.
- `CUpdate()`, `CLateUpdate()`, `CSharedUpdate(bool isGuiCall = false)` — пустые; вызываются хабом.
- `COnSceneGUI(SceneView sceneView)` — только `#if UNITY_EDITOR`, пусто.
- `CheckHierarchy()` — см. ниже.
- `ExternalOnSceneLoaded(Scene scene, LoadSceneMode mode)` — см. ниже.
- `DestroyController()` — см. ниже.

Защищённый `protected virtual void TryToShowLog(string message, LogType logType, bool isControllerLog = false)` (у `logType` нет значения по умолчанию):
- фильтр по `ShowCLogs` (если `isControllerLog == true`) и `ShowLogs` (если `false`); `Error`/`Exception` проходят всегда;
- префикс `"[Spacats Controller: {gameObject.name} {UniqueTag}] "`;
- `Warning`/`Assert` → `Debug.LogWarning`, `Error`/`Exception` → `Debug.LogError`, остальное → `Debug.Log`.

#### Регистрация и разрегистрация (приватные Unity-колбэки)
- `Awake()`:
  1. `RefreshName();`
  2. `CheckHierarchy();`
  3. `SceneLoaderHelper.MarkActiveSceneDirty();`
  4. Если `!ExecuteInEditor && !Application.isPlaying` — выход (в Edit Mode неактивный контроллер не регистрируется из `Awake`).
  5. `CAwake();`
  6. `TryRegister();`
- `OnEnable()`:
  1. `TryRegister();` (в Edit Mode выполняется всегда, даже если `ExecuteInEditor == false`)
  2. `RefreshName(); CheckHierarchy();`
  3. Если `!ExecuteInEditor && !Application.isPlaying` — выход.
  4. `COnEnable();`
  5. Если `_registered` — `COnRegisteredEnable();`
- `TryRegister()` (приватный):
  - если `_registered` — выход;
  - `ControllersHub.Instance.RegisterController(this)`; при `false` — лог `"Already registered!"` (Warning, `isControllerLog = true`), `DestroyController()`, выход;
  - при успехе: `_registered = true; OnControllerRegistered?.Invoke(this); COnRegister();`
- `OnDisable()`:
  - если `_registered`: `COnRegisteredDisable(); ControllersHub.Instance.UnRegisterController(this);`
  - `_registered = false;`
  - если `!ExecuteInEditor && !Application.isPlaying` — выход;
  - `COnDisable();`
- `OnDestroy()`: если `!ExecuteInEditor && !Application.isPlaying` — выход; иначе `COnDestroy();`
- `OnApplicationQuit()`: `_applicationIsQuitting = true; COnApplicationQuit();` (без фильтра).

#### Имя и иерархия
- `private void RefreshName()`: `tag = UniqueTag.Length == 0 ? "" : " (" + UniqueTag + ")"`; имя `gameObject.name = "[# SpaCats] " + GetType().Name + tag`; затем все `#` заменяются на `ExecuteOrder.ToString()`. Итог, например: `[0 SpaCats] ExampleController` или `[2 SpaCats] ExampleController (Main)`.
- `public virtual void CheckHierarchy()`: берёт `ControllersHub.Instance.transform`; если родитель не этот трансформ — `transform.parent = hubTransform`; обнуляет `position`, `localScale` в единицу, `eulerAngles` в ноль.

#### Сцены: `PersistsAtScenes` и `ExternalOnSceneLoaded`
`public void ExternalOnSceneLoaded(Scene scene, LoadSceneMode mode)`:
- если `PersistsAtScenes.Count == 0` — вызывает `COnSceneLoaded(scene, mode)` и выходит;
- иначе ищет точное совпадение `scene.name` со строкой из списка (резервным перебором): если найдено — `COnSceneLoaded(scene, mode)`, если нет — `DestroyController()`.

#### Уничтожение
`public void DestroyController()`: вызывает `ControllersHub.Instance.UnRegisterController(this)`, затем `DestroyImmediate(gameObject)` в Edit Mode или `Destroy(gameObject)` в Play Mode.

---

### `ControllersHub`

Объявление: `[ExecuteInEditMode] [DefaultExecutionOrder(-20)] public class ControllersHub : Singleton<ControllersHub>`. Наследует все возможности `Singleton<ControllersHub>` (включая `Instance`, `HasInstance`, `IsInstance`, `AlwaysOnTop`, `ShowLogs`, `ShowSLogs`, `CheckHierarchy`, `SSetDefaultParameters` и хуки).

#### Статические события хаба
- `public static event Action OnHubUpdate;`
- `public static event Action OnHubFixedUpdate;`
- `public static event Action OnHubLateUpdate;`
- `public static event Action OnHubSharedUpdate;`
- `public static event Action OnHubClear;`
- `public static event Action<Scene> OnHubSceneUnloading;`
- `public static event Action<Scene> OnHubSceneLoaded;`

#### Хранилище и переопределения `S*`
- `[SerializeField] private List<Controller> _controllers = new List<Controller>();` — реестр зарегистрированных контроллеров.
- `private bool _sceneInitScheduled = false; private IEnumerator _sceneInitIEnumerator;` — управление отложенной обработкой загрузки сцены.
- `SAwake()`: `base.SAwake(); _sceneInitScheduled = false;`
- `SSetDefaultParameters()`: `base.SSetDefaultParameters(); ShowLogs = false; ShowSLogs = false; AlwaysOnTop = true; CheckHierarchy();`
- `SOnEnable()`: `base; RefreshName(); Clear();`
- `SOnDisable()`: `base; RefreshName(); Clear();`
- `SOnDestroy()`: `base; HandleDestroyLogic();`
- `SOnApplicationQuit()`: только `base.SOnApplicationQuit();`
- `SOnSceneUnloading(Scene scene)`: `base`; обратный обход `_controllers`; `null` пропускаются; контроллеры, для которых `!ExecuteInEditor && !Application.isPlaying`, пропускаются; для остальных вызывается `controller.COnSceneUnloading(scene)`; затем `OnHubSceneUnloading?.Invoke(scene)`.
- `SOnSceneLoaded(Scene scene, LoadSceneMode mode)`: `base`; если `_sceneInitScheduled` — `StopCoroutine(_sceneInitIEnumerator)`; ставит `_sceneInitScheduled = true`; создаёт `_sceneInitIEnumerator = BasicIEnumerators.WaitNextFrame(() => { FinishOnSceneLoaded(scene, mode); _sceneInitScheduled = false; }, 2)` и запускает через `StartCoroutine`.
  `FinishOnSceneLoaded` (приватный): обратный обход `_controllers`; `null` и не проходящие фильтр `!ExecuteInEditor && !Application.isPlaying` пропускаются; вызывается `ExternalOnSceneLoaded(scene, mode)`; затем `ApplyHierarchyOrderToChildren()`; `OnHubSceneLoaded?.Invoke(scene)`; лог `"OnHubSceneLoaded"` (с `isSingletonLog = false`, т.е. управляется `ShowLogs` хаба).
- `SFixedUpdate()`: `base; OnHubFixedUpdate?.Invoke();`
- `SUpdate()`: `base`; обратный обход; `null` и не проходящие фильтр `!ExecuteInEditor && !Application.isPlaying` пропускаются; `controller.CUpdate()`; затем `OnHubUpdate?.Invoke()`.
- `SLateUpdate()`: `base`; обратный обход с тем же фильтром; `controller.CLateUpdate()`; затем `OnHubLateUpdate?.Invoke()`.
- `SSharedUpdate(bool isGuiCall = false)`: `base.SSharedUpdate(isGuiCall)`; обратный обход с тем же фильтром; `controller.CSharedUpdate(isGuiCall)`; затем `OnHubSharedUpdate?.Invoke()`.
- `SingletonOnSceneGUI(SceneView sceneView)` (только `#if UNITY_EDITOR`): `base`; обратный обход `_controllers`; пропускаются только `null` (фильтр `ExecuteInEditor`/Play Mode здесь **не** применяется); вызывается `controller.COnSceneGUI(sceneView)`.

#### Реестр: `RegisterController`, `UnRegisterController`, `Clear`, `IsUnique`, `GetController`
- `public bool RegisterController(Controller controller)`:
  1. Если `_controllers.Contains(controller)` — лог `"Controller already registered: " + controller.gameObject.name` (Warning, `isSingletonLog` по умолчанию `false`), `false`.
  2. Если `!IsUnique(controller)` — лог `"Controller is not unique by tag: " + controller.gameObject.name` (Warning), `false`.
  3. Лог `"RegisterController: " + controller.gameObject.name`; `_controllers.Add(controller)`; `SortControllersBackwards()`; `true`.
- `private bool IsUnique(Controller controller)`:
  - `targetType = controller.GetType()`; `group` — все не `null` элементы `_controllers` с тем же точным типом; лог `Warning` `$"Controller: {targetType.Name}, count: {group.Count}"`;
  - `values` — `UniqueTag` этих элементов; если группа пуста — `true`;
  - если какой-либо существующий `UniqueTag` равен `controller.UniqueTag` (строковое сравнение) — лог `$"{targetType.Name} same tag found!"` и `false`; иначе `true`.
  - Следствие: два контроллера одного типа не могут оба иметь пустой `UniqueTag` — второй будет отклонён.
- `public bool UnRegisterController(Controller controller)`: лог `"UnRegisterController: " + controller.gameObject.name` (доступ к `controller.gameObject` без проверки на `null`) и `return _controllers.Remove(controller);`.
- `private void Clear()`: лог `"Clear"` (через `TryToShowLog("Clear")` — т.е. `ShowLogs`), `_controllers?.Clear()`, `OnHubClear?.Invoke()`.
- `public T GetController<T>(string tag = "") where T : Controller`:
  - выборка `_controllers.OfType<T>()`;
  - если `string.IsNullOrEmpty(tag)` — первый элемент; если `null` — лог `Error` `$"Controller of type {typeof(T).Name} not found."`;
  - иначе первый с `c.UniqueTag == tag`; если `null` — лог `Error` `$"Controller of type {typeof(T).Name} with tag '{tag}' not found."`;
  - возвращает найденный элемент или `null`.
- Сортировка и иерархия (приватные):
  - `SortControllersBackwards()`: если список пуст или в нём ≤1 элемента — выход; иначе `Sort` с компаратором: `ReferenceEquals(a,b) → 0`; `a == null → 1`; `b == null → -1`; по убыванию `ExecuteOrder` (`b.ExecuteOrder.CompareTo(a.ExecuteOrder)`); при равенстве — по возрастанию `GetInstanceID()`; затем `ApplyHierarchyOrderToChildren()`.
  - `ApplyHierarchyOrderToChildren()`: если список пуст — выход; `sibling = 0`; цикл с конца списка к началу: для не-`null` `c.CheckHierarchy(); c.transform.SetSiblingIndex(sibling++);`. Поскольку список отсортирован по убыванию `ExecuteOrder`, последний элемент (наименьший `ExecuteOrder`) получает `sibling 0` и исполняется первым (обход `SUpdate` идёт с конца списка).
- `private void HandleDestroyLogic()`: обратный обход; для не-`null` `controller.transform.parent = null; controller.enabled = true;` — чтобы контроллеры не исчезли вместе с хабом при его уничтожении.
- `private void RefreshName()`: `gameObject.name = "[SpaCats] ControllersHub";`.

#### Редакторская часть `ControllersHubEditor.cs`
- Фактическое имя класса: `public class ControllersHubnEditor : Editor`, атрибут `[CustomEditor(typeof(ControllersHub), true)]` (в имени класса опечатка сохранена в коде).
- Вкладки `_tabHeaders = { "Settings", "Info", "Default" }`, `_tabIndex = 0`.
- `OnInspectorGUI()`: `serializedObject.Update()`; `GUILayout.Toolbar`; `EditorGUILayout.Space()`; переключение вкладок.
  - `Settings` → `DrawSettingsTab()` → `TryDrawSingletonParameters()`: foldout `"Singleton Parameters"` (`_showSingletonSettings`, по умолчанию свёрнут). Если раскрыт: поля `AlwaysOnTop` (сразу после отрисовки вызывается `targetScript.CheckHierarchy()`), `ShowLogs`, `ShowSLogs`; в конце `serializedObject.ApplyModifiedProperties()`.
  - `Info` → `DrawInfoTab()`: `GUILayout.TextArea("Is Instance: " + targetScript.IsInstance)` и `EditorGUILayout.PropertyField` для `_controllers` (список контроллеров). `ApplyModifiedProperties()` в этой вкладке не вызывается — изменения на вкладке `Info` не применяются к сериализованному объекту.
  - `Default` → `DrawDefaultTab()` → `DrawDefaultInspector()`.

---

### Последовательности вызовов

#### Первое обращение к `ControllersHub.Instance`
1. Поиск существующего `ControllersHub` (`FindFirstObjectByType`).
2. Если не найден — создаётся `GameObject` с именем `"ControllersHub"`, `AddComponent<ControllersHub>()`.
3. `Awake()` синглтона: `_instance = this`, `DontDestroyOnLoad` (в Play Mode), `SAwake()` (лог + `CheckHierarchy`; у хаба также `_sceneInitScheduled = false`), `MarkActiveSceneDirty()`.
4. `Instance` вызывает `SSetDefaultParameters()` хаба: `ShowLogs = false`, `ShowSLogs = false`, `AlwaysOnTop = true`, `CheckHierarchy()`.
5. В процессе `AddComponent` Unity вызывает `OnEnable()`: `SOnEnable()` → `RefreshName()` даёт имя `[SpaCats] ControllersHub`, `Clear()` очищает список и поднимает `OnHubClear`; подписки на события сцен и `SceneView.duringSceneGui` устанавливаются в `Singleton.OnEnable`.

#### Play Mode: запуск сцены
1. Unity инициализирует объекты сцены. У `ControllersHub` (обычно `ExecuteOrder`/`DefaultExecutionOrder(-20)`) срабатывают `Awake` → `OnEnable`.
2. Каждый `Controller`: `Awake` (если разрешено играем или `ExecuteInEditor`) → `CAwake()`, `TryRegister()` → `ControllersHub.Instance` (если хаба нет в сцене — создаётся), `RegisterController` → уникальность/сортировка → `_registered = true`, `OnControllerRegistered`, `COnRegister()` (в базе `TryDispose` → `TryCreate`). Затем `OnEnable` → `TryRegister` (уже зарегистрирован — no-op), `RefreshName`, `CheckHierarchy`, `COnEnable`, `COnRegisteredEnable` (если зарегистрирован).
3. Каждый кадр `ControllersHub` получает `Update`, `FixedUpdate`, `LateUpdate` от Unity (с учётом `[DefaultExecutionOrder(-20)]`). В `SUpdate` хаб проходит `_controllers` с конца (от меньшего `ExecuteOrder` к большему), вызывает `CUpdate`, затем поднимает `OnHubUpdate`; аналогично `SLateUpdate`/`CLateUpdate`/`OnHubLateUpdate`, `SFixedUpdate`/`OnHubFixedUpdate`, `SSharedUpdate`/`CSharedUpdate`/`OnHubSharedUpdate`.
4. `ControllersHub.SSharedUpdate` вызывается из `Singleton.Update` (`isGuiCall = false`) и из `DuringSceneGui` в редакторе (`isGuiCall = true`).

#### Загрузка сцены
1. `SceneManager.sceneLoaded` → `Singleton.HandleSceneLoaded` → `ControllersHub.SOnSceneLoaded` (базовый `SOnSceneLoaded` логирует `"OnSceneLoaded"`).
2. Хаб отменяет предыдущую отложенную инициализацию (`StopCoroutine`), ставит `_sceneInitScheduled = true` и запускает `BasicIEnumerators.WaitNextFrame(..., 2)` — колбэк выполнится после двух `WaitForEndOfFrame`.
3. `FinishOnSceneLoaded`: для каждого допустимого контроллера (не `null`, `ExecuteInEditor || Application.isPlaying`) вызывается `ExternalOnSceneLoaded(scene, mode)`: либо `COnSceneLoaded(scene, mode)`, либо `DestroyController()` при несовпадении `PersistsAtScenes`; затем `ApplyHierarchyOrderToChildren()` (вызывает `CheckHierarchy()` и переставляет sibling-индексы), `OnHubSceneLoaded`, лог `"OnHubSceneLoaded"`.

#### Выгрузка сцены
`SceneManager.sceneUnloaded` → `Singleton.HandleSceneUnloaded` → `ControllersHub.SOnSceneUnloading`: базовый лог, затем допустимым контроллерам `COnSceneUnloading(scene)` (база вызывает `ForceFinishJobs()` и лог), затем `OnHubSceneUnloading`.

#### `OnEnable` / `OnDisable` контроллера
- Включение: `TryRegister` (в Edit Mode тоже, до фильтра), затем имя/иерархия, затем при `ExecuteInEditor || Application.isPlaying`: `COnEnable`, затем `COnRegisteredEnable`.
- Отключение: если был зарегистрирован — `COnRegisteredDisable` (в базе `TryDispose`) и `UnRegisterController`; `_registered = false`; затем при `ExecuteInEditor || Application.isPlaying`: `COnDisable`.
- При повторном включении контроллер снова регистрируется; при дубликате регистрация бракуется и объект уничтожается через `DestroyController()`.

#### Выход из Play Mode
1. Unity вызывает `OnApplicationQuit` у компонентов: `Singleton.OnApplicationQuit` ставит `_applicationIsQuitting = true` и вызывает `SOnApplicationQuit`; `Controller.OnApplicationQuit` ставит свой `_applicationIsQuitting = true` и вызывает `COnApplicationQuit`.
2. Далее идут `OnDisable`/`OnDestroy` согласно жизненному циклу Unity: синглтон отписывается от событий в `OnDisable`, хаб в `SOnDestroy` вызывает `HandleDestroyLogic()` — отцепляет контроллеры от хаба (`transform.parent = null`) и включает их (`enabled = true`).
3. `SOnDestroy`/`COnDestroy` вызываются; у дубликатов `SOnDestroy` тоже вызывается.

#### Domain Reload
- При стандартном domain reload (вход/выход из Play Mode, перекомпиляция) статические поля (`_instance` у `Singleton<T>` и наследников, статические события `OnHub*`, `OnControllerRegistered`, `OnPauseSwitched` и др.) сбрасываются; сцена запускается заново, `Awake`/`OnEnable` заново создают инстансы и подписки.
- Если в проекте отключён Domain Reload (Enter Play Mode Options), статические поля могут сохраняться между запусками; код не сбрасывает `_instance`/события вручную, поэтому возможны «залипшие» подписки/инстансы. Это ограничение проекта, а не гарантия классов.

#### Edit Mode
- `[ExecuteInEditMode]` включает вызовы `Awake`/`OnEnable`/`OnDisable`/`Update` и т. д. в редакторе.
- `Controller.Awake`: имя/иерархия/`MarkActiveSceneDirty` выполняются всегда; при `!ExecuteInEditor` `CAwake` и регистрация пропускаются. `Controller.OnEnable`: `TryRegister` выполняется всегда (контроллер попадает в список хаба в Edit Mode), затем если `!ExecuteInEditor` — выход до `COnEnable`/`COnRegisteredEnable`.
- `ControllersHub.SUpdate`/`SLateUpdate`/`SSharedUpdate`/`SOnSceneUnloading`/`FinishOnSceneLoaded` вызывают `C*` только для контроллеров с `ExecuteInEditor == true` (в Edit Mode); `SingletonOnSceneGUI` вызывает `COnSceneGUI` у всех не-`null` контроллеров без фильтра.
- `Singleton.Update` вызывает `SUpdate` и `SSharedUpdate(false)`, а `SceneView.duringSceneGui` — `SingletonOnSceneGUI` и `SSharedUpdate(true)`: так наследники могут работать в редакторе «мягко», в том числе при перерисовке Scene View.
- `SceneLoaderHelper.MarkActiveSceneDirty()` в `Singleton.SAwake` и `Controller.Awake` помечает активную сцену изменённой в Edit Mode.

---

### Практика и примеры кода

#### Контроллер, управляемый хабом
```csharp
using Spacats.Utils;
using UnityEngine;
using UnityEngine.SceneManagement;

public class AudioController : Controller
{
    public override void CUpdate()
    {
        // логика каждый кадр (вызывается хабом)
    }

    protected override void COnRegister()
    {
        base.COnRegister();
        // инициализация после успешной регистрации
    }

    public override void COnSceneLoaded(Scene scene, LoadSceneMode mode)
    {
        base.COnSceneLoaded(scene, mode);
        // реакция на загрузку сцены (если разрешено PersistsAtScenes)
    }
}
```

Получение контроллера:
```csharp
var audio = ControllersHub.Instance.GetController<AudioController>(tag: "Main");
if (audio != null) { /* использовать */ }
```

#### Свой синглтон
```csharp
using Spacats.Utils;
using UnityEngine;

public class GameServices : Singleton<GameServices>
{
    protected override void SSetDefaultParameters()
    {
        base.SSetDefaultParameters();
        AlwaysOnTop = true;
        ShowSLogs = true;
    }

    protected override void SUpdate()
    {
        // работа каждый Update
    }
}
```

Доступ: `GameServices.Instance`, проверка `GameServices.HasInstance`, проверка владельца `this.IsInstance`.

#### Примеры в `Examples~`
- `Examples~/Spacats Utils Examples/ControllersHub`:
  - сцены [ControllersHubScene 1.unity](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scenes/ControllersHubScene%201.unity) и [ControllersHubScene 2.unity](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scenes/ControllersHubScene%202.unity);
  - префабы `GameObject.prefab`, `[SpaCats] ExampleController.prefab`, `[SpaCats] ExampleController2.prefab`;
  - скрипты: [ExampleController.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleController.cs) и [ExampleController2.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleController2.cs) (переопределяют `CSharedUpdate`, обновляют `RandomValue`), [ExampleControllersGUIs.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleControllersGUIs.cs) (кнопка `Load immediate: <SceneToLoad>` вызывает `SceneController.Instance.LoadSceneImmediate`), [ExampleControllerTestMonoScript.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleControllerTestMonoScript.cs) (подписка на `ControllersHub.OnHubSceneLoaded`).
- `Examples~/Spacats Utils Examples/Singleton`:
  - сцена [SingletonExampleScene.unity](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scenes/SingletonExampleScene.unity) (Main Camera + экземпляр префаба `ExampleSingleton`);
  - префаб `ExampleSingleton.prefab` (`ShowLogs: 1`, `TestValue: 123`);
  - скрипты [ExampleSingleton.cs](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scripts/ExampleSingleton.cs) (переопределяет `SAwake`, `SOnEnable`, `SOnDisable`, `SOnDestroy`, `SSharedUpdate`, `SOnApplicationQuit`) и [ExampleSingletonEditor.cs](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scripts/Editor/ExampleSingletonEditor.cs) (выводит `Is Instance`).

---

### Ограничения и подводные камни
- `Singleton<T>.Instance` создаёт объект автоматически, если инстанса нет; это может произойти из `IsInstance`, `CheckHierarchy` контроллера и т. п. — учитывайте побочный эффект в Edit Mode.
- `Singleton<T>` не потокобезопасен; `DontDestroyOnLoad` применяется только при создании/инициализации в Play Mode.
- `OnDestroy` и `OnApplicationQuit` у `Singleton<T>` не проверяют `IsInstance`; у дубликатов также вызываются `SOnDestroy`.
- `Controller.OnEnable` регистрирует контроллер даже при `ExecuteInEditor == false`; в Edit Mode он находится в списке хаба, но его `C*`-колбэки (кроме `COnSceneGUI`) не вызываются.
- `ControllersHub` не очищает статические события при domain reload с отключённым reload; подписчики должны отписываться сами.
- `GetController<T>` использует `OfType<T>()` — возвращает также наследников `T`.
- `UnRegisterController(null)` приведёт к `NullReferenceException` из-за логирования `controller.gameObject.name`.
- Вкладка `Info` инспектора хаба не вызывает `ApplyModifiedProperties()`; редактирование `_controllers` там не сохраняется.
- `ControllersHubnEditor` — фактическое имя класса в коде (с опечаткой); не переименовывайте его в документации.
