### MonoTween: Overview
MonoTween is a lightweight, code-first tweening utility without coroutines or external libraries (namespace `Spacats.Utils`). It consists of:
- `MonoTweenUnit` (`Scripts/MonoTween/MonoTweenUnit.cs`) — data and per-tween logic: delay, duration, steps, repeats, self-pause and callbacks.
- `MonoTweenController` (`Scripts/MonoTween/MonoTweenController.cs`) — a `Controller` that updates active tweens through `ControllersHub`, owns the pool, supports chains, global pause and measurements.
- Editor inspector — `MonoTweenControllerEditor` (`Scripts/MonoTween/Editor/MonoTweenControllerEditor.cs`).
- Infrastructure — `Controller` and `ControllersHub` (see `Docs/EN/1 Singleton, Controller, ControllersHub.md`).

---

### `MonoTweenUnit`
Declaration: `[Serializable] public class MonoTweenUnit`.

#### Constructor
```csharp
public MonoTweenUnit(
    float delay,
    float duration,
    Action onStart,
    Action<float> onLerp,
    Action onEnd,
    bool applyGlobalPause = true,
    int repeatCount = 0,
    int stepsCount = 0,
    bool useUnscaledTime = false)
```
Defaults and clamping in the constructor:
- `Delay = Mathf.Max(0f, delay);`
- `Duration = Mathf.Max(0.0001f, duration);` (zero/negative duration becomes `0.0001f`)
- `RepeatCount = Mathf.Max(0, repeatCount);`
- `StepsCount = Mathf.Max(0, stepsCount);`
- `ApplyGlobalPause = applyGlobalPause;` (default `true`)
- `UseUnscaledTime = useUnscaledTime;` (default `false`)
- `OnStart = onStart; OnLerp = onLerp; OnEnd = onEnd;`
- `ChainIndex = 0`, `UnitID = ""`, `OnChain = null`.

#### Properties and fields
- `public bool IsBroken => _isBroken`
- `public bool IsStarted => _preStarted` — true after `Start()`; reset to `false` when `Update` processes a completed/broken unit. It does **not** mean “the timer has passed Delay and started”.
- `public bool IsRunning => IsStarted && !IsComplete`
- `public bool ApplyGlobalPause { get; set; }` — whether to respect the global pause (`PauseController.IsPaused`).
- `public bool UseUnscaledTime { get; set; }` — use `Time.unscaledDeltaTime` instead of `Time.deltaTime`.
- `public bool IsComplete { get; private set; }` — set when the tween completes (or when a broken unit is processed).
- `public float Delay { get; set; }` — initial delay in seconds.
- `public float Duration { get; set; }` — duration in seconds.
- `public int RepeatCount { get; set; }` — number of replays after the first pass (total playthroughs = `RepeatCount + 1`).
- `public int StepsCount { get; set; }` — when > 0 enables stepped mode.
- `public int ChainIndex;` — public counter of chain passes; incremented in the last unit's `OnChain` inside `StartChain`.
- `public string UnitID = "";` — arbitrary string label (not used by controller logic).
- `public Action OnStart { get; set; }` — called once when the tween actually starts (after `Delay`).
- `public Action<float> OnLerp { get; set; }` — progress: `t` in `[0..1]` in normal mode; `stepProgress = stepIndex / StepsCount` in stepped mode.
- `public Action OnEnd { get; set; }` — called by the controller after completion if the tween was not broken.
- `public Action OnChain { get; set; }` — called by the controller immediately after `OnEnd` (used by chains; can be assigned by the user).

#### Methods
- `public void Start()`:
  - `bool alreadyRunning = IsRunning;`
  - `Reset();`
  - `_preStarted = true;`
  - if `!alreadyRunning` — `MonoTweenController.Instance.StartSingle(this);`
  - Consequences: if the unit was already running (`IsRunning == true`), calling `Start()` again resets its timers/repeats/steps but does **not** add it to the controller again (it is already in the list). If `MonoTweenController.Instance` is `null`, this throws `NullReferenceException` — the controller must exist in the scene.
- `public void Break()` — only sets `_isBroken = true`. The unit remains in the controller list until the next `UpdateLogic`; when `Update` processes it, it sets `IsComplete = true` and clears `_preStarted`; the controller then removes it without calling `OnEnd`/`OnChain`.
- `public void Reset()`:
  - `IsComplete = false; _isBroken = false; _started = false; _selfPaused = false; _delayTimer = 0f; _currentRepeat = 0; _time = 0f; _lastStepIndex = -1; _nextStepTime = 0f;`
  - Does not reset `_preStarted`, `Delay`, `Duration`, `RepeatCount`, `StepsCount`, `ApplyGlobalPause`, `UseUnscaledTime`, callbacks, `ChainIndex`, `UnitID`.
- `public void SelfPauseON()` — `_selfPaused = true;`
- `public void SelfPauseOFF()` — `_selfPaused = false;`
- `public void Update(float deltaTime, float unscaledDeltaTime, bool isGlobalPaused)` — called by `MonoTweenController.UpdateLogic`:
  1. If `IsComplete || _isBroken`: `IsComplete = true; _preStarted = false; return;`
  2. If `ApplyGlobalPause && isGlobalPaused` — return (neither delay nor progress accumulates).
  3. If `_selfPaused` — return.
  4. `float dt = UseUnscaledTime ? unscaledDeltaTime : deltaTime;`
  5. If not yet started (`!_started`):
     - `_delayTimer += dt;`
     - if `_delayTimer < Delay` — return;
     - `_started = true; _time = 0f; _lastStepIndex = -1;`
     - if `StepsCount > 0`: `_stepDuration = Duration / StepsCount; _nextStepTime = 0f;`
     - `OnStart?.Invoke();`
     - continues in the same call (adds `dt` and evaluates progress for this frame).
  6. `_time += dt; float t = Mathf.Clamp01(_time / Duration);`
  7. If `StepsCount > 0`:
     - `while (_time >= _nextStepTime && _lastStepIndex < StepsCount) { _lastStepIndex++; OnLerp?.Invoke(Mathf.Clamp01((float)_lastStepIndex / StepsCount)); _nextStepTime += _stepDuration; }`
     - Thus per pass `OnLerp` is called `StepsCount + 1` times with values `k / StepsCount` for `k = 0..StepsCount` (including `0` on the first update and `1` upon reaching the duration); multiple steps may fire in one frame when `dt` is large.
  8. Otherwise (smooth mode): `OnLerp?.Invoke(t);` on each active update.
  9. If `t < 1f` — return.
  10. If `_currentRepeat < RepeatCount`:
      - `_currentRepeat++; _time = 0f; _lastStepIndex = -1;`
      - if `StepsCount > 0`, `_nextStepTime = 0f;`
      - (one repeat per `Update`; `OnStart` is not called again and `Delay` is not applied again).
  11. Otherwise `IsComplete = true;` (the controller may remove the unit and call `OnEnd`/`OnChain` in the same frame).

#### Behavior notes
- Zero duration is clamped to `0.0001f`: the tween completes on its first active update; in smooth mode `OnLerp` is called with `t = 1`, in stepped mode all steps `0..StepsCount` may fire in one frame (repeats are still processed one per frame).
- `Delay` accumulates using the same `dt` as progress; if a frame overshoots `Delay`, the overshoot is not carried into progress (`_time` starts at `0` and receives the full `dt` of that frame).
- After `Break()` the unit is not immediately removed; `OnEnd`/`OnChain` are skipped only once the controller processes the broken unit.
- After resuming from local/global pause, timing continues from the saved state; pause time is not compensated.
- Re-calling `Start()` on a running unit resets self-pause, delay, progress, repeats and steps, but the unit stays in the same list slot (slot position can change only on later removals/additions).
- If `MonoTweenController` is disabled (`enabled == false`), `StartSingle`/`Add` silently does not add the unit, yet `Start()` has already set `IsStarted = true`; a subsequent `Start()` treats it as running and does not add it — enable the controller or call `StartSingle` explicitly.
- `StepsCount` and `Duration` can be changed before a new run (`Reset()` + `Start()`/`StartSingle()`); changing them mid-run gives inconsistent steps because `_stepDuration` is computed only at start.

---

### `MonoTweenController`
Declaration: `[DefaultExecutionOrder(-10)] public class MonoTweenController : Controller`.

#### Static access
- `public static MonoTweenController Instance { get; }` — returns `_instance` (not lazy, does not create an object and does not log an error). `_instance` is assigned in `COnRegister()` after successful registration with `ControllersHub`; it is not cleared in `OnDisable`/destroy (a destroyed Unity object compares equal to `null`).
- `public static bool HasInstance => _instance != null;`
- If no active `MonoTweenController` exists in the scene, `MonoTweenController.Instance` returns `null` and `MonoTweenUnit.Start()` throws `NullReferenceException` in `StartSingle`.

#### Fields and properties
- `public bool IsPaused { get; set; }` — overwritten on every `UpdateLogic()` with `PauseController.IsPaused` (static property; `PauseController` does not have to be present in the scene).
- `public int ActiveTweensCount => _activeCount;` — number of active tweens (active list prefix).
- `public int TweensListCount => _tweens.Count;` — internal list size (may exceed active count due to pooling/tail).
- `public bool PerformMeasurements = false;` — enables update-time measurement via `TimeTracker`.
- `public bool SkipWhileEditor = true;` — editor behavior (see below).
- `public double UpdateTimeMS => _updateTimeMS;` — last measured update time in milliseconds.
- `public string UpdateTimeString => _updateTimeString;` — last formatted `TimeTracker` measurement string.
- Private: `_tweens` (`List<MonoTweenUnit>`), `_activeCount`, `_updateTimeMS`, `_updateTimeString`.

#### Overridden `Controller` hooks
- `protected override void COnRegister()` — `base.COnRegister(); _instance = this;`
- `public override void COnSceneUnloading(Scene scene)` — `base.COnSceneUnloading(scene); BreakAll();`
- `protected override void COnDisable()` — `base.COnDisable(); BreakAll();`
- `public override void CSharedUpdate(bool isGuiCall = false)`:
  - `base.CSharedUpdate();` (no argument passed)
  - inside `#if UNITY_EDITOR`:
    - `if (Application.isPlaying && SkipWhileEditor && isGuiCall) return;`
    - `if (!Application.isPlaying && SkipWhileEditor) return;`
  - `UpdateLogic();`
  - Behavior: in a build (outside the editor) `UpdateLogic` runs on every hub `CSharedUpdate` call. In the editor with `SkipWhileEditor == true`: Play Mode normal calls work, but `SceneView.duringSceneGui` calls (`isGuiCall == true`) are skipped; in Edit Mode there are no updates at all. With `SkipWhileEditor == false`: updates run in Edit Mode too (if the controller has `ExecuteInEditor == true`) and in Play Mode including `isGuiCall == true` calls (so extra updates may occur from Scene View redraws).

#### `UpdateLogic()` and tween storage
- At the start: `IsPaused = PauseController.IsPaused;`.
- If `PerformMeasurements`: `TimeTracker.Start("MonoTweenController");`.
- Loop `for (int i = _activeCount - 1; i >= 0; i--)`:
  - `var tween = _tweens[i];`
  - `tween.Update(Time.deltaTime, Time.unscaledDeltaTime, IsPaused);`
  - if `tween.IsComplete`:
    - `int lastIndex = _activeCount - 1;`
    - if `i != lastIndex` — `_tweens[i] = _tweens[lastIndex];` (moves the last active element into the finished slot);
    - `_tweens[lastIndex] = null; _activeCount--;`
    - if `tween.IsBroken` — `continue;` (no `OnEnd`/`OnChain`);
    - otherwise `tween.OnEnd?.Invoke();` then `tween.OnChain?.Invoke();`
- If `PerformMeasurements`: `(double, string) measureResult = TimeTracker.Finish("MonoTweenController", false); _updateTimeMS = measureResult.Item1; _updateTimeString = measureResult.Item2;` — measurement covers the whole update loop including `OnEnd`/`OnChain`; `Finish` logging is disabled (`showLogs = false`).
- `private void Add(MonoTweenUnit tween)`:
  - if `!enabled` — return (the tween is not added);
  - if `_activeCount < _tweens.Count` — reuses slot `_tweens[_activeCount] = tween;`, else `_tweens.Add(tween);`;
  - `_activeCount++`.
- `private void UpdateLogic()` and `private void Add(MonoTweenUnit tween)` are private.

#### Public control methods
- `public void BreakAll()`:
  - `TryToShowLog("MonoTween Break All", LogType.Log, false);` (logged only when the controller's `ShowLogs` is enabled);
  - `_tweens.Clear(); _activeCount = 0;`
  - Does not call `OnEnd`/`OnChain`, does not mark units `IsBroken`/`IsComplete` and does not reset them. After `BreakAll()` a previously active unit with `IsStarted == true && !IsComplete` remains `IsRunning == true`, so its next `Start()` will not add it back (see `Start()` notes).
- `public void StartSingle(MonoTweenUnit unit)` — `Add(unit);` (no `Reset`, no duplicate check; `OnStart` fires according to `Update` logic).
- `public void BreakSingle(MonoTweenUnit unit)` — `unit.Break();`
- `public void StartChain(int repeatCount, params MonoTweenUnit[] tweens)`:
  - if `tweens.Length == 0` — return;
  - `StopChain(tweens);` (marks all passed units broken);
  - `tweens[0].ChainIndex = 0;`
  - for each `i`:
    - if `i < tweens.Length - 1`: `tweens[i].OnChain = () => tweens[i + 1].Start();`
    - else: `tweens[i].OnChain = () => { tweens[0].ChainIndex++; if (repeatCount < 0 || tweens[0].ChainIndex < repeatCount) tweens[0].Start(); };`
  - `tweens[0].Start();`
  - `repeatCount` semantics: the first pass always runs (`ChainIndex = 0`); after the last unit finishes, `ChainIndex` increments and the chain restarts while `repeatCount < 0` (infinite) or `ChainIndex < repeatCount`. Therefore for `repeatCount >= 0` the number of full passes is `repeatCount` when `repeatCount >= 1`, and `1` when `repeatCount <= 1` (`0` and `1` both mean one pass); `repeatCount < 0` is an infinite loop.
  - The initial `tweens[0].Start()` calls `Reset()`, clearing `_isBroken` on the first unit; other units are reset when their `Start()` is called from `OnChain`.
- `public void StopChain(params MonoTweenUnit[] tweens)` — returns if empty; otherwise `tweens[i].Break()` for all (no immediate removal from the controller; a `null` element throws `NullReferenceException`).
- `public void PauseChain(bool pause, params MonoTweenUnit[] tweens)` — returns if empty; otherwise calls `SelfPauseON()` when `pause == true` and `SelfPauseOFF()` when `false` for each unit.
- `public static MonoTweenUnit GetBlankWaitFor(float waitTime, System.Action callback, bool applyGlobalPause = false)` — creates and returns `new MonoTweenUnit(0f, waitTime, null, null, callback, applyGlobalPause)`: delay 0, duration `waitTime` (clamped to at least `0.0001f`), `OnStart`/`OnLerp` = `null`, `OnEnd = callback`, `OnChain = null`, `RepeatCount = 0`, `StepsCount = 0`, `UseUnscaledTime = false`. It does not start the tween — call `Start()`/`StartSingle()`.

#### Measurements via `TimeTracker`
With `PerformMeasurements == true`, `UpdateLogic` does:
- `TimeTracker.Start("MonoTweenController")` before the loop;
- `TimeTracker.Finish("MonoTweenController", false)` after the loop, storing `(double ms, string message)` into `UpdateTimeMS`/`UpdateTimeString`.
`TimeTracker` uses `Stopwatch`, so measurements reflect real execution time and ignore `Time.timeScale`. The inspector displays the values when `PerformMeasurements` is enabled.

#### Editor inspector `MonoTweenControllerEditor`
`[CustomEditor(typeof(MonoTweenController), true)]`, tabs `"Mono Tween Settings"` and `"Controller Settings"`:
- `OnInspectorGUI()`: `serializedObject.Update(); SetDefaultParameters();` (`SetDefaultParameters` forces `targetScript.UniqueTag = ""`), then the toolbar and `serializedObject.ApplyModifiedProperties()`.
- `Mono Tween Settings` tab → `DrawTweenSettings()`:
  - `DrawFields()`: text areas `"Paused: " + targetScript.IsPaused`, `"Active Tweens: " + targetScript.ActiveTweensCount`, `"Tweens pool: " + targetScript.TweensListCount`; `PropertyField` for `PerformMeasurements`, `SkipWhileEditor`.
  - `TryDrawMeasurementsInfo()`: if `PerformMeasurements`, shows `"Measurements"`, `"Update time: " + UpdateTimeString`, `"Update ms: " + UpdateTimeMS`.
- `Controller Settings` tab → `DrawControllerSettings()`: `PropertyField` for `ExecuteInEditor`, `ExecuteOrder`, `ShowLogs`, `ShowCLogs`. Other `Controller` fields (`UniqueTag`, `PersistsAtScenes`) are not drawn here; `UniqueTag` is reset on every inspector redraw.

---

### Pause: global vs. local
- Global: `PauseController.IsPaused` (static flag; `PauseController.PauseON()/PauseOFF()/SwitchPause()` work only in Play Mode). Each `UpdateLogic` copies it into `IsPaused`. If a unit has `ApplyGlobalPause == true` and global pause is active, `MonoTweenUnit.Update` returns before accumulating time (delay and progress freeze). With `applyGlobalPause: false` the unit ignores global pause.
- Local: `SelfPauseON()` / `SelfPauseOFF()` on a specific unit (freezes only that unit, both during delay and progress). Bulk: `MonoTweenController.PauseChain(bool pause, params MonoTweenUnit[])`.
- If no `PauseController` exists in the scene, `PauseController.IsPaused` stays `false` (static flag) and global pause has no effect.
- If global pause is enabled mid-tween, the current time/progress is preserved; after resuming it continues from the same point (pause time is not compensated).

---

### Execution order and `ControllersHub` integration
- `MonoTweenController` has `[DefaultExecutionOrder(-10)]` and inherits `Controller` (`[ExecuteInEditMode]`); it registers with `ControllersHub` in `Awake`/`OnEnable` (depending on `ExecuteInEditor` and mode).
- `ControllersHub` calls `CSharedUpdate` on registered controllers every frame (and in the editor from `SceneView.duringSceneGui` with `isGuiCall = true`). `MonoTweenController` is the one that actually advances tweens in `CSharedUpdate`.
- On scene unload the hub calls `COnSceneUnloading` → `BreakAll()`; on controller disable (`OnDisable`, after unregistering) `Controller` calls `COnDisable` → `BreakAll()` (unless filtered out by `ExecuteInEditor` in Edit Mode).
- The controller's `IsPaused` is updated only in `UpdateLogic`, so before the first update after registration it may hold a stale/default `false`.

---

### Examples in `Examples~`
All examples live under `Examples~/Spacats Utils Examples`; the links below point to real files.

- `MonoTweenExamples.unity` — [Scenes/MonoTweenExamples.unity](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scenes/MonoTweenExamples.unity). Scene objects include `ChainExample`, `ChainExampleIgnorePause`, `StepExample`, `PauseSwitch`, `Particles`/`Trail`/`CubeWithTrailAndParticles`, `Logo`, plus `ControllersHub`, `MonoTweenController`, `PauseController`, `GUIPermanentMessage`, `GUIFps`, `ScreenShotCapture`. Demonstrates chains, ignoring global pause, stepped tween and GUI utilities integration.
  - [TweenChainExample.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenChainExample.cs) — creates 4 `MonoTweenUnit`s moving through `LocalPositions` in `Awake`; `StartTweens()` (`StartChain(-1, ...)` infinite chain), `SwitchPauseTweens()` (`PauseChain(_paused, ...)`), `StopTweens()` (`StopChain(...)`). The inspector [Editor/TweenChainExampleEditor.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/Editor/TweenChainExampleEditor.cs) adds buttons `Start Chain`, `Switch self pause`, `Stop Chain`.
  - [TweenChainExampleIgnorePause.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenChainExampleIgnorePause.cs) — 4 units with `applyGlobalPause: false`; `Awake` calls `StartChain(ChainRepeatCount, ...)` (default `ChainRepeatCount = 3` — 3 passes), tracks `CurrentTweenPlayingIndex`/`CurrentChainIndex` via `OnStart` and `ChainIndex`.
  - [TweenStepExample.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenStepExample.cs) — stepped tween (`Steps` in `[1..20]`, default 4); `StartLoop()` updates `StepsCount`/`Duration`, calls `Reset()` and `StartSingle(_stepTween)`; `OnEnd` loops via `StartLoop()`.
- `MonoTweenMeasurements.unity` — [Scenes/MonoTweenMeasurements.unity](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scenes/MonoTweenMeasurements.unity). Contains `MonoTweenMeasureTest` plus `ControllersHub`, `MonoTweenController`, `PauseController`, `GUIFps`, `GUILogViewer`, `GUIPermanentMessage`, `Logo`, `Camera`.
  - [MonoTweenMeasureTest.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/MonoTweenMeasureTest.cs) — `GUIButtons` subclass; fields `TweensCount = 100`, `LogStartEndTweens`, `LogProgressTweens`, `MinDuration = 0.5f`, `MaxDuration = 2f`; button 0 toggles the log, 1 creates `TweensCount` tweens of random duration and starts them via `_cMonoTween.StartSingle(tween)` (timed with `TimeTracker`), 2 calls `SceneLoaderHelper.LoadScene("MonoTweenExamples")`; `Update` writes `Count: <ActiveTweensCount>; ms: <UpdateTimeMS>` to `GUIPermanentMessage`. Requires `PerformMeasurements` enabled on `MonoTweenController`.
- `IterationsTest` (linked to `TimeTracker` measurements, not to tweens directly): [Scenes/IterationTest.unity](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/IterationTest.unity), [IterationTestGUI.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/IterationTestGUI.cs) (`GUIButtons` subclass, `Iterations = 1_000_000`, `Application.targetFrameRate = 60`, buttons for recreating and benchmarking `for`/`foreach` over `EmptyClass`/`EmptyMonoBehClass` with `TimeTracker`, toggling `GUILogViewer`), [IterationTestGUI2.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/IterationTestGUI2.cs) (`Transform` access benchmarks), [EmptyClass.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/EmptyClass.cs), [EmptyMonoBehClass.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/EmptyMonoBehClass.cs).

---

### Limitations and pitfalls
- There is no automatic/lazy creation of `MonoTweenController.Instance`; without a controller in the scene, `MonoTweenUnit.Start()` throws `NullReferenceException`.
- `Break()`/`StopChain()` do not remove the tween from the list immediately; until the next `UpdateLogic` (which requires an active controller) the unit remains in the list, and `OnEnd`/`OnChain` are skipped only after the broken unit is processed.
- `BreakAll()` clears the controller storage but not unit state; re-calling `Start()` on a previously active unit will not add it back because `IsRunning == true` (use `StartSingle` or ensure the unit is completed/processed so `_preStarted` becomes `false`).
- `StartSingle` neither resets the unit nor prevents adding the same instance twice; prefer `Start()`.
- `Start()` on an already running unit restarts its timers without `StartSingle`; on a completed/broken unit (after the controller processed it) it re-adds to the controller.
- `StartChain` first calls `StopChain` on the passed units, so already-running passed tweens are broken; the controller keeps one `Instance` (the last registered one), so multiple controllers with different `UniqueTag` are not supported as independent pools.
- `repeatCount` in `StartChain`: `< 0` — infinite; `0` and `1` — one pass; `N >= 2` — N passes.
- `SkipWhileEditor` only has effect in the editor (`#if UNITY_EDITOR`); with `false`, multiple updates per frame are possible because of `SceneView.duringSceneGui`.
- In stepped mode `OnLerp` is called `StepsCount + 1` times per pass (including progress `0` and `1`), not `StepsCount`.
- With `PerformMeasurements == true`, every frame restarts the `TimeTracker` timer tagged `"MonoTweenController"`; an exception inside a callback leaves the measurement unfinished.
- `MonoTweenControllerEditor` resets `UniqueTag` to `""` on every inspector redraw, so editing it in the inspector has no lasting effect.
