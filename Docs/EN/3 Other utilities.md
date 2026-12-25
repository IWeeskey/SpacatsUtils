### Overview
This document covers utilities from `Scripts/Misc/**`, `Scripts/PauseController/**` (including `Editor/` and `PauseDependent/`) and `Scripts/SceneController/**` (including `Editor/`). All classes are in namespace `Spacats.Utils`.

---

### Misc

#### `TimeTracker` (`Scripts/Misc/TimeTracker.cs`)
- Purpose: a static micro-profiler measuring real elapsed time between `Start(tag)` and `Finish(tag)` using `System.Diagnostics.Stopwatch`.
- Declaration: `public static class TimeTracker`; in the editor it has `[InitializeOnLoad]` (static constructor calls `ClearAll()`); also `[RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)] private static void ClearOnRuntimeLoad()` → `ClearAll()`.
- Public API:
  - `public static void Start(string tag)` — if a timer with the tag already exists, `Stopwatch.Restart()`; otherwise creates `TimerData { Stopwatch = Stopwatch.StartNew(), Tag = tag }`.
  - `public static (double, string) Finish(string tag, bool showLogs = true)`:
    - if tag is missing — `Debug.LogWarning($"[TimeTracker] No timer with tag '{tag}' found.")` and returns `(0f, "0")`;
    - stops the `Stopwatch`, computes `ms = Elapsed.TotalMilliseconds`, `fps = 1000.0 / ms`;
    - builds `"[TimeTracker] '{tag}': {ms:F3} ms Potential FPS: {fps:F1}"`;
    - when `showLogs == true`, logs it via `Debug.Log`;
    - removes the timer from the dictionary and returns `(ms, result)`.
  - Private `ClearAll()` clears the `_activeTimers` dictionary.
- Requirements: none for scene/object; works in Edit Mode and Play Mode.
- Limitations:
  - measurements use system `Stopwatch`, not Unity `Time` (independent of `timeScale`/pause);
  - if `ms == 0`, `fps` is `Infinity`;
  - the dictionary is not thread-safe; an unpaired `Start` leaves a timer until `ClearAll` (domain reload / Play Mode entry);
  - the `"0"` string returned for a missing tag is not a real millisecond count.

#### `GUIButtons` (`Scripts/Misc/GUIButtons.cs`)
- Purpose: prototype IMGUI button strip at the bottom of the screen; intended for inheritance.
- Declaration: `[ExecuteInEditMode] public class GUIButtons : MonoBehaviour`.
- Public fields:
  - `public bool PerformLogic = true;` — master toggle for drawing/logic.
  - `public bool ExecuteInEditor = true;` — allow working in Edit Mode.
  - `public int ButtonCount { get; set; }` — getter returns `_buttonCount`; setter is implemented as `_buttonCount = Mathf.Max(1, 20);` (always sets 20, ignoring the assigned value — a code quirk).
- Private/serialized settings:
  - `[Range(1, 20)] [SerializeField] private int _buttonCount = 3;`
  - `[Range(0f, 1f)] [SerializeField] private float _buttonHeightPercent = 0.08f;`
  - `[Range(0f, 1f)] [SerializeField] private float _buttonBottomPercent = 1f;`
  - `[Range(1, 10)] [SerializeField] private float _buttonSpacing = 5f;`
  - `[Range(0f, 1f)] [SerializeField] private float _fontScale = 0.4f;`
- Protected override points:
  - `protected virtual void OnButtonClick(int index)` — default `Debug.Log($"Button {index + 1} pressed")`.
  - `protected virtual string GetButtonLabel(int index)` — default `$"Button {index + 1}"`.
- `OnGUI()` behavior:
  - returns if `!PerformLogic`, or `!Application.isPlaying && !ExecuteInEditor`, or `_buttonCount <= 0`;
  - `buttonHeight = Screen.height * _buttonHeightPercent`;
  - `totalSpacing = _buttonSpacing * (_buttonCount + 1)`;
  - `buttonWidth = (Screen.width - totalSpacing) / _buttonCount`;
  - `y = Screen.height * _buttonBottomPercent - buttonHeight - _buttonSpacing`;
  - sets `GUI.skin.button.fontSize = Mathf.RoundToInt(buttonHeight * _fontScale)` (globally changes the button skin);
  - draws `_buttonCount` buttons in a row at `x = _buttonSpacing + i * (buttonWidth + _buttonSpacing)`; pressing calls `OnButtonClick(i)`.
- Requirements: a GameObject in the scene/prefab; no dependency on `ControllersHub`.
- Edit/Play Mode: in Edit Mode only with `ExecuteInEditor == true` (and `PerformLogic == true`); in Play Mode whenever `PerformLogic` is true.
- Limitations: with a narrow screen `buttonWidth` can become negative; global `GUI.skin.button` mutation; the `ButtonCount` setter always produces 20.

#### `GUIFps` (`Scripts/Misc/GUIFps.cs`)
- Purpose: IMGUI overlay with FPS and telemetry (GPU/CPU device names, memory, frame timings).
- Declaration: `[DefaultExecutionOrder(-10)] public class GUIFps : Controller` (inherits `Controller` fields/hooks and registers in `ControllersHub`).
- Public fields:
  - `[Range(0f, 1f)] public float PosX = 0.01f;`
  - `[Range(0f, 1f)] public float PosY = 0.01f;`
  - `[Range(0f, 0.05f)] public float FontSize = 0.025f;`
  - `public Color FontColor = Color.gray;`
  - `public Font MonoFont;`
  - `public bool LogicEnabled = true;`
  - `public bool ShowExtra = true;`
- Key method:
  - `public override void CSharedUpdate(bool isGuiCall = false)`: calls `base.CSharedUpdate()`; returns if `isGuiCall`; otherwise `DoLogic()`.
- Private logic `DoLogic()`:
  - returns if `!ExecuteInEditor && !Application.isPlaying` or `!LogicEnabled`;
  - `_deltaTime = Time.unscaledDeltaTime`;
  - `FrameTimingManager.CaptureFrameTimings()`; if `GetLatestTimings(1, _frameTimings) > 0` and `cpuMainThreadFrameTime > 0`: stores `_cpuMainMs = cpuMainThreadFrameTime`, `_cpuRenderMs = cpuRenderThreadFrameTime`, `_gpuMs = gpuFrameTime`, `_timingReady = true`;
  - memory: first `TryGetMemoryNative` via P/Invoke `psapi.dll` (`GetProcessMemoryInfo`); on failure `Process.GetCurrentProcess().WorkingSet64` (inside try/catch); on exception `UnityEngine.Profiling.Profiler.GetTotalAllocatedMemoryLong()`.
- `OnGUI()`:
  - returns if `!ExecuteInEditor && !Application.isPlaying` or `!LogicEnabled`;
  - computes `mainFontSize = Mathf.RoundToInt(screenWidth * FontSize)`, `smallFontSize = Mathf.RoundToInt(mainFontSize * 0.6f)`;
  - font: `MonoFont` or a dynamic OS font from candidates `Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace` (`Font.CreateDynamicFontFromOSFont(name, 16)`); caches GUI styles when screen size/font size changes;
  - `fps = _deltaTime > 0f ? 1f / _deltaTime : 0f`;
  - with `ShowExtra == false`: draws only `{fps:000}` in the large style at `Rect(x, y, 300, 100)`;
  - with `ShowExtra == true`: draws `SystemInfo.graphicsDeviceName`, `SystemInfo.processorType`, `FPS: {fps:000}`, `MEM: <XX.X> MB` or `GB` (threshold `1 GiB`), and `CPU: <..> ms`, `GPU: <..> ms`, `CPU->GPU: <..> ms` (when `_timingReady`, otherwise `-- ms`).
  - Private cache fields: `_mainStyle`, `_smallStyle`, `_lastScreenW`, `_lastScreenH`, `_lastFontSize`, `_process`, `_memBytes`, `_frameTimings = new FrameTiming[1]`.
- Requirements: a component on a scene object; Edit Mode display requires `ExecuteInEditor == true` (and a hub calling `CSharedUpdate`).
- Edit/Play Mode: `ExecuteInEditor` determines whether `DoLogic`/`OnGUI` work in Edit Mode; `CSharedUpdate` is called by the hub (in the editor also from `SceneView.duringSceneGui`, but `isGuiCall == true` calls are ignored). In Play Mode it updates normally via the hub.
- Limitations: P/Invoke `psapi.dll` is Windows-only (other platforms use the fallback); `GUIFps` is not a singleton and has no `Instance`; a `ControllersHub` is required in the scene (`Controller` creates it if missing on registration); `OnGUI` only draws in Play Mode if `LogicEnabled` is true.
- Inspector `GUIFpsEditor` (`Scripts/Misc/Editor/GUIFpsEditor.cs`): `[CustomEditor(typeof(GUIFps), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawFields(); serializedObject.ApplyModifiedProperties();`; `SetDefaultParameters()` forces `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`; `DrawFields()` draws `LogicEnabled`, `ShowExtra`, `ExecuteInEditor`, `PosX`, `PosY`, `FontSize`, `FontColor`, `MonoFont`.

#### `GUILogViewer` (`Scripts/Misc/GUILogViewer.cs`)
- Purpose: in-game IMGUI log overlay with scrolling and color-coding by log type.
- Declaration: `[DefaultExecutionOrder(-10)] public class GUILogViewer : Controller`.
- Public members:
  - `public bool LoggingEnabled = true;` — collection and display of logs.
  - `public Font MonoFont;`
  - `public bool IsOpened => _isLogOpen;`
  - `public void OpenLog()` / `public void CloseLog()` — toggle `_isLogOpen`.
  - `public void ClearLog()` — clears the `_logs` list.
  - `public static GUILogViewer Instance { get; }` — returns `_instance`; if `null`, logs `Debug.LogError("GUILogViewer is not registered yet!")` and returns `null`.
- Private/serialized fields:
  - `[Range(0f, 1f)] [SerializeField] private float _topPercent = 0.0f;`
  - `[Range(0f, 1f)] [SerializeField] private float _bottomPercent = 0.1f;`
  - `[Range(0.001f, 0.2f)] [SerializeField] private float _fontSizePercent = 0.02f;`
  - `[SerializeField] private bool _isLogOpen = false;`
  - `private Vector2 _scrollPosition; private readonly List<LogEntry> _logs = new List<LogEntry>();` with `LogEntry { string Message; LogType Type; }`.
- `Controller` hooks:
  - `protected override void COnRegister()` — `base; _instance = this;`
  - `protected override void COnEnable()` — `base; if (!LoggingEnabled) return; Application.logMessageReceived += HandleLog;`
  - `protected override void COnDisable()` — `base; if (!LoggingEnabled) return; Application.logMessageReceived -= HandleLog;`
  - `HandleLog(string logString, string stackTrace, LogType type)`: if `LoggingEnabled`, adds a `LogEntry` (stack trace is not stored, no size cap).
- `OnGUI()`:
  - only when `Application.isPlaying`; otherwise returns;
  - returns if `!LoggingEnabled || !_isLogOpen`;
  - area: `topY = Screen.height * _topPercent`, `bottomY = Screen.height * _bottomPercent`, `height = Screen.height - topY - bottomY`, `windowRect = (0, topY, Screen.width, height)`; draws a semi-transparent black background (`GUI.DrawTexture` with `Texture2D.whiteTexture`, color `Color(0, 0, 0, 0.7f)`);
  - configures `GUI.skin.label`: `fontSize = RoundToInt(Screen.width * _fontSizePercent)`, `wordWrap = true`, `font = MonoFont ?? GetDefaultMonospaceFont()` (OS candidates `Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace`);
  - `contentHeight = _logs.Count * (lineHeight + 4)`; `GUI.BeginScrollView(windowRect, _scrollPosition, new Rect(0, 0, Screen.width - 20, contentHeight))`;
  - for each log: `GUI.Label(new Rect(5, y, Screen.width - 30, lineHeight * 3), log.Message)` colored by `GetColorForLogType`: `Warning` — yellow, `Error`/`Exception`/`Assert` — red, otherwise white; step `y += lineHeight + 4`;
  - resets `GUI.contentColor = Color.white; GUI.EndScrollView();`.
- Requirements: scene object; in Play Mode `OnGUI` draws while the object is active; `Instance` requires registration in the hub.
- Edit/Play Mode: `OnGUI` draws nothing in Edit Mode (`!Application.isPlaying`). Log subscription happens in `OnEnable`/`OnDisable` when `LoggingEnabled` is true; toggling `LoggingEnabled` at runtime does not re-subscribe/unsubscribe until the next enable/disable or scene reload.
- Inspector `GUILogViewerEditor` (`Scripts/Misc/Editor/GUILogViewerEditor.cs`):
  - `[CustomEditor(typeof(GUILogViewer), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawLogFields(); serializedObject.ApplyModifiedProperties();`
  - `SetDefaultParameters()` forces `ExecuteInEditor = false`, `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`;
  - `DrawLogFields()`: `GUILayout.TextArea("Is Opened: " + targetScript.IsOpened)` and fields `LoggingEnabled`, `_topPercent`, `_bottomPercent`, `_fontSizePercent`, `MonoFont`.
- Limitations: unbounded log list (memory growth); mutates global `GUI.skin.label`; `Instance` can be `null` (error logged, no exception); if `LoggingEnabled` was false during `OnEnable`, no subscription is made and logs are not collected until re-enable.

#### `GUIPermanentMessage` (`Scripts/Misc/GUIPermanentMessage.cs`)
- Purpose: permanently displayed IMGUI message (e.g. scene name/status) with numbered extra lines.
- Declaration: `[DefaultExecutionOrder(-10)] public class GUIPermanentMessage : Controller`.
- Public members:
  - `public static GUIPermanentMessage Instance { get; }` — returns `_instance`; if `null`, logs `Debug.LogError("GUIPermanentMessage is not registered yet!")`.
  - `public static bool HasInstance => _instance != null;`
  - `[Range(0f, 1f)] public float PosX = 0.01f; [Range(0f, 1f)] public float PosY = 0.01f; [Range(0f, 0.05f)] public float FontSize = 0.025f; public Color FontColor = Color.gray; public Font MonoFont; public bool LogicEnabled = true;`
  - `public string Message { get; set; }` — reads/writes `_mainMessage`.
  - `public void SetMessageLine(string value, int index)` — extends `_messageLines` with empty strings up to `index` inclusive (`for i = startCount; i <= index; i++ Add("")`) and sets `_messageLines[index] = value ?? ""`. A negative `index` throws an argument exception from the list.
  - `public void ClearAll()` — clears `_mainMessage`, `_messageLines`, `_cachedFull`.
- Private/serialized fields: `[SerializeField] private string _mainMessage = ""; [SerializeField] private string _cachedFull = ""; [SerializeField] private List<string> _messageLines = new List<string>();`; style cache `_mainStyle`, `_lastScreenW/H`, `_lastFontSize`, static `StringBuilder _sb = new StringBuilder(512)`.
- Hook `COnRegister()`: `base; _instance = this;`
- `OnGUI()`:
  - returns if `!ExecuteInEditor && !Application.isPlaying` or `!LogicEnabled`;
  - `BuildFullString()`: clears the `StringBuilder`, appends `_mainMessage`, then for each `_messageLines[i]` appends `'\n' + i + ": " + _messageLines[i]`; stores into `_cachedFull` (rebuilt every frame even if data did not change);
  - font: `MonoFont` or OS monospace fallback (`Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace`);
  - caches the style when screen width/height or font size change; `mainFontSize = RoundToInt(screenWidth * FontSize)`;
  - `width = 2000f; height = _mainStyle.CalcHeight(new GUIContent(_cachedFull), width);`
  - `GUI.color = FontColor; GUI.Label(new Rect(x, y, width, height), _cachedFull, _mainStyle);` with `x = PosX * screenWidth`, `y = PosY * screenHeight`.
- Requirements: scene object; `Instance` requires registration in the hub.
- Edit/Play Mode: in Edit Mode draws with `ExecuteInEditor == true` and `LogicEnabled == true`; `Message`/`SetMessageLine` can be called in Edit Mode, but redraw happens only when `OnGUI` runs.
- Inspector `GUIPermanentMessageEditor` (`Scripts/Misc/Editor/GUIPermanentMessageEditor.cs`):
  - `[CustomEditor(typeof(GUIPermanentMessage), true)]`; `SetDefaultParameters()` resets `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`;
  - draws `LogicEnabled`, `ExecuteInEditor`, `PosX`, `PosY`, `FontSize`, `FontColor`, `MonoFont`, `_mainMessage`, `_messageLines`; then `serializedObject.ApplyModifiedProperties()`.
- Limitations: `_cachedFull`/`StringBuilder` rebuilt every frame; fixed `width = 2000f` may overflow narrow screens; negative index in `SetMessageLine` is unguarded; `MonoFont` is optional (fallback).

#### `PlaneGridObjectCreator` (`Scripts/Misc/PlaneGridObjectCreator.cs`)
- Purpose: creates a grid of prefab instances on the XZ plane under `Parent` with `Gap`, random skipping by `Chance` and random Euler angles.
- Declaration: `public class PlaneGridObjectCreator : MonoBehaviour` (no `[ExecuteInEditMode]`; Edit Mode calls come from inspector buttons).
- Public fields:
  - `[Range(0f, 1f)] public float Chance = 1f;` — spawn probability (skip when `Chance < Random.Range(0f, 1f)`).
  - `[Min(1)] public int ImmediateSize = 10;` — grid size for `GenerateImmediate()`/`CreateInstant()`.
  - `[Min(1)] public int PlaymodeSize = 10;` — grid size for `Start()`.
  - `[Min(0f)] public float Gap;`
  - `public Vector3 MinEulers; public Vector3 MaxEulers;`
  - `public GameObject Prefab; public Transform Parent;`
  - `public bool IEnumeratorCreation = true;` — in `Start()` yields `new WaitForSeconds(0.0f)` after each row (spreads across frames).
- Public methods:
  - `public void GenerateImmediate()` — calls `CreateInstant(ImmediateSize)`.
  - `public void CreateInstant(int size)` — validates `Parent`/`Prefab` (logs error `"GridObjectCreator Parent==null"` or warning `"Prefab not assigned"` and returns); calls `Clear()`; logs `"Trying to instantiate: " + size * size + " objects"`; `TimeTracker.Start("PlaneGridObjectCreator")`; nested loops `x, z < size` → `InstantiateAtGridPoint(x, z, size)`; `TimeTracker.Finish("PlaneGridObjectCreator", true)` (logs the measurement).
  - `public void Clear()` — `ClearChildren(Parent)`.
  - `public static void ClearChildren(Transform target)` — if `target == null`, `Debug.LogError("ClearChildren of NULL target!")` and returns; otherwise from the end `DestroyImmediate(target.GetChild(i).gameObject)`.
- Protected hook: `protected virtual void OnObjectInstantiated(GameObject gObject, int x, int z)` — empty; called after each object is created/positioned.
- Private `IEnumerator Start()`:
  - validates `Parent`/`Prefab` (same logs), `Clear()`, logs `PlaymodeSize * PlaymodeSize`;
  - loops `x, z < PlaymodeSize` → `InstantiateAtGridPoint(x, z, PlaymodeSize)`; after each row (`x`) when `IEnumeratorCreation == true` does `yield return new WaitForSeconds(0.0f)`; at the end one more `yield return new WaitForSeconds(0.0f)`.
  - `InstantiateAtGridPoint(int x, int z, int size)` (private): returns if `Chance < Random.Range(0f, 1f)`; `half = (size - 1) * Gap * 0.5f`; `localPos = (x * Gap - half, 0, z * Gap - half)`; `localEulers` — per-component `Random.Range(MinEulers, MaxEulers)`; `Instantiate(Prefab, Vector3.zero, Quaternion.identity, Parent)`, sets `localPosition` and `localEulerAngles`, calls `OnObjectInstantiated`.
- Inspector `PlaneGridObjectCreatorEditor` (`Scripts/Misc/Editor/PlaneGridObjectCreatorEditor.cs`): `[CustomEditor(typeof(PlaneGridObjectCreator))]`; `DrawDefaultInspector()`, buttons `Create Immediate` → `GenerateImmediate()`, `Clear` → `Clear()`.
- Requirements: assigned `Parent` (Transform) and `Prefab`; works in Edit Mode via inspector buttons (`DestroyImmediate` allowed) and in Play Mode (`Start`/buttons).
- Limitations: `Start()` only runs in Play Mode on an enabled component; `Chance` uses non-deterministic `Random.Range`; `ClearChildren` deletes **all** children of `Parent`, not only generator-created ones; `DestroyImmediate` in Play Mode is not recommended; `Clear()` on `Parent == null` logs an error via `ClearChildren`, while `Start`/`CreateInstant` check earlier.

#### `EnumEditAsset` (`Scripts/Misc/EnumEditAsset.cs`, `#if UNITY_EDITOR` only)
- Purpose: editor `ScriptableObject` (`[CreateAssetMenu(menuName = "Spacats/Enum Edit Asset", fileName = "EnumEditAsset")]`, `public sealed class EnumEditAsset : ScriptableObject`) to validate/append string tags into a `.cs` enum file.
- Public members:
  - `[SerializeField] public MonoScript _enumScriptFile;` — script with the target enum; enum name is assumed to equal `_enumScriptFile.name`.
  - `[SerializeField] public List<string> NewTagsToAdd = new List<string>();`
  - `public void AddToEnum()` — main entry:
    1. creates an unused local `enumLines`; validates `_enumScriptFile`, `AssetDatabase.GetAssetPath`, file existence and non-empty content (error logs with `[EnumEdit]` prefix);
    2. calls `ValidateNewTags()` — sanitizes `NewTagsToAdd`, `EditorUtility.SetDirty(this)`, `AssetDatabase.SaveAssets()`;
    3. reads `File.ReadAllLines` and scans with `ProcessEnumLine` (finds `enum <enumName>` and its body up to the closing brace);
    4. calls `AddValidatedTagsToEnum()` and finally `NewTagsToAdd.Clear()`.
  - `public static int Hash32(string s)` — deterministic 32-bit FNV-1a hash (`offset = 2166136261`, `prime = 16777619`, `unchecked`), returns signed `int` (may be negative).
- Private methods/logic:
  - `ValidateNewTags()` — returns if `NewTagsToAdd == null`; validates every element via `ProcessNewTag` into a new list and replaces `NewTagsToAdd`.
  - `ProcessNewTag(string original, List<string> validated)` — `null` → warning and skip; `Trim()`, `ToLowerInvariant()`; keeps `a-z`, `0-9`, `_`; other characters become `_` with consecutive underscores collapsed; trims leading/trailing underscores; empty result → warning and skip; if the first character is a digit, prepends `_`; logs an info message if the value was changed; appends to `validated`.
  - `AddValidatedTagsToEnum()` — re-checks `_enumScriptFile`, path, file and non-empty `NewTagsToAdd`; `FindEnumRange(allLines, enumName, out enumDeclLine, out enumEndBraceLine)` finds the first line containing substring `"enum " + enumName` and counts curly braces (including braces in comments/strings) until balance; `CollectEnumInfo` collects existing member names and explicit integer values (`TryParseEnumMember`), considering only lines inside the enum body and skipping empty and `//` lines; `newNames` are names not already present (exact equality); for each new name `BuildInsertLines` computes `id = Hash32(name)` and checks collisions:
    - if `existingValues.Contains(id)`: if `existingNameToValue[name] == id` — info "already present with the same value" and skip; else error about collision with the existing name (found by value) and skip;
    - if `newGeneratedValues.Contains(id)` — error about collision between new tags and skip;
    - otherwise adds line `"        " + name + " = " + id + ","`.
    - `InsertBeforeClosingBrace` inserts lines before the enum closing-brace line, writes the file (`File.WriteAllLines`), calls `AssetDatabase.SaveAssets()`, `AssetDatabase.ImportAsset(path)`, `AssetDatabase.Refresh()`, and logs the number of added tags and the path.
  - `FindEnumRange`, `CollectEnumInfo`, `TryParseEnumMember`, `BuildInsertLines`, `InsertBeforeClosingBrace`, `ProcessEnumLine`, `ShowLog` (private; `ShowLog` prefixes `_logPrefix = "[EnumEdit]"` and uses `Debug.Log`/`Warning`/`Error`).
- Inspector `EnumEditAssetEditor` (`Scripts/Misc/Editor/EnumEditAssetEditor.cs`): `[CustomEditor(typeof(EnumEditAsset), true)]`; `DrawDefaultInspector()`, button `Validate and Add` calls `targetScript.AddToEnum()`.
- Asset `Configs/EnumEditAsset.asset`: `m_Name: EnumEditAsset`; `_enumScriptFile` references `TestEnum.cs` (guid `0409d506d2b8a6b48874b6484157ce1a`); `NewTagsToAdd: [dsfhgfgd]`. Pressing `Validate and Add` will sanitize and insert the tag into `TestEnum.cs` with an FNV-1a hash.
- Requirements: editor only (`#if UNITY_EDITOR` — not compiled into builds); `MonoScript` must reference a file containing the enum declaration, the file name must equal the enum name; the file must exist on disk.
- Limitations: naive brace/comment/string parsing (not a C# parser); only explicit values of existing members are tracked (implicit auto-values are not in `existingValues` and may collide with generated hashes); `ProcessNewTag` transforms strings (lowercase; non-ASCII becomes `_`); on error mid-way `ValidateNewTags` may already have modified/saved `NewTagsToAdd`; `AddToEnum` clears `NewTagsToAdd` at the end even on partial addition; `File.WriteAllLines` uses platform line endings; no manual `.meta` creation is needed (Unity manages it).

#### `MouseMoverXZ` (`Scripts/Misc/MouseMoverXZ.cs`)
- Purpose: moves an object along the XZ plane following the mouse while keeping the object's Y.
- Declaration: `public class MouseMoverXZ : MonoBehaviour`.
- Private/serialized fields: `[SerializeField] private Camera _camera; [SerializeField] private InputActionReference _mouseMoveAction;`.
- Lifecycle:
  - `Awake()`: if `_mouseMoveAction == null && InputSystem.actions != null`, looks up `InputSystem.actions.FindAction("Gameplay/MouseMove")`; if found, creates `InputActionReference.Create(action)`. Then `_mouseMoveAction?.action?.Enable()` and `RefreshPosition()`.
  - `Update()` → `RefreshPosition()`.
  - `RefreshPosition()`: if `_camera == null`, uses `Camera.main`; reads `Vector2` from the action (`ReadValue<Vector2>()`) or `Vector2.zero` when no action/reference; builds `mousePos = (x, y, 0)` and sets `mousePos.z = Mathf.Abs(_camera.transform.position.y - pos.y)`; `worldPos = _camera.ScreenToWorldPoint(mousePos)`; updates `pos.x = worldPos.x; pos.z = worldPos.z; transform.position = pos;` (object Y unchanged).
- Requirements: a `Camera` (assigned or `Camera.main` tagged MainCamera); `Unity.InputSystem`; either the project-wide action `Gameplay/MouseMove` in `InputSystem.actions` or an assigned `InputActionReference`.
- Edit/Play Mode: Play Mode only (no `[ExecuteInEditMode]`, `Awake`/`Update` do not run in Edit Mode).
- Limitations: if `_camera == null` and `Camera.main == null` — `NullReferenceException`; uses `ScreenToWorldPoint` with depth derived from the camera/object height difference (approximate for orthographic/tilted cameras); the enabled action is not disabled in `OnDestroy`.

#### `ScreenShotCapture` (`Scripts/Misc/ScreenShotCapture.cs`)
- Purpose: controller handling Input System actions for screenshots and editor/game pause.
- Declaration: `[DefaultExecutionOrder(-10)] public class ScreenShotCapture : Controller`.
- Public members:
  - `public static ScreenShotCapture Instance { get; }` — logs `Debug.LogError("ScreenShotCapture is not initialized yet!")` when `null`, returns `_instance`.
  - `public static bool HasInstance => _instance != null;`
  - `public bool PerformLogic = true;`
  - `[Tooltip("Path to save screenshots")] public string SavePath = "C:/";`
  - `[Tooltip("Prefix to screenshot file name")] public string NamePrefix = "TestScreenShot";`
  - `[Tooltip("Resolution scale of screenshots")] public int SuperSize = 1;`
  - `[Tooltip("Change it to capture screenshot while not in play mode")] public bool EditorCaptureScreen = false;`
  - Private/serialized: `_captureScreenshotAction`, `_pauseEditorAction`, `_pauseGameAction` (`InputActionReference`).
- Hooks:
  - `protected override void COnRegister()`: `base`; `_instance = this`; when references are `null` and `InputSystem.actions != null`, creates references to `Debug/CaptureScreenshot`, `Debug/PauseEditor`, `Debug/PauseGame` via `InputActionReference.Create(InputSystem.actions.FindAction(...))` (without checking the `FindAction` result for `null`); then `Enable()` on all three actions (when the reference/action is not `null`).
  - `public override void CSharedUpdate(bool isGuiCall = false)`: returns if `!PerformLogic`; `base.CSharedUpdate()`; then `CatchScreenshotCapture()`, `CatchEditorPause()`, `CatchGamePause()` in that order.
- Private handlers:
  - `CatchEditorPause()`: returns if `_pauseEditorAction == null || !_pauseEditorAction.action.WasPressedThisFrame()`; otherwise `Debug.Break()` (stops the editor in Play Mode).
  - `CatchGamePause()`: returns if `_pauseGameAction == null || !_pauseGameAction.action.WasPressedThisFrame()`; returns if `!PauseController.HasInstance`; otherwise `PauseController.Instance.SwitchPause()`.
  - `CatchScreenshotCapture()`: entire body is inside `#if UNITY_EDITOR` (not in builds). `inputPressed = _captureScreenshotAction != null && _captureScreenshotAction.action.WasPressedThisFrame()`; returns if `!inputPressed && !EditorCaptureScreen`; sets `EditorCaptureScreen = false`; builds file name `SavePath + NamePrefix + "_" + Day + "_" + Month + "_" + Year + "_" + Hour + "_" + Minute + "_" + Second + ".png"` (no zero padding); `ScreenCapture.CaptureScreenshot(path, SuperSize)`; `Debug.Log(path)`.
- Requirements: `ControllersHub` (via `Controller`), Input System and project-wide actions named `Debug/CaptureScreenshot`, `Debug/PauseEditor`, `Debug/PauseGame` or assigned references; `PauseGame` requires `PauseController` in the scene (`HasInstance` check silently ignores it otherwise).
- Edit/Play Mode: driven by the hub via `CSharedUpdate`; in Edit Mode only with `ExecuteInEditor == true`; `CatchScreenshotCapture` works only in the editor and only with `inputPressed` or `EditorCaptureScreen == true`. In builds no screenshots are taken at all (method body is empty).
- Limitations: no null guard on `_pauseEditorAction.action`/`_pauseGameAction.action` (if a reference was created but `FindAction` returned `null`); in the editor with `ExecuteInEditor == true`, `CSharedUpdate` may also be called from `SceneView.duringSceneGui` (`isGuiCall` is not checked), so repeated firings are possible; `EditorCaptureScreen` is reset after the first attempt; default `SavePath` is `"C:/"` (write permissions required); screenshots are not supported in builds.

#### `BasicIEnumerators` (`Scripts/Misc/BasicIEnumerators.cs`)
- Purpose: static coroutine helpers.
- Declaration: `public static class BasicIEnumerators`.
- API: `public static IEnumerator WaitNextFrame(System.Action onNextFrame, int framesToSkip = 1)`:
  - `for (int i = 0; i < framesToSkip; i++) yield return new WaitForEndOfFrame();`
  - then `onNextFrame?.Invoke();`
- Requirements: started via `StartCoroutine` on an active `MonoBehaviour` in Play Mode (coroutines do not run in Edit Mode).
- Limitations: with `framesToSkip <= 0` the callback fires synchronously on the first coroutine step (no frame wait); `WaitForEndOfFrame` does not run in batchmode/without frame rendering.

#### `TestEnum` (`Scripts/Misc/TestEnum.cs`)
- Purpose: test enum demonstrating/validating `EnumEditAsset`.
- Declaration: `public enum TestEnum { None = 0 }`.
- Public members: only `None = 0`.
- Requirements/limits: a regular enum; used as the target of `Configs/EnumEditAsset.asset` (`_enumScriptFile`).

---

### `PauseController` and `PauseDependent`

#### `PauseController` (`Scripts/PauseController/PauseController.cs`)
- Purpose: centralized global pause with an event.
- Declaration: `[DefaultExecutionOrder(-10)] public class PauseController : Controller`.
- Public members:
  - `public static PauseController Instance { get; }` — logs `Debug.LogError("PauseController is not initialized yet!")` when `null`, returns `_instance`.
  - `public static bool HasInstance => _instance != null;`
  - `public static bool IsPaused => _paused;` (static property read by other systems, e.g. `MonoTweenController`).
  - `public delegate void PauseSwitched(bool _newState);`
  - `public static event PauseSwitched OnPauseSwitched;`
  - `public void SwitchPause()` — `PauseOFF()` if `_paused`, otherwise `PauseON()`.
  - `public void PauseON()` — returns if `!Application.isPlaying`; returns if already paused; `_paused = true; OnPauseSwitched?.Invoke(_paused);`.
  - `public void PauseOFF()` — returns if `!Application.isPlaying`; returns if not paused; `_paused = false; OnPauseSwitched?.Invoke(_paused);`.
- Hook `protected override void COnRegister()`: `base; _instance = this;`
- Requirements: a scene component for registration/inspector; the static `IsPaused` is readable without an instance (defaults to `false`).
- Edit/Play Mode: `PauseON`/`PauseOFF`/`SwitchPause` do nothing in Edit Mode (`!Application.isPlaying`) and raise no event; inspector buttons are ineffective in Edit Mode (`Paused` remains `False`). In Play Mode they flip the static flag and raise `OnPauseSwitched`.
- Inspector `PauseControllerEditor` (`Scripts/PauseController/Editor/PauseControllerEditor.cs`): `[CustomEditor(typeof(PauseController), true)]`; `OnInspectorGUI`: `GUILayout.TextArea("Paused: " + PauseController.IsPaused)`, buttons `Switch Pause` → `SwitchPause()`, `Pause ON` → `PauseON()`, `Pause OFF` → `PauseOFF()`. Standard `Controller` fields are not drawn.
- Limitations: static `_paused` is not reset on scene unload/disable/destroy of `PauseController` (only by domain reload in Play Mode); with Domain Reload disabled it can linger between runs; static events require subscribers to unsubscribe.

#### `AnimatorPause` (`Scripts/PauseController/PauseDependent/AnimatorPause.cs`)
- Purpose: pause subscriber for an `Animator` on the same GameObject.
- Declaration: `public class AnimatorPause : MonoBehaviour`; private fields `_selfAnimator`, `_eventSubscribed`, `_speedBeforePause = 1f`.
- Lifecycle: `Awake()` gets `GetComponent<Animator>()` and subscribes (`SubscribeEvents`); `OnEnable()` subscribes; `OnDisable()`/`OnDestroy()` unsubscribe (`UnSubscribeEvents`). Subscribes to `PauseController.OnPauseSwitched += PauseSwitched` with `_eventSubscribed` guard against double subscription.
- `PauseSwitched(bool value)`: on `true` saves `_speedBeforePause = _selfAnimator.speed` and sets `speed = 0f`; on `false` restores `speed = _speedBeforePause`.
- Requirements: `Animator` on the same GameObject; a `PauseController` in the scene (otherwise the event never fires; subscription is harmless).
- Edit/Play Mode: Play Mode only (no `[ExecuteInEditMode]`).
- Limitations: no `_selfAnimator == null` guard → `NullReferenceException` on event if `Animator` is missing; repeated `PauseON` does not re-fire (protected in `PauseController`); animator speed changes made while paused are overwritten on resume.

#### `ParticlePause` (`Scripts/PauseController/PauseDependent/ParticlePause.cs`)
- Purpose: pause subscriber for a `ParticleSystem` on the same GameObject.
- Declaration: `public class ParticlePause : MonoBehaviour`; private `_selfParticleSystem`, `_eventSubscribed`.
- Lifecycle same as `AnimatorPause`: `Awake` caches `GetComponent<ParticleSystem>()`, `OnEnable` subscribes, `OnDisable`/`OnDestroy` unsubscribe.
- `PauseSwitched(bool value)`: returns if `_selfParticleSystem == null`; on `true`: if `isPlaying`, `_selfParticleSystem.Pause(true)`; on `false`: if `isPaused`, `_selfParticleSystem.Play(true)` (both calls with `withChildren = true`).
- Requirements: `ParticleSystem` on the same GameObject; `PauseController` in the scene.
- Edit/Play Mode: Play Mode only; no `[ExecuteInEditMode]`.
- Limitations: only affects systems that are playing/paused at the event moment; child systems are included via `withChildren = true`; if no `ParticleSystem` is present it silently does nothing (guarded).

#### `TrailPause` (`Scripts/PauseController/PauseDependent/TrailPause.cs`)
- Purpose: pause subscriber for a `TrailRenderer` on the same GameObject; preserves the trail during pause and smoothly restores its original length.
- Declaration: `public class TrailPause : MonoBehaviour`.
- Public members:
  - `[Range(0.001f, 0.2f)] public float TimeRecoverySpeed = 0.02f;` — recovery factor in `Update`.
  - `public void FinishTrail()` — saves `_beforeFinish = _selfTrail.time;` and sets `_selfTrail.time = 0f;`.
  - `public void ResumeFromeFinish()` (typo in code) — `_selfTrail.time = _beforeFinish;`.
- Private fields: `_selfTrail`, `_pauseTime`, `_resumeTime`, `_trailTime = 1.0f`, `_beforeFinish`, `_eventSubscribed`, `_paused = false`.
- Lifecycle: `Awake()` — `GetComponent<TrailRenderer>()`, `_trailTime = _selfTrail.time` (no null guard), subscribe; `OnEnable` subscribe; `OnDisable`/`OnDestroy` unsubscribe.
- `PauseSwitched(bool value)`:
  - `_paused = value;`
  - on `true`: `_pauseTime = Time.time; _selfTrail.time = Mathf.Infinity;`
  - on `false`: `_resumeTime = Time.time; _selfTrail.time = (_resumeTime - _pauseTime) + _trailTime;`
- `Update()`: returns if `_paused`; if `_selfTrail.time > _trailTime`: `_selfTrail.time -= (_selfTrail.time - _trailTime) * TimeRecoverySpeed;` (exponential approach to `_trailTime` per frame).
- Requirements: `TrailRenderer` on the same GameObject; `PauseController` in the scene.
- Edit/Play Mode: Play Mode only; does not run in Edit Mode.
- Limitations: no `_selfTrail == null` guard; recovery speed is frame-rate dependent (not multiplied by `deltaTime`); uses `Time.time` (if the project sets `Time.timeScale = 0`, pause/resume time differences may be distorted); during pause sets `Infinity` (trail does not shrink while paused); `ResumeFromeFinish` restores the last value saved by `FinishTrail`.

---

### `SceneController` and `SceneLoaderHelper`

#### `SceneController` (`Scripts/SceneController/SceneController.cs`)
- Purpose: high-level scene loading controller with events and an optional delay driven by a `MonoTweenUnit`.
- Declaration: `[DefaultExecutionOrder(-10)] public class SceneController : Controller`.
- Public members:
  - `public static SceneController Instance { get; }` — logs `Debug.LogError("SceneController is not registered yet!")` when `null`, returns `_instance`.
  - `public string LoadingSceneName => _loadingSceneName;`
  - `public bool IsLoading => _isLoading;`
  - `public event UnityAction<string> OnLoadStarted;`
  - `public event UnityAction<string, float> OnLoading;`
  - `public event UnityAction<string> OnLoadFinished;`
  - `public void LoadSceneImmediate(string sName, float delay = 0f)`:
    - returns if `_isLoading`;
    - `_isLoading = true; _loadingSceneName = sName;`
    - if `delay > 0f` — `LoadSceneImmediateWithDelay(sName, delay); return;`
    - otherwise: `OnLoadStarted?.Invoke(sName); OnLoading?.Invoke(sName, 1f); SceneManager.LoadScene(sName, LoadSceneMode.Single);`
  - `public void LoadSceneAsync(string sName)`:
    - returns if `_isLoading`;
    - if `!Application.isPlaying` — `Debug.Log("Please enter play mode"); return;`
    - `_isLoading = true; _loadingSceneName = sName;`
    - calls `SceneLoaderHelper.LoadSceneAsync(this, sName, progress => { Debug.Log($"Loading progress: {progress * 100f}%"); }, LoadSceneMode.Single);` (returned coroutine is ignored; `OnLoadStarted`/`OnLoading` are not raised).
- Private:
  - `LoadSceneImmediateWithDelay(string sName, float delay)`:
    - if `_sceneDelayTween == null`: creates `new MonoTweenUnit(delay: delay, duration: 0f, onStart: () => {}, onLerp: (float lerp) => {}, onEnd: () => { SceneManager.LoadScene(sName, LoadSceneMode.Single); })` (captures the first `sName` passed);
    - `_sceneDelayTween.Delay = delay; OnLoadStarted?.Invoke(sName); _sceneDelayTween.Start();`
- Hooks:
  - `protected override void COnRegister()`: `base; _instance = this;`
  - `public override void COnSceneLoaded(Scene scene, LoadSceneMode mode)`: returns if `!_registered`; `base.COnSceneLoaded(scene, mode); _isLoading = false; _loadingSceneName = ""; OnLoadFinished?.Invoke(scene.name);`
  - `public override void COnSceneUnloading(Scene scene)`: `base.COnSceneUnloading(scene);`
- Requirements: a scene component and `ControllersHub` (via `Controller`); `LoadSceneImmediate` with delay also requires an active `MonoTweenController` (otherwise the tween never updates and loading never occurs); `LoadSceneAsync` requires Play Mode.
- Edit/Play Mode: `LoadSceneAsync` in Edit Mode logs `"Please enter play mode"` and returns; `LoadSceneImmediate` has no explicit Play Mode guard and calls `SceneManager.LoadScene` directly (not a standard Edit Mode operation in Unity); `COnSceneLoaded` is invoked by the hub after scene load (delayed by 2 frames in `ControllersHub.FinishOnSceneLoaded`) only if the controller is registered and not destroyed by `PersistsAtScenes`.
- Inspector `SceneControllerEditor` (`Scripts/SceneController/Editor/SceneControllerEditor.cs`): `[CustomEditor(typeof(SceneController), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawFields(); serializedObject.ApplyModifiedProperties();`, where `SetDefaultParameters` forces `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`, `PersistsAtScenes.Clear()`; `DrawFields` draws `ExecuteOrder` and text areas `"Is Loading: " + targetScript.IsLoading`, `"LoadingSceneName: " + targetScript.LoadingSceneName`.
- Limitations:
  - cached `_sceneDelayTween` captures `sName` from the **first** `LoadSceneImmediateWithDelay` call; later delayed calls reload the first scene name (only `Delay` changes);
  - the delayed branch does not raise `OnLoading`; `_isLoading` stays true until `COnSceneLoaded`; if the tween is not updating/broken, loading never happens and `_isLoading` stays true;
  - `LoadSceneAsync` does not raise `OnLoadStarted`/`OnLoading`; progress is logged to `Debug.Log` every frame; `SceneLoaderHelper.LoadSceneAsync` result is not checked for `null`;
  - `OnLoadFinished` fires for any loaded scene as long as `SceneController` is registered (even if another system initiated the load);
  - like other `Controller`s, with empty `PersistsAtScenes` it becomes a child of the hub (the hub is `DontDestroyOnLoad` in Play Mode) and survives scene loads; with non-empty `PersistsAtScenes` the hub may destroy it.

#### `SceneLoaderHelper` (`Scripts/SceneController/SceneLoaderHelper.cs`)
- Purpose: static low-level scene loading helpers and active-scene editing helpers.
- Declaration: `public static class SceneLoaderHelper`.
- Public members:
  - `public static bool IsLoading => _isLoading;` (private static `_isLoading = false`; in the current code it is never set to `true`, only reset to `false`).
  - `public static void MarkActiveSceneDirty()` — returns if `Application.isPlaying`; inside `#if UNITY_EDITOR` gets `SceneManager.GetActiveScene()` and if valid calls `EditorSceneManager.MarkSceneDirty(scene)`.
  - `public static void SaveActiveScene()` — returns if `Application.isPlaying`; inside `#if UNITY_EDITOR` for a valid active scene calls `EditorSceneManager.SaveScene(scene)`.
  - `public static void LoadScene(string sceneName, LoadSceneMode mode = LoadSceneMode.Single)` — `SceneManager.LoadScene(sceneName, mode);`.
  - `public static bool IsSceneLoaded(string sceneName)` — iterates `SceneManager.sceneCount`/`GetSceneAt(i).name` and returns `true` on exact match.
  - `public static Coroutine LoadSceneAsync(MonoBehaviour runner, string sceneName, Action<float> onProgress = null, LoadSceneMode mode = LoadSceneMode.Single)`:
    - if `_isLoading` — returns `null` (the flag is never set to `true`, so this check effectively never triggers);
    - otherwise `return runner.StartCoroutine(LoadSceneRoutine(sceneName, onProgress, mode));`.
- Private coroutine `LoadSceneRoutine(string sceneName, Action<float> onProgress, LoadSceneMode mode)`:
  - `AsyncOperation operation = SceneManager.LoadSceneAsync(sceneName, mode);`
  - if `operation == null` → `Debug.LogError($"Scene {sceneName} not found!"); _isLoading = false; yield break;`
  - `operation.allowSceneActivation = false;`
  - `while (operation.progress < 0.9f) { onProgress?.Invoke(operation.progress); yield return null; }`
  - `onProgress?.Invoke(1f); _isLoading = false; operation.allowSceneActivation = true;`
- Requirements: Play Mode and an active `runner` for `LoadScene`/`LoadSceneAsync`; Edit Mode and not playing for `MarkActiveSceneDirty`/`SaveActiveScene` (otherwise no-op); `runner` must not be `null`.
- Edit/Play Mode: `LoadScene`/`LoadSceneAsync` are intended for Play Mode (in Edit Mode `SceneManager.LoadScene` is not a standard operation and `StartCoroutine` does not run); `MarkActiveSceneDirty`/`SaveActiveScene` work only in Edit Mode.
- Limitations: `_isLoading` is never set to `true` (concurrency guard does not work); on exception before `_isLoading = false` it remains false anyway; progress is reported with values `< 0.9` each frame, then `1f` before activation; after `allowSceneActivation = true` the coroutine ends without waiting for actual activation; `operation` is not disposed explicitly.

---

### How these pieces fit together
- HUD/diagnostics: `GUIFps` + `GUILogViewer` + `GUIPermanentMessage` (all `Controller`s registering in `ControllersHub`) + `GUIButtons`/`SceneLoadingButtons`.
- Pause: `PauseController` drives the flag/event; `AnimatorPause`, `ParticlePause`, `TrailPause` are attached to the same GameObject as the corresponding `Animator`/`ParticleSystem`/`TrailRenderer`.
- Scene loading: `SceneController` (events/delay/async) on top of `SceneLoaderHelper`; delayed immediate loading requires `MonoTweenController`.
- Measurements: `TimeTracker` is used in `PlaneGridObjectCreator`, `MonoTweenController` (with `PerformMeasurements`) and the `IterationsTest`/`TimeTrackerExample` examples.
- Editor enum editing: `EnumEditAsset` + `EnumEditAssetEditor` + `Configs/EnumEditAsset.asset`; default target is `TestEnum`.
