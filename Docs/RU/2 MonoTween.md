### Что такое MonoTween
`MonoTween` — лёгкая система твинов без корутин и внешних библиотек (пространство имён `Spacats.Utils`). Состав:
- `MonoTweenUnit` (`Scripts/MonoTween/MonoTweenUnit.cs`) — данные и логика одного твина: задержка, длительность, шаги, повторы, локальная пауза, колбэки.
- `MonoTweenController` (`Scripts/MonoTween/MonoTweenController.cs`) — контроллер (`Controller`), обновляющий активные твины через `ControllersHub`; хранит пул, поддерживает цепочки, глобальную паузу и измерения.
- Редакторский инспектор — `MonoTweenControllerEditor` (`Scripts/MonoTween/Editor/MonoTweenControllerEditor.cs`).
- Инфраструктура — `Controller` и `ControllersHub` (см. `Docs/RU/1 Singleton, Controller, ControllersHub.md`).

---

### `MonoTweenUnit`
Объявление: `[Serializable] public class MonoTweenUnit`.

#### Конструктор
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
Значения по умолчанию и клэмпы в конструкторе:
- `Delay = Mathf.Max(0f, delay);`
- `Duration = Mathf.Max(0.0001f, duration);` (нулевая/отрицательная длительность становится `0.0001f`)
- `RepeatCount = Mathf.Max(0, repeatCount);`
- `StepsCount = Mathf.Max(0, stepsCount);`
- `ApplyGlobalPause = applyGlobalPause;` (по умолчанию `true`)
- `UseUnscaledTime = useUnscaledTime;` (по умолчанию `false`)
- `OnStart = onStart; OnLerp = onLerp; OnEnd = onEnd;`
- `ChainIndex` = 0, `UnitID = ""`, `OnChain = null`.

#### Свойства и поля
- `public bool IsBroken => _isBroken`
- `public bool IsStarted => _preStarted` — true после вызова `Start()`; сбрасывается в `false`, когда `Update` обрабатывает завершённый/сломанный твин. Это не то же самое, что «таймер уже стартовал после Delay».
- `public bool IsRunning => IsStarted && !IsComplete`
- `public bool ApplyGlobalPause { get; set; }` — учитывать ли глобальную паузу (`PauseController.IsPaused`).
- `public bool UseUnscaledTime { get; set; }` — использовать `Time.unscaledDeltaTime` вместо `Time.deltaTime`.
- `public bool IsComplete { get; private set; }` — устанавливается контроллером/юнитом при завершении (или при обработке сломанного).
- `public float Delay { get; set; }` — задержка перед стартом (сек).
- `public float Duration { get; set; }` — длительность (сек).
- `public int RepeatCount { get; set; }` — число повторов после первого прохождения (итого `RepeatCount + 1` проходов).
- `public int StepsCount { get; set; }` — если > 0, включает пошаговый режим.
- `public int ChainIndex;` — публичное поле-счётчик проходов цепочки; инкрементируется в `OnChain` последнего звена в `StartChain`.
- `public string UnitID = "";` — произвольная строковая метка (в логике контроллера не используется).
- `public Action OnStart { get; set; }` — вызывается один раз при фактическом старте (после `Delay`).
- `public Action<float> OnLerp { get; set; }` — прогресс: `t` в `[0..1]` в обычном режиме; `stepProgress = stepIndex / StepsCount` в пошаговом.
- `public Action OnEnd { get; set; }` — вызывается контроллером после завершения, если твин не был «сломан».
- `public Action OnChain { get; set; }` — вызывается контроллером сразу после `OnEnd` (используется цепочками; пользователь может назначить свой).

#### Методы
- `public void Start()`:
  - `bool alreadyRunning = IsRunning;`
  - `Reset();`
  - `_preStarted = true;`
  - если `!alreadyRunning` — `MonoTweenController.Instance.StartSingle(this);`
  - Следствия: если твин уже был в активном состоянии (`IsRunning == true`), повторный `Start()` сбрасывает его таймеры/повторы/шаги, но **не** добавляет его заново в контроллер (он уже в списке). Если `MonoTweenController.Instance` равен `null`, будет `NullReferenceException` — контроллер должен существовать в сцене.
- `public void Break()` — только ставит `_isBroken = true`. Твин всё ещё остаётся в списке контроллера до ближайшего `UpdateLogic`; при обработке `Update` помечает `IsComplete = true` и сбрасывает `_preStarted`, после чего контроллер удаляет его без вызова `OnEnd` и `OnChain`.
- `public void Reset()`:
  - `IsComplete = false; _isBroken = false; _started = false; _selfPaused = false; _delayTimer = 0f; _currentRepeat = 0; _time = 0f; _lastStepIndex = -1; _nextStepTime = 0f;`
  - Не сбрасывает `_preStarted`, `Delay`, `Duration`, `RepeatCount`, `StepsCount`, `ApplyGlobalPause`, `UseUnscaledTime`, колбэки, `ChainIndex`, `UnitID`.
- `public void SelfPauseON()` — `_selfPaused = true;`
- `public void SelfPauseOFF()` — `_selfPaused = false;`
- `public void Update(float deltaTime, float unscaledDeltaTime, bool isGlobalPaused)` — вызывается `MonoTweenController.UpdateLogic`:
  1. Если `IsComplete || _isBroken`: `IsComplete = true; _preStarted = false; return;` (сломанный твин здесь получает `IsComplete = true`).
  2. Если `ApplyGlobalPause && isGlobalPaused` — return (ни задержка, ни прогресс не накапливаются).
  3. Если `_selfPaused` — return.
  4. `float dt = UseUnscaledTime ? unscaledDeltaTime : deltaTime;`
  5. Если ещё не стартовал (`!_started`):
     - `_delayTimer += dt;`
     - если `_delayTimer < Delay` — return;
     - `_started = true; _time = 0f; _lastStepIndex = -1;`
     - если `StepsCount > 0`: `_stepDuration = Duration / StepsCount; _nextStepTime = 0f;`
     - `OnStart?.Invoke();`
     - управление продолжается в этом же вызове (начисляется `dt` и этого кадра).
  6. `_time += dt; float t = Mathf.Clamp01(_time / Duration);`
  7. Если `StepsCount > 0`:
     - `while (_time >= _nextStepTime && _lastStepIndex < StepsCount) { _lastStepIndex++; OnLerp?.Invoke(Mathf.Clamp01((float)_lastStepIndex / StepsCount)); _nextStepTime += _stepDuration; }`
     - То есть за один проход `OnLerp` вызывается `StepsCount + 1` раз со значениями `k / StepsCount` для `k = 0..StepsCount` (включая `0` на первом обновлении и `1` по достижении длительности); несколько шагов могут сработать в одном кадре при большом `dt`.
  8. Иначе (обычный режим): `OnLerp?.Invoke(t);` каждый активный апдейт.
  9. Если `t < 1f` — return.
  10. Если `_currentRepeat < RepeatCount`:
      - `_currentRepeat++; _time = 0f; _lastStepIndex = -1;`
      - если `StepsCount > 0`, `_nextStepTime = 0f;`
      - (один повтор обрабатывается за один `Update`; `OnStart` при повторе не вызывается, задержка повторно не применяется).
  11. Иначе `IsComplete = true;` (при необходимости контроллер в этом же кадре удалит твин и вызовет `OnEnd`/`OnChain`).

#### Особенности поведения
- Нулевая длительность клэмпится к `0.0001f`: фактически твин завершается на первом же активном обновлении; в обычном режиме `OnLerp` вызывается с `t = 1`, в пошаговом — могут сработать все шаги `0..StepsCount` за один кадр (и повторы будут обрабатываться по одному за кадр).
- `Delay` копится в том же `dt`, что и прогресс; при рывке кадра перешагивание `Delay` не переносится в прогресс (таймер стартует с `_time = 0` и получает полный `dt` этого кадра).
- После `Break()` твин не исчезает из списка мгновенно; `OnEnd`/`OnChain` не вызываются, если контроллер обработал сломанный твин.
- После снятия локальной/глобальной паузы таймер продолжает с сохранённого значения; время паузы не учитывается.
- При повторном `Start()` у активного твина (`IsRunning`) сбрасываются локальная пауза, задержка, прогресс, повторы и шаги, но твин остаётся в той же позиции списка контроллера (может смениться лишь при последующих удалениях/добавлениях).
- Если `MonoTweenController` отключён (`enabled == false`), `StartSingle`/`Add` молча не добавляет твин, но `Start()` уже выставил `IsStarted = true`; последующий `Start()` сочтёт его запущенным и не добавит — управляйте контроллером явно (или используйте `StartSingle`).
- `StepsCount` и `Duration` можно менять перед новым запуском (`Reset()` + `Start()`/`StartSingle()`); изменение посреди активного прохода даст несогласованные шаги, так как `_stepDuration` вычисляется только в момент старта.

---

### `MonoTweenController`
Объявление: `[DefaultExecutionOrder(-10)] public class MonoTweenController : Controller`.

#### Статический доступ
- `public static MonoTweenController Instance { get; }` — возвращает `_instance` (не ленивый, без создания и без лог-ошибки). `_instance` присваивается в `COnRegister()` после успешной регистрации контроллера в `ControllersHub`; не очищается при `OnDisable`/уничтожении (при уничтоженном Unity-объекте сравнение с `null` даёт «нет»).
- `public static bool HasInstance => _instance != null;`
- Если в сцене нет активного `MonoTweenController`, `MonoTweenController.Instance` вернёт `null`, и `MonoTweenUnit.Start()` упадёт с `NullReferenceException` в `StartSingle`.

#### Поля и свойства
- `public bool IsPaused { get; set; }` — перезаписывается каждым `UpdateLogic()` значением `PauseController.IsPaused` (статическое свойство; `PauseController` не обязан присутствовать в сцене).
- `public int ActiveTweensCount => _activeCount;` — количество активных твинов (активная часть списка).
- `public int TweensListCount => _tweens.Count;` — размер внутреннего списка (может превышать активные из-за пула/хвоста).
- `public bool PerformMeasurements = false;` — включает замеры времени обновления через `TimeTracker`.
- `public bool SkipWhileEditor = true;` — поведение в редакторе (см. ниже).
- `public double UpdateTimeMS => _updateTimeMS;` — последний измеренный результат в миллисекундах.
- `public string UpdateTimeString => _updateTimeString;` — последняя отформатированная строка замера от `TimeTracker`.
- Приватные: `_tweens` (`List<MonoTweenUnit>`), `_activeCount`, `_updateTimeMS`, `_updateTimeString`.

#### Хуки `Controller`, переопределённые в контроллере
- `protected override void COnRegister()` — `base.COnRegister(); _instance = this;`
- `public override void COnSceneUnloading(Scene scene)` — `base.COnSceneUnloading(scene); BreakAll();`
- `protected override void COnDisable()` — `base.COnDisable(); BreakAll();`
- `public override void CSharedUpdate(bool isGuiCall = false)`:
  - `base.CSharedUpdate();` (без передачи аргумента)
  - в сборке с `UNITY_EDITOR`:
    - если `Application.isPlaying && SkipWhileEditor && isGuiCall` — return;
    - если `!Application.isPlaying && SkipWhileEditor` — return;
  - `UpdateLogic();`
  - Поведение: в билде (вне редактора) `UpdateLogic` вызывается при каждом `CSharedUpdate` от хаба. В редакторе при `SkipWhileEditor == true`: в Play Mode обычные вызовы работают, а вызовы из `SceneView.duringSceneGui` (`isGuiCall == true`) пропускаются; в Edit Mode обновления нет вообще. При `SkipWhileEditor == false`: обновления идут и в Edit Mode (если `ExecuteInEditor == true` у контроллера), и в Play Mode, включая вызовы `isGuiCall == true` (то есть возможны дополнительные обновления из отрисовки Scene View).

#### `UpdateLogic()` и хранение твинов
- В начале: `IsPaused = PauseController.IsPaused;`.
- Если `PerformMeasurements`: `TimeTracker.Start("MonoTweenController");`.
- Цикл `for (int i = _activeCount - 1; i >= 0; i--)`:
  - `var tween = _tweens[i];`
  - `tween.Update(Time.deltaTime, Time.unscaledDeltaTime, IsPaused);`
  - если `tween.IsComplete`:
    - `int lastIndex = _activeCount - 1;`
    - если `i != lastIndex` — `_tweens[i] = _tweens[lastIndex];` (перенос последнего активного на место завершённого);
    - `_tweens[lastIndex] = null; _activeCount--;`
    - если `tween.IsBroken` — `continue;` (без `OnEnd`/`OnChain`);
    - иначе `tween.OnEnd?.Invoke();` затем `tween.OnChain?.Invoke();`
- Если `PerformMeasurements`: `(double, string) measureResult = TimeTracker.Finish("MonoTweenController", false); _updateTimeMS = measureResult.Item1; _updateTimeString = measureResult.Item2;` — замер охватывает весь цикл обновления твинов, включая `OnEnd`/`OnChain`; лог `Finish` отключён (`showLogs = false`).
- `private void Add(MonoTweenUnit tween)`:
  - если `!enabled` — return (твин не добавляется);
  - если `_activeCount < _tweens.Count` — повторно используется слот `_tweens[_activeCount] = tween;`, иначе `_tweens.Add(tween);`;
  - `_activeCount++`.
- `private void UpdateLogic()`, `private void Add(MonoTweenUnit tween)` — приватные.

#### Публичные методы управления
- `public void BreakAll()`:
  - `TryToShowLog("MonoTween Break All", LogType.Log, false);` (лог только при `ShowLogs` контроллера);
  - `_tweens.Clear(); _activeCount = 0;`
  - Не вызывает `OnEnd`/`OnChain`, не помечает юниты `IsBroken`/`IsComplete` и не сбрасывает их. После `BreakAll()` ранее активный юнит с `IsStarted == true && !IsComplete` остаётся `IsRunning == true`, поэтому его повторный `Start()` не добавит юнит обратно (см. особенности `Start()`).
- `public void StartSingle(MonoTweenUnit unit)` — `Add(unit);` (без `Reset` и без проверки дубликата; `OnStart` сработает по логике `Update`).
- `public void BreakSingle(MonoTweenUnit unit)` — `unit.Break();`
- `public void StartChain(int repeatCount, params MonoTweenUnit[] tweens)`:
  - если `tweens.Length == 0` — return;
  - `StopChain(tweens);` (помечает все переданные юниты сломанными);
  - `tweens[0].ChainIndex = 0;`
  - для каждого `i`:
    - если `i < tweens.Length - 1`: `tweens[i].OnChain = () => tweens[i + 1].Start();`
    - иначе: `tweens[i].OnChain = () => { tweens[0].ChainIndex++; if (repeatCount < 0 || tweens[0].ChainIndex < repeatCount) tweens[0].Start(); };`
  - `tweens[0].Start();`
  - Семантика `repeatCount`: первый проход запускается всегда (`ChainIndex = 0`); после завершения последнего звена `ChainIndex` увеличивается и цепочка повторяется, пока `repeatCount < 0` (бесконечно) или `ChainIndex < repeatCount`. Итого для `repeatCount >= 0` число полных проходов равно `repeatCount` при `repeatCount >= 1` и `1` при `repeatCount <= 1` (значения `0` и `1` дают один проход); `repeatCount < 0` — бесконечный цикл.
  - Первый `tweens[0].Start()` вызывает `Reset()`, сбрасывая `_isBroken` у первого звена; остальные звенья сбрасываются при их `Start()` из `OnChain`.
- `public void StopChain(params MonoTweenUnit[] tweens)` — если массив пуст — return; иначе `tweens[i].Break()` для всех (без немедленного удаления из контроллера; `null`-элемент приведёт к `NullReferenceException`).
- `public void PauseChain(bool pause, params MonoTweenUnit[] tweens)` — если массив пуст — return; иначе `SelfPauseON()` при `pause == true`, и `SelfPauseOFF()` при `false` для каждого.
- `public static MonoTweenUnit GetBlankWaitFor(float waitTime, System.Action callback, bool applyGlobalPause = false)` — создаёт и возвращает `new MonoTweenUnit(0f, waitTime, null, null, callback, applyGlobalPause)`: задержка 0, длительность `waitTime` (клэмпится к `0.0001f`), `OnStart`/`OnLerp` = `null`, `OnEnd = callback`, `OnChain = null`, `RepeatCount = 0`, `StepsCount = 0`, `UseUnscaledTime = false`. Сам твин не запускает — нужно вызвать `Start()`/`StartSingle()`.

#### Измерения `TimeTracker`
`PerformMeasurements == true` включает в `UpdateLogic`:
- `TimeTracker.Start("MonoTweenController")` перед циклом;
- `TimeTracker.Finish("MonoTweenController", false)` после цикла, результат `(double ms, string message)` пишется в `UpdateTimeMS` и `UpdateTimeString`.
`TimeTracker` использует `Stopwatch`, поэтому измерения — реальное время выполнения кода, не зависящее от `Time.timeScale`. Инспектор показывает значения при включённом `PerformMeasurements`.

#### Редакторский инспектор `MonoTweenControllerEditor`
`[CustomEditor(typeof(MonoTweenController), true)]`, вкладки `"Mono Tween Settings"` и `"Controller Settings"`:
- `OnInspectorGUI()`: `serializedObject.Update(); SetDefaultParameters();` (`SetDefaultParameters` принудительно выставляет `targetScript.UniqueTag = ""`), затем панель вкладок и `serializedObject.ApplyModifiedProperties()`.
- Вкладка `Mono Tween Settings` → `DrawTweenSettings()`:
  - `DrawFields()`: текстовые поля `"Paused: " + targetScript.IsPaused`, `"Active Tweens: " + targetScript.ActiveTweensCount`, `"Tweens pool: " + targetScript.TweensListCount`; `PropertyField` для `PerformMeasurements`, `SkipWhileEditor`.
  - `TryDrawMeasurementsInfo()`: если `PerformMeasurements`, выводит `"Measurements"`, `"Update time: " + UpdateTimeString`, `"Update ms: " + UpdateTimeMS`.
- Вкладка `Controller Settings` → `DrawControllerSettings()`: `PropertyField` для `ExecuteInEditor`, `ExecuteOrder`, `ShowLogs`, `ShowCLogs`. Остальные поля `Controller` (`UniqueTag`, `ShowSLogs` не относится, `PersistsAtScenes`) здесь не рисуются; `UniqueTag` сбрасывается при каждой перерисовке инспектора.

---

### Пауза: глобальная и локальная
- Глобальная: `PauseController.IsPaused` (статический флаг; `PauseController.PauseON()/PauseOFF()/SwitchPause()` работают только в Play Mode). Каждый `UpdateLogic` копирует его в `IsPaused`. Если у юнита `ApplyGlobalPause == true` и глобальная пауза активна — `MonoTweenUnit.Update` выходит до накопления времени (задержка/прогресс стоят). При `applyGlobalPause: false` юнит игнорирует глобальную паузу.
- Локальная: `SelfPauseON()` / `SelfPauseOFF()` на конкретном юните (замораживает только его; действует и на стадии задержки, и на прогресс). Массово — `MonoTweenController.PauseChain(bool pause, params MonoTweenUnit[])`.
- Если в сцене нет `PauseController`, `PauseController.IsPaused` остаётся `false` (статический флаг), глобальная пауза не действует.
- Если глобальная пауза включается на середине твина, текущее время/прогресс сохраняются; после снятия обновление продолжается с того же места (без компенсации времени паузы).

---

### Порядок исполнения и интеграция с `ControllersHub`
- `MonoTweenController` имеет `[DefaultExecutionOrder(-10)]` и наследует `Controller` (`[ExecuteInEditMode]`); регистрируется в `ControllersHub` в `Awake`/`OnEnable` (в зависимости от `ExecuteInEditor` и режима).
- `ControllersHub` каждый кадр вызывает `CSharedUpdate` у зарегистрированных контроллеров (и в редакторе из `SceneView.duringSceneGui` с `isGuiCall = true`). `MonoTweenController` — единственный, кто реально обновляет твины в `CSharedUpdate`.
- При выгрузке сцены хаб вызывает `COnSceneUnloading` → `BreakAll()`; при отключении контроллера (`OnDisable`, после разрегистрации) `Controller` вызывает `COnDisable` → `BreakAll()` (если контроллер не отфильтрован по `ExecuteInEditor` в Edit Mode).
- `IsPaused` контроллера обновляется только при `UpdateLogic`, поэтому до первого обновления после регистрации значение может быть устаревшим/по умолчанию `false`.
- В билде `#if UNITY_EDITOR`-ветка отсутствует: `SkipWhileEditor` влиять не может, обновление идёт на каждый вызов `CSharedUpdate` от хаба.

---

### Примеры из `Examples~`
Все примеры лежат в `Examples~/Spacats Utils Examples`; ссылки ниже ведут на реальные файлы.

- `MonoTweenExamples.unity` — [Scenes/MonoTweenExamples.unity](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scenes/MonoTweenExamples.unity). В сцене объекты `ChainExample`, `ChainExampleIgnorePause`, `StepExample`, `PauseSwitch`, `Particles`/`Trail`/`CubeWithTrailAndParticles`, `Logo`, а также `ControllersHub`, `MonoTweenController`, `PauseController`, `GUIPermanentMessage`, `GUIFps`, `ScreenShotCapture`. Демонстрирует цепочки, игнорирование глобальной паузы, пошаговый твин и компоновку с GUI-утилитами.
  - [TweenChainExample.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenChainExample.cs) — создаёт 4 `MonoTweenUnit` (движение по точкам `LocalPositions`) в `Awake`; методы `StartTweens()` (`StartChain(-1, ...)` — бесконечная цепочка), `SwitchPauseTweens()` (`PauseChain(_paused, ...)`), `StopTweens()` (`StopChain(...)`). Инспектор [Editor/TweenChainExampleEditor.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/Editor/TweenChainExampleEditor.cs) добавляет кнопки `Start Chain`, `Switch self pause`, `Stop Chain`.
  - [TweenChainExampleIgnorePause.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenChainExampleIgnorePause.cs) — 4 твина с `applyGlobalPause: false`; в `Awake` вызывает `StartChain(ChainRepeatCount, ...)` (по умолчанию `ChainRepeatCount = 3` — 3 прохода), отслеживает `CurrentTweenPlayingIndex`/`CurrentChainIndex` через `OnStart` и `ChainIndex`.
  - [TweenStepExample.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/TweenStepExample.cs) — пошаговый твин (`Steps` в `[1..20]`, по умолчанию 4); в `StartLoop()` обновляет `StepsCount`/`Duration`, вызывает `Reset()` и `StartSingle(_stepTween)`; `OnEnd` зацикливает через `StartLoop()`.
- `MonoTweenMeasurements.unity` — [Scenes/MonoTweenMeasurements.unity](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scenes/MonoTweenMeasurements.unity). Содержит `MonoTweenMeasureTest` + `ControllersHub`, `MonoTweenController`, `PauseController`, `GUIFps`, `GUILogViewer`, `GUIPermanentMessage`, `Logo`, `Camera`.
  - [MonoTweenMeasureTest.cs](../../Examples~/Spacats%20Utils%20Examples/MonoTween/Scripts/MonoTweenMeasureTest.cs) — наследник `GUIButtons`; поля `TweensCount = 100`, `LogStartEndTweens`, `LogProgressTweens`, `MinDuration = 0.5f`, `MaxDuration = 2f`; кнопка 0 переключает лог, 1 — создаёт `TweensCount` твинов случайной длительности и запускает через `_cMonoTween.StartSingle(tween)` (замер через `TimeTracker`), 2 — `SceneLoaderHelper.LoadScene("MonoTweenExamples")`; в `Update` выводит `Count: <ActiveTweensCount>; ms: <UpdateTimeMS>` в `GUIPermanentMessage`. Требует, чтобы у `MonoTweenController` были включены `PerformMeasurements`.
- `IterationsTest` (связан с замерами `TimeTracker`, не с твинами напрямую): [Scenes/IterationTest.unity](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/IterationTest.unity), [IterationTestGUI.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/IterationTestGUI.cs) (наследник `GUIButtons`, `Iterations = 1_000_000`, `Application.targetFrameRate = 60`, кнопки пересоздания и бенчмарков циклов `for`/`foreach` по `EmptyClass`/`EmptyMonoBehClass` с `TimeTracker`, переключение `GUILogViewer`), [IterationTestGUI2.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/IterationTestGUI2.cs) (бенчмарки доступа к `Transform`), [EmptyClass.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/EmptyClass.cs), [EmptyMonoBehClass.cs](../../Examples~/Spacats%20Utils%20Examples/IterationsTest/Scripts/EmptyMonoBehClass.cs).

---

### Ограничения и подводные камни
- Нет автоматического/ленивого создания `MonoTweenController.Instance`; без контроллера в сцене `MonoTweenUnit.Start()` бросает `NullReferenceException`.
- `Break()`/`StopChain()` не удаляют твин из списка немедленно: до ближайшего `UpdateLogic` (нужен активный контроллер) твин остаётся в списке; `OnEnd`/`OnChain` при этом не вызываются только после обработки сломанного твина.
- `BreakAll()` очищает список контроллера, но не состояния юнитов; повторный `Start()` ранее активного юнита не добавит его обратно из-за `IsRunning == true` (используйте `StartSingle` или предварительно завершите/сбросьте юнит так, чтобы `_preStarted` стал `false`).
- `StartSingle` не сбрасывает юнит и не защищает от повторного добавления одного и того же экземпляра; предпочтительнее `Start()`.
- `Start()` у уже запущенного юнита перезапускает его таймеры без `StartSingle`; у завершённого/сломанного (после обработки контроллером) — снова добавляет в контроллер.
- `StartChain` сначала вызывает `StopChain` для переданных юнитов, поэтому переданные уже запущенные твины будут сломаны; у кэшированного `MonoTweenController` один `Instance` (последний зарегистрированный), несколько контроллеров с разными `UniqueTag` не поддерживаются как независимые пулы.
- `repeatCount` в `StartChain`: `< 0` — бесконечно, `0` и `1` — один проход, `N >= 2` — N проходов.
- `SkipWhileEditor` действует только в редакторе (`#if UNITY_EDITOR`); при `false` возможны несколько обновлений за кадр из-за `SceneView.duringSceneGui`.
- В пошаговом режиме `OnLerp` вызывается `StepsCount + 1` раз за проход (включая прогресс `0` и `1`), а не `StepsCount`.
- После `PerformMeasurements == true` каждый кадр перезапускает таймер `TimeTracker` с тегом `"MonoTweenController"`; при исключении в колбэке замер останется незавершённым.
- Инспектор `MonoTweenControllerEditor` сбрасывает `UniqueTag` в `""` при каждой перерисовке; редактировать его в инспекторе бессмысленно.
