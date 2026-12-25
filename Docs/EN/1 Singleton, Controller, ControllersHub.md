### Overview
The package's controller infrastructure uses three classes in namespace `Spacats.Utils`:
- `Singleton<T>` (`Scripts/Controllers/Singleton.cs`): a reusable, editor-friendly (`[ExecuteInEditMode]`) MonoBehaviour singleton with an extended `S*` lifecycle, hierarchy normalization and opt-in logging.
- `Controller` (`Scripts/Controllers/Controller.cs`): a base MonoBehaviour for feature modules; it auto-registers into `ControllersHub`, exposes `C*` hooks, filters editor execution via `ExecuteInEditor` and prunes itself per scene via `PersistsAtScenes`.
- `ControllersHub` (`Scripts/Controllers/ControllersHub.cs`): a `Singleton<ControllersHub>` that owns the controller registry, enforces uniqueness, routes lifecycle/update/scene calls and exposes static hub events.

Editor part: `Scripts/Controllers/Editor/ControllersHubEditor.cs` — the actual class name is `ControllersHubnEditor` (typo is in the source), attributed `[CustomEditor(typeof(ControllersHub), true)]`.

---

### How the base `Singleton<T>` works
Declaration: `[ExecuteInEditMode] [Serializable] public class Singleton<T> : MonoBehaviour where T : Singleton<T>`.

- Instance state and access
  - `private static T _instance` — current instance.
  - `protected bool _applicationIsQuitting = false` — set in `OnApplicationQuit`, cleared when a new instance is assigned in `Awake`.
  - `public static bool HasInstance => _instance != null` (uses Unity's overloaded null check).
  - `public static T Instance`:
    1. If `_instance == null`, tries `FindFirstObjectByType<T>()`.
    2. If still `null`, creates `new GameObject()` named `typeof(T).Name`, adds `T` via `AddComponent<T>()`, and calls `SSetDefaultParameters()` on it.
    3. Returns `_instance`.
    Note: `AddComponent<T>()` invokes `Awake()` synchronously. At that point `_instance` is null, so the new instance is assigned, `SAwake()` runs, and only after `AddComponent` returns does `Instance` call `SSetDefaultParameters()`.
  - `public bool IsInstance => Instance == this` — compares `this` to the current instance (reading `Instance` can lazily create/find it).

- `Awake`, duplicates, `DontDestroyOnLoad`
  - If `_instance == null || _applicationIsQuitting`:
    - `_instance = this as T;`
    - `_applicationIsQuitting = false;`
    - if `Application.isPlaying`, calls `DontDestroyOnLoad(gameObject)`;
    - calls `SAwake()`;
    - calls `SceneLoaderHelper.MarkActiveSceneDirty()`;
    - returns.
  - Otherwise, if `IsInstance` — returns.
  - Otherwise this is a duplicate: logs warning `"Trying to instantiate a second instance. Destroying the new one."` via `TryToShowLog(..., LogType.Warning, true)` and destroys the object: `DestroyImmediate(gameObject)` in Edit Mode, `Destroy(gameObject)` in Play Mode.

  Consequences: the first Play Mode instance lives in `DontDestroyOnLoad` across scene loads; a Play Mode duplicate is destroyed at end of frame, an Edit Mode duplicate immediately; `OnDestroy` has no `IsInstance` guard, so a duplicate's `SOnDestroy()` is also called.

- Subscriptions and Unity callbacks
  - `OnEnable()`: returns if `!IsInstance`; otherwise calls `SOnEnable()`, subscribes `SceneManager.sceneUnloaded += HandleSceneUnloaded` and `SceneManager.sceneLoaded += HandleSceneLoaded`, and in the editor `SceneView.duringSceneGui += DuringSceneGui`.
  - `OnDisable()`: returns if `!IsInstance`; otherwise calls `SOnDisable()` and unsubscribes the same events.
  - `HandleSceneUnloaded(Scene)` → `SOnSceneUnloading(scene)`.
  - `HandleSceneLoaded(Scene, LoadSceneMode)` → `SOnSceneLoaded(scene, mode)`.
  - `DuringSceneGui(SceneView)` (editor only): calls `SingletonOnSceneGUI(sceneView)`, then `SSharedUpdate(true)`.
  - `Update()`: if `IsInstance` — `SUpdate()`, then `SSharedUpdate(false)`.
  - `FixedUpdate()`: if `IsInstance` — `SFixedUpdate()`.
  - `LateUpdate()`: if `IsInstance` — `SLateUpdate()`.
  - `OnApplicationQuit()`: `_applicationIsQuitting = true; SOnApplicationQuit();` (no `IsInstance` guard).
  - `OnDestroy()`: `SOnDestroy();` (no `IsInstance` guard).

- Overrideable hooks (all `protected virtual`):
  - `SAwake()` — `CheckHierarchy(); TryToShowLog("Awake", LogType.Log, true);`
  - `SOnEnable()` — `CheckHierarchy(); TryToShowLog("OnEnable", LogType.Log, true);`
  - `SOnDisable()` — `CheckHierarchy(); TryToShowLog("OnDisable", LogType.Log, true);`
  - `SOnDestroy()` — `TryToShowLog("OnDestroy", LogType.Log, true);`
  - `SOnApplicationQuit()` — `TryToShowLog("OnApplicationQuit", LogType.Log, true);`
  - `SSetDefaultParameters()` — `TryToShowLog("SetDefaultParameters", LogType.Log, true);`
  - `SOnSceneUnloading(Scene scene)` — `TryToShowLog("OnSceneUnloading", LogType.Log, true);`
  - `SOnSceneLoaded(Scene scene, LoadSceneMode mode)` — `TryToShowLog("OnSceneLoaded", LogType.Log, true);`
  - `SFixedUpdate()` — empty.
  - `SUpdate()` — empty (same role as Unity `Update`).
  - `SLateUpdate()` — empty (same role as Unity `LateUpdate`).
  - `SSharedUpdate(bool isGuiCall = false)` — empty; called from `Update` (`false`) and from editor `DuringSceneGui` (`true`).
  - `SingletonOnSceneGUI(SceneView sceneView)` — editor only (`#if UNITY_EDITOR`), empty.
  - Also `public virtual void CheckHierarchy()`.

- Hierarchy control
  - `public bool AlwaysOnTop = false` (tooltip: "Set this gameobject to be always on top in hierarchy").
  - `CheckHierarchy()`: returns if `!AlwaysOnTop`; otherwise detaches from parent (`transform.parent = null` if parented), calls `transform.SetAsFirstSibling()`, and resets `position = Vector3.zero`, `localScale = Vector3.one`, `eulerAngles = Vector3.zero`.
  - Called from `SAwake`, `SOnEnable`, `SOnDisable` when the derived class calls `base`.

- Logging control
  - `public bool ShowLogs = false` — feature logs from derived classes (`isSingletonLog == false`).
  - `public bool ShowSLogs = false` — singleton infrastructure/lifecycle logs (`isSingletonLog == true`).
  - `protected virtual void TryToShowLog(string message, LogType logType = LogType.Log, bool isSingletonLog = false)`:
    - if `isSingletonLog && !ShowSLogs && logType != Error && logType != Exception` — return;
    - if `!isSingletonLog && !ShowLogs && logType != Error && logType != Exception` — return;
    - prefix `"[Spacats Singleton: {gameObject.name}] "`;
    - `Warning`/`Assert` → `Debug.LogWarning`; `Error`/`Exception` → `Debug.LogError`; other types → `Debug.Log`.
    - Errors/exceptions always pass regardless of flags.

---

### How the `Controller` base class works
Declaration: `[ExecuteInEditMode] [Serializable] public class Controller : MonoBehaviour`.

- Key public fields and events
  - `public string UniqueTag = ""` — disambiguates controllers of the same type; used by hub uniqueness and `GetController<T>(tag)`.
  - `public bool ExecuteInEditor = false` — when false and not in Play Mode, `C*` callbacks are not invoked.
  - `public bool ShowLogs = false` — feature logs (`isControllerLog == false`).
  - `public bool ShowCLogs = false` — controller infrastructure/lifecycle logs (`isControllerLog == true`).
  - `public int ExecuteOrder = 0` — execution order in the hub; lower value executes earlier.
  - `public List<string> PersistsAtScenes = new List<string>()` — scene allow-list. Empty: persists through all scenes. Non-empty: on scene load, if `scene.name` is not in the list, the controller destroys itself.
  - `public delegate void ControllerRegistered(Controller controller);`
  - `public static event ControllerRegistered OnControllerRegistered;` — invoked after successful registration and before `COnRegister()`.

  Protected fields: `_applicationIsQuitting = false`, `_registered = false`, `_customDataCreated = false`.

- Controller lifecycle hooks (`C*`, all `protected virtual` except noted)
  - `CAwake()` — `TryToShowLog("Awake", LogType.Log, true);`
  - `COnEnable()` — `TryToShowLog("OnEnable", LogType.Log, true);`
  - `COnDisable()` — `TryToShowLog("OnDisable", LogType.Log, true);`
  - `COnRegisteredEnable()` — `TryDispose(); TryCreate(); TryToShowLog("COnRegisteredEnable", LogType.Log, true);`
  - `COnRegisteredDisable()` — `TryDispose(); TryToShowLog("COnRegisteredDisable", LogType.Log, true);`
  - `COnDestroy()` — `TryToShowLog("OnDestroy", LogType.Log, true);`
  - `COnApplicationQuit()` — `TryToShowLog("OnApplicationQuit", LogType.Log, true);`
  - `COnRegister()` — `TryDispose(); TryCreate(); TryToShowLog("OnRegister", LogType.Log, true);`
  - `CCreate()` — `_customDataCreated = true; TryToShowLog("CCreate", LogType.Log, true);`
  - `CDispose()` — `_customDataCreated = false; ForceFinishJobs(); TryToShowLog("CDispose", LogType.Log, true);`
  - `COnSceneUnloading(Scene scene)` (public virtual) — `ForceFinishJobs(); TryToShowLog("OnSceneUnloading " + scene.name, LogType.Log, true);`
  - `COnSceneLoaded(Scene scene, LoadSceneMode mode)` (public virtual) — `TryToShowLog("OnSceneLoaded " + scene.name, LogType.Log, true);`
  - `TryCreate()` (public virtual) — returns if `_customDataCreated`; otherwise `CCreate()` and logs `"TryCreate"`.
  - `TryDispose()` (public virtual) — returns if `!_customDataCreated`; otherwise `CDispose()` and logs `"TryDispose"`.
  - `ForceFinishJobs()` (public virtual) — logs `"ForceFinishJobs"`.
  - `CUpdate()` (public virtual) — empty; called by the hub.
  - `CLateUpdate()` (public virtual) — empty; called by the hub.
  - `CSharedUpdate(bool isGuiCall = false)` (public virtual) — empty; called by the hub.
  - `COnSceneGUI(SceneView sceneView)` (public virtual, editor only) — empty.
  - `public virtual void CheckHierarchy()` — re-parents under `ControllersHub.Instance.transform` if needed and resets position/scale/rotation (identity).
  - `public void ExternalOnSceneLoaded(Scene scene, LoadSceneMode mode)` — if `PersistsAtScenes.Count == 0`, calls `COnSceneLoaded(scene, mode)`; otherwise linear-searches for exact `scene.name` match: if found calls `COnSceneLoaded(scene, mode)`, else `DestroyController()`.
  - `public void DestroyController()` — `ControllersHub.Instance.UnRegisterController(this)`, then `DestroyImmediate(gameObject)` in Edit Mode or `Destroy(gameObject)` in Play Mode.

- Logging
  - `protected virtual void TryToShowLog(string message, LogType logType, bool isControllerLog = false)` (no default for `logType`): filters `ShowCLogs` for controller logs and `ShowLogs` otherwise; `Error`/`Exception` always pass. Prefix `"[Spacats Controller: {gameObject.name} {UniqueTag}] "`; same mapping `Warning`/`Assert` → warning, `Error`/`Exception` → error, default → log.

- Registration and unregistration (private Unity callbacks)
  - `Awake()`: `RefreshName(); CheckHierarchy(); SceneLoaderHelper.MarkActiveSceneDirty();` then if `!ExecuteInEditor && !Application.isPlaying` returns; otherwise `CAwake(); TryRegister();`
  - `OnEnable()`: `TryRegister();` (always, even in Edit Mode with `ExecuteInEditor == false`), `RefreshName(); CheckHierarchy();` then if `!ExecuteInEditor && !Application.isPlaying` returns; otherwise `COnEnable();` and if `_registered` — `COnRegisteredEnable();`
  - `TryRegister()` (private): returns if `_registered`; calls `ControllersHub.Instance.RegisterController(this)`; on `false` logs `"Already registered!"` (Warning, controller log), calls `DestroyController()`, returns. On success sets `_registered = true`, invokes `OnControllerRegistered?.Invoke(this)`, calls `COnRegister()`.
  - `OnDisable()`: if `_registered` — `COnRegisteredDisable(); ControllersHub.Instance.UnRegisterController(this);` then `_registered = false`; if `!ExecuteInEditor && !Application.isPlaying` returns; otherwise `COnDisable();`
  - `OnDestroy()`: returns if `!ExecuteInEditor && !Application.isPlaying`; otherwise `COnDestroy();`
  - `OnApplicationQuit()`: `_applicationIsQuitting = true; COnApplicationQuit();` (no filter).

- Naming and hierarchy
  - `private void RefreshName()`: builds `tag = UniqueTag.Length == 0 ? "" : " (" + UniqueTag + ")"`; sets `gameObject.name = "[# SpaCats] " + GetType().Name + tag`; then replaces every `#` with `ExecuteOrder.ToString()`. Example result: `[0 SpaCats] ExampleController` or `[2 SpaCats] ExampleController (Main)`.

---

### What `ControllersHub` does and why it's needed
Declaration: `[ExecuteInEditMode] [DefaultExecutionOrder(-20)] public class ControllersHub : Singleton<ControllersHub>`. Inherits all `Singleton` members (`Instance`, `HasInstance`, `IsInstance`, `AlwaysOnTop`, `ShowLogs`, `ShowSLogs`, `CheckHierarchy`, `SSetDefaultParameters`, hooks).

- Static events
  - `OnHubUpdate`, `OnHubFixedUpdate`, `OnHubLateUpdate`, `OnHubSharedUpdate` — `Action`.
  - `OnHubClear` — `Action`.
  - `OnHubSceneUnloading` — `Action<Scene>`.
  - `OnHubSceneLoaded` — `Action<Scene>`.

- Storage and overrides
  - `[SerializeField] private List<Controller> _controllers = new List<Controller>();`
  - `private bool _sceneInitScheduled = false; private IEnumerator _sceneInitIEnumerator;`
  - `SAwake()`: `base.SAwake(); _sceneInitScheduled = false;`
  - `SSetDefaultParameters()`: `base; ShowLogs = false; ShowSLogs = false; AlwaysOnTop = true; CheckHierarchy();`
  - `SOnEnable()`: `base; RefreshName(); Clear();`
  - `SOnDisable()`: `base; RefreshName(); Clear();`
  - `SOnDestroy()`: `base; HandleDestroyLogic();`
  - `SOnApplicationQuit()`: `base` only.
  - `SOnSceneUnloading(Scene scene)`: `base`; reverse iteration over `_controllers`; skips `null` and controllers with `!ExecuteInEditor && !Application.isPlaying`; calls `controller.COnSceneUnloading(scene)`; then `OnHubSceneUnloading?.Invoke(scene)`.
  - `SOnSceneLoaded(Scene scene, LoadSceneMode mode)`: `base` (logs `"OnSceneLoaded"` through singleton `SOnSceneLoaded`); stops the previous coroutine if `_sceneInitScheduled`; sets `_sceneInitScheduled = true`; starts `_sceneInitIEnumerator = BasicIEnumerators.WaitNextFrame(() => { FinishOnSceneLoaded(scene, mode); _sceneInitScheduled = false; }, 2)`.
    `FinishOnSceneLoaded` (private): reverse iteration; skips `null` and filtered controllers; calls `ExternalOnSceneLoaded(scene, mode)`; then `ApplyHierarchyOrderToChildren()`; then `OnHubSceneLoaded?.Invoke(scene)`; then logs `"OnHubSceneLoaded"` with `isSingletonLog = false` (controlled by hub's `ShowLogs`).
  - `SFixedUpdate()`: `base; OnHubFixedUpdate?.Invoke();`
  - `SUpdate()`: `base`; reverse iteration, skips `null` and `!ExecuteInEditor && !Application.isPlaying`; calls `controller.CUpdate()`; then `OnHubUpdate?.Invoke()`.
  - `SLateUpdate()`: `base`; same filtered reverse iteration calling `controller.CLateUpdate()`; then `OnHubLateUpdate?.Invoke()`.
  - `SSharedUpdate(bool isGuiCall = false)`: `base.SSharedUpdate(isGuiCall)`; same filtered reverse iteration calling `controller.CSharedUpdate(isGuiCall)`; then `OnHubSharedUpdate?.Invoke()`.
  - `SingletonOnSceneGUI(SceneView sceneView)` (editor only): `base`; reverse iteration over `_controllers`, skipping only `null` (no `ExecuteInEditor`/Play Mode filter); calls `controller.COnSceneGUI(sceneView)`.

- Registry API
  - `public bool RegisterController(Controller controller)`:
    - if `_controllers.Contains(controller)` — logs warning `"Controller already registered: " + controller.gameObject.name` (`isSingletonLog == false`) and returns `false`;
    - if `!IsUnique(controller)` — logs warning `"Controller is not unique by tag: " + controller.gameObject.name` and returns `false`;
    - logs `"RegisterController: " + controller.gameObject.name`, adds to `_controllers`, calls `SortControllersBackwards()`, returns `true`.
  - `private bool IsUnique(Controller controller)`: groups non-null controllers of exact type `controller.GetType()`; logs warning `$"Controller: {targetType.Name}, count: {group.Count}"`; if group empty returns `true`; if any existing group member has `UniqueTag` equal (`string.Equals`) to `controller.UniqueTag` — logs warning `$"{targetType.Name} same tag found!"` and returns `false`; else `true`. Consequence: two controllers of the same type cannot both have empty `UniqueTag`.
  - `public bool UnRegisterController(Controller controller)`: logs `"UnRegisterController: " + controller.gameObject.name` (no null guard) and returns `_controllers.Remove(controller)`.
  - `private void Clear()`: logs `"Clear"` (`ShowLogs`), clears `_controllers`, invokes `OnHubClear`.
  - `public T GetController<T>(string tag = "") where T : Controller`: selects `_controllers.OfType<T>()`; with empty `tag` returns first or logs error `$"Controller of type {typeof(T).Name} not found."`; with non-empty `tag` returns first with matching `UniqueTag` or logs error `$"Controller of type {typeof(T).Name} with tag '{tag}' not found."`; returns the found item or `null`.
  - `private void SortControllersBackwards()`: sorts `_controllers` (if count > 1): `ReferenceEquals(a,b) → 0`; `a == null → 1`; `b == null → -1`; descending `ExecuteOrder`; tie-breaker ascending `GetInstanceID()`; then calls `ApplyHierarchyOrderToChildren()`.
  - `private void ApplyHierarchyOrderToChildren()`: uses sibling counter starting at 0; iterates list from end to start; for each non-null controller calls `c.CheckHierarchy(); c.transform.SetSiblingIndex(sibling++);`. Because the list is sorted by descending `ExecuteOrder`, the last element (lowest `ExecuteOrder`) gets sibling 0 and executes first (update loops traverse from end of list).
  - `private void HandleDestroyLogic()`: reverse iteration; for non-null controllers sets `controller.transform.parent = null; controller.enabled = true;` so controllers are not destroyed/disabled with the hub.
  - `private void RefreshName()`: `gameObject.name = "[SpaCats] ControllersHub"`.

- Editor (`ControllersHubEditor.cs`)
  - Class name actually `ControllersHubnEditor : Editor`, `[CustomEditor(typeof(ControllersHub), true)]`.
  - Tabs `Settings`, `Info`, `Default`; `_showSingletonSettings = false`.
  - `OnInspectorGUI()`: `serializedObject.Update()`, toolbar, spacer, switch.
    - `Settings`: `DrawSettingsTab()` → `TryDrawSingletonParameters()`: foldout `"Singleton Parameters"`. Expanded: `AlwaysOnTop` (with immediate `targetScript.CheckHierarchy()` after field), `ShowLogs`, `ShowSLogs`; then `serializedObject.ApplyModifiedProperties()`.
    - `Info`: `GUILayout.TextArea("Is Instance: " + targetScript.IsInstance)` and `PropertyField` for `_controllers`. Note: `ApplyModifiedProperties()` is not called in this tab, so edits here are not applied to the serialized object.
    - `Default`: `DrawDefaultInspector()` (and no explicit apply).

---

### Call sequences

#### First access to `ControllersHub.Instance`
1. `FindFirstObjectByType<ControllersHub>()`.
2. If not found: new `GameObject` named `"ControllersHub"`, `AddComponent<ControllersHub>()`.
3. `Singleton.Awake`: `_instance = this`, `DontDestroyOnLoad` in Play Mode, `SAwake()` (log + `CheckHierarchy`; hub also resets `_sceneInitScheduled`), `SceneLoaderHelper.MarkActiveSceneDirty()`.
4. `Instance` calls `SSetDefaultParameters()`: hub sets `ShowLogs = false`, `ShowSLogs = false`, `AlwaysOnTop = true`, `CheckHierarchy()`.
5. Unity calls `OnEnable` during `AddComponent`: `SOnEnable()` logs, `RefreshName()` sets `[SpaCats] ControllersHub`, `Clear()` empties the registry and raises `OnHubClear`; `Singleton.OnEnable` subscribes to scene events and editor `SceneView.duringSceneGui`.

#### Play Mode startup
1. Scene objects initialize. `ControllersHub` (`[DefaultExecutionOrder(-20)]`) runs `Awake` → `OnEnable`.
2. Each `Controller`: `Awake` → name/hierarchy/`MarkActiveSceneDirty`; if playing or `ExecuteInEditor`, `CAwake()` and `TryRegister()` → `ControllersHub.Instance.RegisterController(this)` (will create hub if missing) → uniqueness check/sort → `_registered = true` → `OnControllerRegistered` → `COnRegister()` (base: `TryDispose(); TryCreate();`). Then `OnEnable` → `TryRegister` (no-op if already), `RefreshName`, `CheckHierarchy`, filter (`ExecuteInEditor || Application.isPlaying`), `COnEnable()`, and if registered `COnRegisteredEnable()`.
3. Every frame Unity drives hub `Update`/`FixedUpdate`/`LateUpdate`. Hub calls controller `CUpdate`/`CLateUpdate`/`CSharedUpdate` in reverse list order (lowest `ExecuteOrder` first) for controllers passing the editor/play filter, then invokes `OnHubUpdate`/`OnHubLateUpdate`/`OnHubSharedUpdate`/`OnHubFixedUpdate`.
4. `Hub.SSharedUpdate` is called from `Singleton.Update` (`isGuiCall = false`) and from editor `DuringSceneGui` (`isGuiCall = true`).

#### Scene load
1. `SceneManager.sceneLoaded` → `Singleton.HandleSceneLoaded` → `Hub.SOnSceneLoaded` (singleton logs `"OnSceneLoaded"`).
2. Hub stops previous init coroutine, sets `_sceneInitScheduled = true`, starts `BasicIEnumerators.WaitNextFrame(..., 2)` — callback runs after two `WaitForEndOfFrame` yields.
3. `FinishOnSceneLoaded`: for each allowed controller calls `ExternalOnSceneLoaded(scene, mode)`: `COnSceneLoaded` when `PersistsAtScenes` allows (or is empty), otherwise `DestroyController()`; then `ApplyHierarchyOrderToChildren()`; then `OnHubSceneLoaded`; then log `"OnHubSceneLoaded"`.

#### Scene unload
`SceneManager.sceneUnloaded` → `Singleton.HandleSceneUnloaded` → `Hub.SOnSceneUnloading`: base log, then allowed controllers get `COnSceneUnloading(scene)` (base calls `ForceFinishJobs()` and logs), then `OnHubSceneUnloading`.

#### Controller `OnEnable` / `OnDisable`
- Enable: `TryRegister` (also runs in Edit Mode before the filter), then name/hierarchy, then if `ExecuteInEditor || Application.isPlaying`: `COnEnable`, then `COnRegisteredEnable` (if registered).
- Disable: if registered — `COnRegisteredDisable` (base `TryDispose`), `UnRegisterController`; `_registered = false`; then if `ExecuteInEditor || Application.isPlaying`: `COnDisable`.
- Re-enabling registers again; duplicate registration is rejected and the object is destroyed via `DestroyController()`.

#### Exiting Play Mode
1. `OnApplicationQuit`: `Singleton` sets `_applicationIsQuitting = true` and calls `SOnApplicationQuit`; `Controller` sets its own `_applicationIsQuitting = true` and calls `COnApplicationQuit`.
2. `OnDisable`/`OnDestroy` follow Unity lifecycle: singleton unsubscribes in `OnDisable`; hub `SOnDestroy` calls `HandleDestroyLogic()` detaching controllers (`parent = null`) and enabling them.
3. `SOnDestroy`/`COnDestroy` run; duplicates also receive `SOnDestroy`.

#### Domain Reload
- With normal domain reload (Play Mode enter/exit, recompilation) all statics reset (`_instance` of `Singleton<T>` and subclasses, static hub events, `OnControllerRegistered`, `OnPauseSwitched`, etc.); scenes restart and `Awake`/`OnEnable` recreate instances and subscriptions.
- With Domain Reload disabled (Enter Play Mode Options) statics can persist; these classes do not explicitly reset `_instance`/events, so stale subscriptions/instances are a project-level risk.

#### Edit Mode
- `[ExecuteInEditMode]` makes Unity call `Awake`/`OnEnable`/`OnDisable`/`Update` etc. in the editor.
- `Controller.Awake`: name/hierarchy/`MarkActiveSceneDirty` always run; with `ExecuteInEditor == false`, `CAwake` and registration are skipped. `Controller.OnEnable`: `TryRegister` always runs (the controller enters the hub list in Edit Mode), then returns before `COnEnable`/`COnRegisteredEnable` when `!ExecuteInEditor`.
- Hub `SUpdate`, `SLateUpdate`, `SSharedUpdate`, `SOnSceneUnloading`, `FinishOnSceneLoaded` call `C*` only for controllers with `ExecuteInEditor == true` in Edit Mode; `SingletonOnSceneGUI` calls `COnSceneGUI` for every non-null controller without that filter.
- `Singleton.Update` drives `SUpdate` + `SSharedUpdate(false)`; `SceneView.duringSceneGui` drives `SingletonOnSceneGUI` + `SSharedUpdate(true)`.
- `SceneLoaderHelper.MarkActiveSceneDirty()` in `Singleton.SAwake` and `Controller.Awake` marks the active scene dirty in Edit Mode.

---

### Typical usage examples

#### Hub-managed controller
```csharp
using Spacats.Utils;
using UnityEngine;
using UnityEngine.SceneManagement;

public class AudioController : Controller
{
    public override void CUpdate()
    {
        // feature logic, driven by the hub
    }

    protected override void COnRegister()
    {
        base.COnRegister();
        // initialize after successful registration
    }

    public override void COnSceneLoaded(Scene scene, LoadSceneMode mode)
    {
        base.COnSceneLoaded(scene, mode);
        // react to scene load when PersistsAtScenes allows it
    }
}
```

#### Retrieve a controller
```csharp
var audio = ControllersHub.Instance.GetController<AudioController>(tag: "Main");
if (audio != null) { /* use it */ }
```

#### Create your own singleton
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
        // per-frame service work
    }
}
```
Access with `GameServices.Instance`, `GameServices.HasInstance`, and `this.IsInstance`.

#### Examples in `Examples~`
- `Examples~/Spacats Utils Examples/ControllersHub`:
  - scenes [ControllersHubScene 1.unity](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scenes/ControllersHubScene%201.unity) and [ControllersHubScene 2.unity](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scenes/ControllersHubScene%202.unity);
  - prefabs `GameObject.prefab`, `[SpaCats] ExampleController.prefab`, `[SpaCats] ExampleController2.prefab`;
  - scripts [ExampleController.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleController.cs), [ExampleController2.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleController2.cs) (override `CSharedUpdate`, update `RandomValue`), [ExampleControllersGUIs.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleControllersGUIs.cs) (button `Load immediate: <SceneToLoad>` calls `SceneController.Instance.LoadSceneImmediate`), [ExampleControllerTestMonoScript.cs](../../Examples~/Spacats%20Utils%20Examples/ControllersHub/Scripts/ExampleControllerTestMonoScript.cs) (subscribes to `ControllersHub.OnHubSceneLoaded`).
- `Examples~/Spacats Utils Examples/Singleton`:
  - scene [SingletonExampleScene.unity](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scenes/SingletonExampleScene.unity) (Main Camera + `ExampleSingleton` prefab instance);
  - prefab `ExampleSingleton.prefab` (`ShowLogs: 1`, `TestValue: 123`);
  - scripts [ExampleSingleton.cs](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scripts/ExampleSingleton.cs) (overrides `SAwake`, `SOnEnable`, `SOnDisable`, `SOnDestroy`, `SSharedUpdate`, `SOnApplicationQuit`) and [ExampleSingletonEditor.cs](../../Examples~/Spacats%20Utils%20Examples/Singleton/Scripts/Editor/ExampleSingletonEditor.cs) (shows `Is Instance`).

---

### Limitations and pitfalls
- `Singleton<T>.Instance` auto-creates the object when missing; this can happen via `IsInstance` or controller `CheckHierarchy` — be aware of Edit Mode side effects.
- `Singleton<T>` is not thread-safe; `DontDestroyOnLoad` is applied only during Play Mode initialization/creation.
- `Singleton<T>.OnDestroy` and `OnApplicationQuit` do not check `IsInstance`; duplicates also receive `SOnDestroy`.
- `Controller.OnEnable` registers even when `ExecuteInEditor == false`; in Edit Mode the controller sits in the hub list but its `C*` callbacks (except `COnSceneGUI`) are filtered out.
- Static hub events are not cleared explicitly; with disabled domain reload, subscribers must unsubscribe themselves.
- `GetController<T>` uses `OfType<T>()`, so it also returns subclasses of `T`.
- `UnRegisterController(null)` throws `NullReferenceException` because of logging `controller.gameObject.name`.
- The hub inspector's `Info` tab does not call `ApplyModifiedProperties()`; edits to `_controllers` there are not applied.
- The editor class name is `ControllersHubnEditor` (typo preserved in code); do not rename it in documentation.
