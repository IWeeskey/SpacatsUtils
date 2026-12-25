### Обзор
В этом документе описаны утилиты из `Scripts/Misc/**`, `Scripts/PauseController/**` (включая `Editor/` и `PauseDependent/`) и `Scripts/SceneController/**` (включая `Editor/`). Все классы находятся в пространстве имён `Spacats.Utils`.

---

### Misc

#### `TimeTracker` (`Scripts/Misc/TimeTracker.cs`)
- Назначение: статический микро-профайлер, измеряющий реальное время между `Start(tag)` и `Finish(tag)` через `System.Diagnostics.Stopwatch`.
- Объявление: `public static class TimeTracker`, в редакторе помечен `[InitializeOnLoad]` (статический конструктор вызывает `ClearAll()`); дополнительно есть `[RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)] private static void ClearOnRuntimeLoad()` → `ClearAll()`.
- Публичный API:
  - `public static void Start(string tag)` — если таймер с тегом уже есть, перезапускает его `Stopwatch.Restart()`; иначе создаёт `TimerData { Stopwatch = Stopwatch.StartNew(), Tag = tag }`.
  - `public static (double, string) Finish(string tag, bool showLogs = true)`:
    - если тега нет — `Debug.LogWarning($"[TimeTracker] No timer with tag '{tag}' found.")` и возврат `(0f, "0")`;
    - останавливает `Stopwatch`, считает `ms = Elapsed.TotalMilliseconds`, `fps = 1000.0 / ms`;
    - строка `"[TimeTracker] '{tag}': {ms:F3} ms Potential FPS: {fps:F1}"`;
    - при `showLogs == true` пишет её `Debug.Log`;
    - удаляет таймер из словаря и возвращает `(ms, result)`.
  - Приватный `ClearAll()` очищает словарь `_activeTimers`.
- Требования: нет требований к сцене/объекту; используется в Edit Mode и Play Mode.
- Ограничения:
  - измерения основаны на системном `Stopwatch`, а не на `Time.deltaTime` (не зависят от `timeScale` и паузы);
  - при `ms == 0` `fps` будет `Infinity` (форматируется как `Infinity`/`∞` в зависимости от культуры);
  - словарь не потокобезопасен; забытый `Finish` оставляет таймер до `ClearAll` (перезагрузка домена/вход в Play Mode);
  - строка `"0"` при отсутствии тега не является JSON/числом миллисекунд.

#### `GUIButtons` (`Scripts/Misc/GUIButtons.cs`)
- Назначение: прототипная панель IMGUI-кнопок внизу экрана; рассчитана на наследование.
- Объявление: `[ExecuteInEditMode] public class GUIButtons : MonoBehaviour`.
- Публичные поля:
  - `public bool PerformLogic = true;` — общий выключатель отрисовки/логики.
  - `public bool ExecuteInEditor = true;` — разрешить работу в Edit Mode.
  - Свойство `public int ButtonCount { get; set; }` — get возвращает `_buttonCount`; set реализован как `_buttonCount = Mathf.Max(1, 20);` (то есть всегда устанавливает `20`, игнорируя присвоенное значение — особенность кода).
- Приватные/сериализованные настройки:
  - `[Range(1, 20)] [SerializeField] private int _buttonCount = 3;`
  - `[Range(0f, 1f)] [SerializeField] private float _buttonHeightPercent = 0.08f;`
  - `[Range(0f, 1f)] [SerializeField] private float _buttonBottomPercent = 1f;`
  - `[Range(1, 10)] [SerializeField] private float _buttonSpacing = 5f;`
  - `[Range(0f, 1f)] [SerializeField] private float _fontScale = 0.4f;`
- Защищённые методы для переопределения:
  - `protected virtual void OnButtonClick(int index)` — по умолчанию `Debug.Log($"Button {index + 1} pressed")`.
  - `protected virtual string GetButtonLabel(int index)` — по умолчанию `$"Button {index + 1}"`.
- Поведение `OnGUI()`:
  - выходит, если `!PerformLogic`; если `!Application.isPlaying && !ExecuteInEditor`; если `_buttonCount <= 0`;
  - `buttonHeight = Screen.height * _buttonHeightPercent`;
  - `totalSpacing = _buttonSpacing * (_buttonCount + 1)`;
  - `buttonWidth = (Screen.width - totalSpacing) / _buttonCount`;
  - `y = Screen.height * _buttonBottomPercent - buttonHeight - _buttonSpacing`;
  - выставляет `GUI.skin.button.fontSize = Mathf.RoundToInt(buttonHeight * _fontScale)` (глобально меняет скин кнопок);
  - рисует `_buttonCount` кнопок в ряд: `x = _buttonSpacing + i * (buttonWidth + _buttonSpacing)`; при нажатии вызывает `OnButtonClick(i)`.
- Требования: объект в сцене (или в префабе), иначе IMGUI не рисуется; работает без зависимостей от `ControllersHub`.
- Поведение в Edit и Play Mode: в Edit Mode только если `ExecuteInEditor == true` (и `PerformLogic == true`); в Play Mode — всегда при `PerformLogic`.
- Ограничения: при малой ширине `buttonWidth` может стать отрицательной; изменение `GUI.skin.button` глобально; `ButtonCount`-сеттер ошибочно всегда ставит 20; кнопки не масштабируются по DPI иначе как через `_fontScale`.

#### `GUIFps` (`Scripts/Misc/GUIFps.cs`)
- Назначение: IMGUI-оверлей FPS и телеметрии (устройство GPU/CPU, память, тайминги кадров).
- Объявление: `[DefaultExecutionOrder(-10)] public class GUIFps : Controller` (наследует поля/хуки `Controller` и регистрируется в `ControllersHub`).
- Публичные поля:
  - `[Range(0f, 1f)] public float PosX = 0.01f;`
  - `[Range(0f, 1f)] public float PosY = 0.01f;`
  - `[Range(0f, 0.05f)] public float FontSize = 0.025f;`
  - `public Color FontColor = Color.gray;`
  - `public Font MonoFont;`
  - `public bool LogicEnabled = true;`
  - `public bool ShowExtra = true;`
- Ключевой метод:
  - `public override void CSharedUpdate(bool isGuiCall = false)`: вызывает `base.CSharedUpdate()`; если `isGuiCall == true` — выходит; иначе `DoLogic()`.
- Внутренняя логика `DoLogic()` (private):
  - выходит, если `!ExecuteInEditor && !Application.isPlaying` или `!LogicEnabled`;
  - `_deltaTime = Time.unscaledDeltaTime`;
  - `FrameTimingManager.CaptureFrameTimings()`; если `GetLatestTimings(1, _frameTimings) > 0` и `cpuMainThreadFrameTime > 0`: сохраняет `_cpuMainMs = cpuMainThreadFrameTime`, `_cpuRenderMs = cpuRenderThreadFrameTime`, `_gpuMs = gpuFrameTime`, `_timingReady = true`;
  - память: сначала `TryGetMemoryNative` через P/Invoke `psapi.dll` (`GetProcessMemoryInfo`), при неудаче — `Process.GetCurrentProcess().WorkingSet64` (обёрнуто в try/catch), при исключении — `UnityEngine.Profiling.Profiler.GetTotalAllocatedMemoryLong()`.
- `OnGUI()`:
  - выходит, если `!ExecuteInEditor && !Application.isPlaying` или `!LogicEnabled`;
  - вычисляет `mainFontSize = Mathf.RoundToInt(screenWidth * FontSize)`, `smallFontSize = Mathf.RoundToInt(mainFontSize * 0.6f)`;
  - шрифт: `MonoFont`, иначе динамический OS-шрифт из списка кандидатов `Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace` (`Font.CreateDynamicFontFromOSFont(name, 16)`); кэширует GUI-стили при смене разрешения/размера шрифта;
  - `fps = _deltaTime > 0f ? 1f / _deltaTime : 0f`;
  - при `ShowExtra == false` рисует только `{fps:000}` крупным стилем (`Rect(x, y, 300, 100)`);
  - при `ShowExtra == true` выводит строки: `SystemInfo.graphicsDeviceName`, `SystemInfo.processorType`, `FPS: {fps:000}`, `MEM: <XX.X> MB` или `GB` (порог `1 GiB`), а также `CPU: <..> ms`, `GPU: <..> ms`, `CPU->GPU: <..> ms` (если `_timingReady`, иначе `-- ms`).
  - Приватные поля кэшей: `_mainStyle`, `_smallStyle`, `_lastScreenW`, `_lastScreenH`, `_lastFontSize`, `_process`, `_memBytes`, `_frameTimings = new FrameTiming[1]`.
- Требования: компонент на объекте в сцене; для отображения в Edit Mode нужен `ExecuteInEditor == true` (и хаб, вызывающий `CSharedUpdate`).
- Поведение в Edit/Play Mode: `ExecuteInEditor` определяет, работает ли `DoLogic`/`OnGUI` в Edit Mode; `CSharedUpdate` вызывается хабом (в редакторе — в том числе из `SceneView.duringSceneGui`, но `isGuiCall == true` отбрасывается). В Play Mode — обычное обновление от хаба.
- Ограничения: P/Invoke `psapi.dll` — только Windows (на других платформах сработает fallback); `GUIFps` не является `Singleton` и не имеет `Instance`; для работы в сцене нужен `ControllersHub` (иначе `Controller` всё равно создаст его через `ControllersHub.Instance` при регистрации); в Play Mode `OnGUI` рисует только при включённом `LogicEnabled`.
- Инспектор `GUIFpsEditor` (`Scripts/Misc/Editor/GUIFpsEditor.cs`): `[CustomEditor(typeof(GUIFps), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawFields(); serializedObject.ApplyModifiedProperties();`; `SetDefaultParameters()` принудительно ставит `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`; `DrawFields()` рисует `LogicEnabled`, `ShowExtra`, `ExecuteInEditor`, `PosX`, `PosY`, `FontSize`, `FontColor`, `MonoFont`.

#### `GUILogViewer` (`Scripts/Misc/GUILogViewer.cs`)
- Назначение: внутриигровой IMGUI-просмотрщик логов с прокруткой и цветовой фильтрацией по типу.
- Объявление: `[DefaultExecutionOrder(-10)] public class GUILogViewer : Controller`.
- Публичные члены:
  - `public bool LoggingEnabled = true;` — сбор и показ логов.
  - `public Font MonoFont;`
  - `public bool IsOpened => _isLogOpen;`
  - `public void OpenLog()` / `public void CloseLog()` — меняют `_isLogOpen`.
  - `public void ClearLog()` — очищает список `_logs`.
  - `public static GUILogViewer Instance { get; }` — возвращает `_instance`; если `null`, пишет `Debug.LogError("GUILogViewer is not registered yet!")` и возвращает `null`.
- Приватные/сериализованные поля:
  - `[Range(0f, 1f)] [SerializeField] private float _topPercent = 0.0f;`
  - `[Range(0f, 1f)] [SerializeField] private float _bottomPercent = 0.1f;`
  - `[Range(0.001f, 0.2f)] [SerializeField] private float _fontSizePercent = 0.02f;`
  - `[SerializeField] private bool _isLogOpen = false;`
  - `private Vector2 _scrollPosition; private readonly List<LogEntry> _logs = new List<LogEntry>();` где `LogEntry { string Message; LogType Type; }`.
- Хуки `Controller`:
  - `protected override void COnRegister()` — `base; _instance = this;`
  - `protected override void COnEnable()` — `base; if (!LoggingEnabled) return; Application.logMessageReceived += HandleLog;`
  - `protected override void COnDisable()` — `base; if (!LoggingEnabled) return; Application.logMessageReceived -= HandleLog;`
  - `HandleLog(string logString, string stackTrace, LogType type)`: если `LoggingEnabled`, добавляет `LogEntry` в `_logs` (стек не сохраняется, ограничения размера нет).
- `OnGUI()`:
  - работает только если `Application.isPlaying`; иначе выходит;
  - если `!LoggingEnabled || !_isLogOpen` — выходит;
  - область: `topY = Screen.height * _topPercent`, `bottomY = Screen.height * _bottomPercent`, `height = Screen.height - topY - bottomY`, `windowRect = (0, topY, Screen.width, height)`; рисует полупрозрачный чёрный фон (`GUI.DrawTexture` с `Texture2D.whiteTexture`, цвет `Color(0,0,0,0.7f)`);
  - настраивает `GUI.skin.label`: `fontSize = RoundToInt(Screen.width * _fontSizePercent)`, `wordWrap = true`, `font = MonoFont ?? GetDefaultMonospaceFont()` (кандидаты OS-шрифтов `Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace`);
  - `contentHeight = _logs.Count * (lineHeight + 4)`; `GUI.BeginScrollView(windowRect, _scrollPosition, new Rect(0, 0, Screen.width - 20, contentHeight))`;
  - для каждого лога: `GUI.Label(new Rect(5, y, Screen.width - 30, lineHeight * 3), log.Message)` цветом `GetColorForLogType`: `Warning` — жёлтый, `Error`/`Exception`/`Assert` — красный, остальные — белый; шаг `y += lineHeight + 4`;
  - сбрасывает `GUI.contentColor = Color.white; GUI.EndScrollView();`.
- Требования: объект в сцене; для отображения в Play Mode достаточно `Application.isPlaying` (но `OnGUI` объекта активен, пока объект включён); для работы `Instance` нужна регистрация в хабе.
- Поведение в Edit/Play Mode: `OnGUI` ничего не рисует в Edit Mode (`!Application.isPlaying`). Подписка на логи выполняется в `OnEnable`/`OnDisable` при `LoggingEnabled`; переключение `LoggingEnabled` в рантайме не переподписывает/не отписывает событие автоматически (до следующего включения/выключения или перезагрузки сцены).
- Инспектор `GUILogViewerEditor` (`Scripts/Misc/Editor/GUILogViewerEditor.cs`):
  - `[CustomEditor(typeof(GUILogViewer), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawLogFields(); serializedObject.ApplyModifiedProperties();`
  - `SetDefaultParameters()` принудительно выставляет `ExecuteInEditor = false`, `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`;
  - `DrawLogFields()`: `GUILayout.TextArea("Is Opened: " + targetScript.IsOpened)`, поля `LoggingEnabled`, `_topPercent`, `_bottomPercent`, `_fontSizePercent`, `MonoFont`.
- Ограничения: список логов неограничен (утечка памяти при большом числе логов); `OnGUI` меняет глобальные `GUI.skin.label`; `Instance` может быть `null` (ошибка в лог, но не исключение); при `LoggingEnabled = false` в момент `OnEnable` подписки нет, поэтому уже накопленные логи не пополняются.

#### `GUIPermanentMessage` (`Scripts/Misc/GUIPermanentMessage.cs`)
- Назначение: постоянно отображаемое IMGUI-сообщение (например, имя сцены/статус) с дополнительными нумерованными строками.
- Объявление: `[DefaultExecutionOrder(-10)] public class GUIPermanentMessage : Controller`.
- Публичные члены:
  - `public static GUIPermanentMessage Instance { get; }` — возвращает `_instance`; при `null` пишет `Debug.LogError("GUIPermanentMessage is not registered yet!")`.
  - `public static bool HasInstance => _instance != null;`
  - `[Range(0f,1f)] public float PosX = 0.01f; [Range(0f,1f)] public float PosY = 0.01f; [Range(0f,0.05f)] public float FontSize = 0.025f; public Color FontColor = Color.gray; public Font MonoFont; public bool LogicEnabled = true;`
  - `public string Message { get; set; }` — читает/пишет `_mainMessage`.
  - `public void SetMessageLine(string value, int index)` — расширяет `_messageLines` пустыми строками до `index` включительно (`for i = startCount; i <= index; i++ Add("")`) и устанавливает `_messageLines[index] = value ?? ""`. Отрицательный `index` приведёт к `ArgumentOutOfRangeException` (или аналогичному исключению списка) после цикла.
  - `public void ClearAll()` — очищает `_mainMessage`, `_messageLines`, `_cachedFull`.
- Приватные/сериализованные поля: `[SerializeField] private string _mainMessage = ""; [SerializeField] private string _cachedFull = ""; [SerializeField] private List<string> _messageLines = new List<string>();`; кэш стиля `_mainStyle`, `_lastScreenW/H`, `_lastFontSize`, статический `StringBuilder _sb = new StringBuilder(512)`.
- Хук `COnRegister()`: `base; _instance = this;`
- `OnGUI()`:
  - выходит, если `!ExecuteInEditor && !Application.isPlaying` или `!LogicEnabled`;
  - `BuildFullString()`: очищает `StringBuilder`, добавляет `_mainMessage`, затем для каждой строки `_messageLines[i]`: `'\n' + i + ": " + _messageLines[i]`; сохраняет в `_cachedFull` (пересобирается каждый кадр, даже если данные не менялись);
  - шрифт: `MonoFont` или OS-моноширинный fallback (`Consolas`, `Courier New`, `Courier`, `Menlo`, `monospace`);
  - кэширует стиль при изменении ширины/высоты экрана или размера шрифта; `mainFontSize = RoundToInt(screenWidth * FontSize)`;
  - `width = 2000f; height = _mainStyle.CalcHeight(new GUIContent(_cachedFull), width);`
  - `GUI.color = FontColor; GUI.Label(new Rect(x, y, width, height), _cachedFull, _mainStyle);` где `x = PosX * screenWidth`, `y = PosY * screenHeight`.
- Требования: объект в сцене; для работы `Instance` — регистрация в хабе.
- Поведение в Edit/Play Mode: в Edit Mode рисует при `ExecuteInEditor == true` (с учётом `LogicEnabled`); `Message` и `SetMessageLine` можно вызывать и в Edit Mode, но перерисовка происходит только при активном `OnGUI`.
- Инспектор `GUIPermanentMessageEditor` (`Scripts/Misc/Editor/GUIPermanentMessageEditor.cs`):
  - `[CustomEditor(typeof(GUIPermanentMessage), true)]`; сбрасывает в `SetDefaultParameters()` `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`;
  - рисует `LogicEnabled`, `ExecuteInEditor`, `PosX`, `PosY`, `FontSize`, `FontColor`, `MonoFont`, `_mainMessage`, `_messageLines`; затем `serializedObject.ApplyModifiedProperties()`.
- Ограничения: строка `_cachedFull` и `StringBuilder` пересобираются каждый кадр; при `width = 2000f` на узких экранах текст может выходить за экран; отрицательный индекс в `SetMessageLine` не защищён; `MonoFont` не обязателен (fallback).

#### `PlaneGridObjectCreator` (`Scripts/Misc/PlaneGridObjectCreator.cs`)
- Назначение: генератор сетки экземпляров префаба на плоскости XZ под `Parent` с шагом `Gap`, случайным пропуском по `Chance` и случайными углами Эйлера.
- Объявление: `public class PlaneGridObjectCreator : MonoBehaviour` (без `[ExecuteInEditMode]`; в Edit Mode методы вызываются кнопками инспектора).
- Публичные поля:
  - `[Range(0f,1f)] public float Chance = 1f;` — вероятность создания (пропуск при `Chance < Random.Range(0f,1f)`).
  - `[Min(1)] public int ImmediateSize = 10;` — размер сетки для `GenerateImmediate()`/`CreateInstant()`.
  - `[Min(1)] public int PlaymodeSize = 10;` — размер сетки для `Start()`.
  - `[Min(0f)] public float Gap;`
  - `public Vector3 MinEulers; public Vector3 MaxEulers;`
  - `public GameObject Prefab; public Transform Parent;`
  - `public bool IEnumeratorCreation = true;` — в `Start()` после каждой строки `yield return new WaitForSeconds(0.0f)` (разнесение по кадрам).
- Публичные методы:
  - `public void GenerateImmediate()` — вызывает `CreateInstant(ImmediateSize)`.
  - `public void CreateInstant(int size)` — проверяет `Parent`/`Prefab` (логирует ошибку `"GridObjectCreator Parent==null"` или предупреждение `"Prefab not assigned"` и выходит); вызывает `Clear()`; логирует `"Trying to instantiate: " + size * size + " objects"`; `TimeTracker.Start("PlaneGridObjectCreator")`; вложенный цикл `x,z < size` → `InstantiateAtGridPoint(x,z,size)`; `TimeTracker.Finish("PlaneGridObjectCreator", true)` (лог замера).
  - `public void Clear()` — `ClearChildren(Parent)`.
  - `public static void ClearChildren(Transform target)` — если `target == null`, `Debug.LogError("ClearChildren of NULL target!")` и выход; иначе с конца `DestroyImmediate(target.GetChild(i).gameObject)`.
- Защищённый хук: `protected virtual void OnObjectInstantiated(GameObject gObject, int x, int z)` — пусто; вызывается после создания/установки каждого объекта.
- Приватные: `IEnumerator Start()`:
  - проверяет `Parent`/`Prefab` (логи как выше), `Clear()`, логирует размер `PlaymodeSize * PlaymodeSize`;
  - цикл `x,z < PlaymodeSize` → `InstantiateAtGridPoint(x,z,PlaymodeSize)`; после каждой строки `x` при `IEnumeratorCreation == true` делает `yield return new WaitForSeconds(0.0f)`; в конце ещё `yield return new WaitForSeconds(0.0f)`.
  - `InstantiateAtGridPoint(int x, int z, int size)` (private): если `Chance < Random.Range(0f, 1f)` — return; `half = (size - 1) * Gap * 0.5f`; `localPos = (x*Gap - half, 0, z*Gap - half)`; `localEulers` — покомпонентный `Random.Range(MinEulers, MaxEulers)`; `Instantiate(Prefab, Vector3.zero, Quaternion.identity, Parent)`, задаёт `localPosition` и `localEulerAngles`, вызывает `OnObjectInstantiated`.
- Инспектор `PlaneGridObjectCreatorEditor` (`Scripts/Misc/Editor/PlaneGridObjectCreatorEditor.cs`): `[CustomEditor(typeof(PlaneGridObjectCreator))]`; `DrawDefaultInspector()`, кнопки `Create Immediate` → `GenerateImmediate()`, `Clear` → `Clear()`.
- Требования: назначенные `Parent` (Transform) и `Prefab`; работает в Edit Mode через кнопки инспектора (`DestroyImmediate` допустим) и в Play Mode (`Start`/кнопки).
- Ограничения: `Start()` срабатывает только в Play Mode при включённом компоненте; `Chance` использует `Random.Range` (недетерминированно); `ClearChildren` удаляет **всех** детей `Parent`, а не только созданных генератором; `DestroyImmediate` в Play Mode не рекомендуется Unity; при `Parent == null` `Clear()` вызовет ошибку через `ClearChildren`, но `Start`/`CreateInstant` проверяют раньше.

#### `EnumEditAsset` (`Scripts/Misc/EnumEditAsset.cs`, только `#if UNITY_EDITOR`)
- Назначение: редакторский `ScriptableObject` (`[CreateAssetMenu(menuName = "Spacats/Enum Edit Asset", fileName = "EnumEditAsset")]`, `public sealed class EnumEditAsset : ScriptableObject`) для валидации/добавления строковых тегов в `.cs`-файл enum.
- Публичные члены:
  - `[SerializeField] public MonoScript _enumScriptFile;` — ссылка на скрипт с enum; имя enum предполагается равным `_enumScriptFile.name` (имя файла без расширения).
  - `[SerializeField] public List<string> NewTagsToAdd = new List<string>();`
  - `public void AddToEnum()` — основной вход:
    1. создаёт локальный `enumLines` (не используется далее) и проверяет `_enumScriptFile`, путь через `AssetDatabase.GetAssetPath`, существование файла, непустоту файла (сообщения об ошибках с префиксом `[EnumEdit]` / `[TagEdit]`);
    2. вызывает `ValidateNewTags()` — санитизация `NewTagsToAdd`, `EditorUtility.SetDirty(this)`, `AssetDatabase.SaveAssets()`;
    3. читает файл `File.ReadAllLines` и сканирует строки через `ProcessEnumLine` (находит `enum <enumName>` и тело до закрывающей скобки);
    4. вызывает `AddValidatedTagsToEnum()` и в конце `NewTagsToAdd.Clear()`.
  - `public static int Hash32(string s)` — детерминированный 32-битный FNV-1a хеш строки (`offset = 2166136261`, `prime = 16777619`, `unchecked`), возвращает signed `int` (может быть отрицательным).
- Приватные методы и логика:
  - `ValidateNewTags()` — если `NewTagsToAdd == null`, выход; каждый элемент проходит `ProcessNewTag`, результат заменяет список.
  - `ProcessNewTag(string original, List<string> validated)` — `null` → warning и пропуск; `Trim()`, `ToLowerInvariant()`; оставляет `a-z`, `0-9`, `_`; любые другие символы заменяются на `_` с схлопыванием подряд идущих `_`; удаляет ведущие/замыкающие `_`; если стало пусто — warning и пропуск; если первый символ — цифра, добавляет `_` в начало; если результат отличается от исходной строки — info-лог об исправлении; добавляет в `validated`.
  - `AddValidatedTagsToEnum()` — повторно проверяет `_enumScriptFile`, путь, файл и непустоту `NewTagsToAdd`; `FindEnumRange(allLines, enumName, out enumDeclLine, out enumEndBraceLine)` ищет первую строку с подстрокой `"enum " + enumName` и считает фигурные скобки (включая скобки в комментариях/строках) до баланса `{ }`; `CollectEnumInfo` собирает существующие имена и явные числовые значения (`TryParseEnumMember`), учитывая только строки внутри тела enum, пропуская пустые и начинающиеся с `//`; `newNames` — только имена, которых нет среди существующих (сравнение по точному равенству); для каждого нового имени `BuildInsertLines` считает `id = Hash32(name)` и проверяет коллизии:
    - если `existingValues.Contains(id)`: если `existingNameToValue[name] == id` — info «уже присутствует с тем же значением» и пропуск; иначе error о коллизии с существующим именем (найденным по значению) и пропуск;
    - если `newGeneratedValues.Contains(id)` — error о коллизии между новыми тегами и пропуск;
    - иначе добавляет строку `"        " + name + " = " + id + ","`.
    - `InsertBeforeClosingBrace` вставляет строки перед строкой закрывающей скобки enum, записывает файл `File.WriteAllLines`, делает `AssetDatabase.SaveAssets()`, `AssetDatabase.ImportAsset(path)`, `AssetDatabase.Refresh()`, логирует количество добавленных тегов и путь.
  - `FindEnumRange`, `CollectEnumInfo`, `TryParseEnumMember`, `BuildInsertLines`, `InsertBeforeClosingBrace`, `ProcessEnumLine`, `ShowLog` (private; `ShowLog` пишет с префиксом `_logPrefix = "[EnumEdit]"` и `Debug.Log`/`Warning`/`Error`).
- Инспектор `EnumEditAssetEditor` (`Scripts/Misc/Editor/EnumEditAssetEditor.cs`): `[CustomEditor(typeof(EnumEditAsset), true)]`; `DrawDefaultInspector()`, кнопка `Validate and Add` вызывает `targetScript.AddToEnum()`.
- Ассет `Configs/EnumEditAsset.asset`: `m_Name: EnumEditAsset`, `_enumScriptFile` ссылается на `TestEnum.cs` (guid `0409d506d2b8a6b48874b6484157ce1a`), `NewTagsToAdd: [dsfhgfgd]`. После нажатия `Validate and Add` тег будет нормализован (строчные буквы и т. п.) и вставлен в `TestEnum.cs` с хешем FNV-1a.
- Требования: только редактор (`#if UNITY_EDITOR` — в сборку не попадает); `MonoScript` должен ссылаться на файл с объявлением enum, имя файла должно совпадать с именем enum; файл должен существовать на диске.
- Ограничения: наивный разбор скобок/комментариев/строк (не C#-парсер); учитываются только явные значения существующих членов (неявные авто-значения не попадают в `existingValues` и могут конфликтовать с добавленными хешами); `ProcessNewTag` меняет строки (нижний регистр, транслитерация не делается — не-ASCII символы превращаются в `_`); при ошибке в середине `NewTagsToAdd` уже может быть изменён/сохранён `ValidateNewTags`; `AddToEnum` очищает `NewTagsToAdd` в конце даже при частичном добавлении; `File.WriteAllLines` использует переносы строк платформы; ручное создание `.meta` для изменяемого файла не требуется (его ведёт Unity).

#### `MouseMoverXZ` (`Scripts/Misc/MouseMoverXZ.cs`)
- Назначение: перемещение объекта по плоскости XZ за курсором мыши с сохранением высоты объекта.
- Объявление: `public class MouseMoverXZ : MonoBehaviour`.
- Приватные/сериализованные поля: `[SerializeField] private Camera _camera; [SerializeField] private InputActionReference _mouseMoveAction;`.
- Жизненный цикл:
  - `Awake()`: если `_mouseMoveAction == null && InputSystem.actions != null`, ищет `InputSystem.actions.FindAction("Gameplay/MouseMove")`; если действие найдено, создаёт `InputActionReference.Create(action)`. Затем `_mouseMoveAction?.action?.Enable()` и `RefreshPosition()`.
  - `Update()` → `RefreshPosition()`.
  - `RefreshPosition()`: если `_camera == null`, берёт `Camera.main`; читает `Vector2` из действия (`ReadValue<Vector2>()`) или `Vector2.zero`, если действия/ссылки нет; строит `mousePos = (x, y, 0)` и выставляет `mousePos.z = Mathf.Abs(_camera.transform.position.y - pos.y)`; `worldPos = _camera.ScreenToWorldPoint(mousePos)`; обновляет `pos.x = worldPos.x; pos.z = worldPos.z; transform.position = pos;` (Y объекта не меняется).
- Требования: `Camera` (назначенная или `Camera.main` с тегом `MainCamera`), наличие `Unity.InputSystem`; действие `Gameplay/MouseMove` в project-wide actions `InputSystem.actions` или назначенная ссылка `InputActionReference`.
- Поведение в Edit/Play Mode: только Play Mode (нет `[ExecuteInEditMode]`, `Awake`/`Update` в Edit Mode не работают).
- Ограничения: если `_camera == null` и `Camera.main == null` — `NullReferenceException`; используется `ScreenToWorldPoint` с ручной подстановкой глубины по разнице высот камеры и объекта (для ортографической/наклонной камеры даёт приблизительное положение); включённое действие не выключается в `OnDestroy`.

#### `ScreenShotCapture` (`Scripts/Misc/ScreenShotCapture.cs`)
- Назначение: контроллер обработки ввода Input System для скриншотов и паузы редактора/игры.
- Объявление: `[DefaultExecutionOrder(-10)] public class ScreenShotCapture : Controller`.
- Публичные члены:
  - `public static ScreenShotCapture Instance { get; }` — при `null` `Debug.LogError("ScreenShotCapture is not initialized yet!")`, возвращает `_instance`.
  - `public static bool HasInstance => _instance != null;`
  - `public bool PerformLogic = true;`
  - `[Tooltip("Path to save screenshots")] public string SavePath = "C:/";`
  - `[Tooltip("Prefix to screenshot file name")] public string NamePrefix = "TestScreenShot";`
  - `[Tooltip("Resolution scale of screenshots")] public int SuperSize = 1;`
  - `[Tooltip("Change it to capture screenshot while not in play mode")] public bool EditorCaptureScreen = false;`
  - Приватные/сериализованные: `_captureScreenshotAction`, `_pauseEditorAction`, `_pauseGameAction` (`InputActionReference`).
- Хуки:
  - `protected override void COnRegister()`: `base`; `_instance = this`; при `null`-ссылках и `InputSystem.actions != null` создаёт ссылки на `Debug/CaptureScreenshot`, `Debug/PauseEditor`, `Debug/PauseGame` через `InputActionReference.Create(InputSystem.actions.FindAction(...))` (без проверки результата `FindAction` на `null`); затем `Enable()` у всех трёх действий (если ссылка/действие не `null`).
  - `public override void CSharedUpdate(bool isGuiCall = false)`: если `!PerformLogic` — return; `base.CSharedUpdate()`; затем `CatchScreenshotCapture()`, `CatchEditorPause()`, `CatchGamePause()` (в этом порядке).
- Обработчики (private):
  - `CatchEditorPause()`: если `_pauseEditorAction == null || !_pauseEditorAction.action.WasPressedThisFrame()` — return; иначе `Debug.Break()` (остановка редактора в Play Mode).
  - `CatchGamePause()`: если `_pauseGameAction == null || !_pauseGameAction.action.WasPressedThisFrame()` — return; если `!PauseController.HasInstance` — return; иначе `PauseController.Instance.SwitchPause()`.
  - `CatchScreenshotCapture()`: всё тело под `#if UNITY_EDITOR` (в билд не попадает). `inputPressed = _captureScreenshotAction != null && _captureScreenshotAction.action.WasPressedThisFrame()`; если `!inputPressed && !EditorCaptureScreen` — return; `EditorCaptureScreen = false;` имя файла: `SavePath + NamePrefix + "_" + Day + "_" + Month + "_" + Year + "_" + Hour + "_" + Minute + "_" + Second + ".png"` (без ведущих нулей); `ScreenCapture.CaptureScreenshot(path, SuperSize)`; `Debug.Log(path)`.
- Требования: `ControllersHub` (через `Controller`), Input System и project-wide действия с именами `Debug/CaptureScreenshot`, `Debug/PauseEditor`, `Debug/PauseGame` или назначенные ссылки; для `PauseGame` в сцене нужен `PauseController` (иначе проверка `HasInstance` тихо игнорирует).
- Поведение в Edit/Play Mode: вызывается хабом через `CSharedUpdate`; в Edit Mode — только при `ExecuteInEditor == true`; `CatchScreenshotCapture` работает только в редакторе и только при `inputPressed` или `EditorCaptureScreen == true`. В билде скриншоты не делаются вообще (метод пуст).
- Ограничения: нет защиты от `null` у `_pauseEditorAction.action`/`_pauseGameAction.action` (если ссылка создана, но действие `FindAction` вернуло `null`); в редакторе при `ExecuteInEditor == true` `CSharedUpdate` может вызываться также из `SceneView.duringSceneGui` (`isGuiCall` не проверяется), возможны повторные срабатывания; `EditorCaptureScreen` сбрасывается после первой попытки; путь `SavePath` по умолчанию `"C:/"` (нужны права на запись); скриншоты в билдах не поддерживаются.

#### `BasicIEnumerators` (`Scripts/Misc/BasicIEnumerators.cs`)
- Назначение: статические корутин-хелперы.
- Объявление: `public static class BasicIEnumerators`.
- API: `public static IEnumerator WaitNextFrame(System.Action onNextFrame, int framesToSkip = 1)`:
  - `for (int i = 0; i < framesToSkip; i++) yield return new WaitForEndOfFrame();`
  - затем `onNextFrame?.Invoke();`
- Требования: запуск через `StartCoroutine` на активном `MonoBehaviour` в Play Mode (в Edit Mode Unity корутины не выполняет).
- Ограничения: при `framesToSkip <= 0` колбэк вызовется синхронно при первом же шаге корутины (без ожидания кадра); `WaitForEndOfFrame` не работает в batchmode/без отрисовки кадра.

#### `TestEnum` (`Scripts/Misc/TestEnum.cs`)
- Назначение: тестовый enum для демонстрации/проверки `EnumEditAsset`.
- Объявление: `public enum TestEnum { None = 0 }`.
- Публичные члены: только `None = 0`.
- Требования/ограничения: обычный enum; используется как цель `Configs/EnumEditAsset.asset` (`_enumScriptFile`).

---

### `PauseController` и `PauseDependent`

#### `PauseController` (`Scripts/PauseController/PauseController.cs`)
- Назначение: централизованная глобальная пауза с событием.
- Объявление: `[DefaultExecutionOrder(-10)] public class PauseController : Controller`.
- Публичные члены:
  - `public static PauseController Instance { get; }` — при `null` `Debug.LogError("PauseController is not initialized yet!")`, возвращает `_instance`.
  - `public static bool HasInstance => _instance != null;`
  - `public static bool IsPaused => _paused;` (статическое свойство, читается другими системами, например `MonoTweenController`).
  - `public delegate void PauseSwitched(bool _newState);`
  - `public static event PauseSwitched OnPauseSwitched;`
  - `public void SwitchPause()` — если `_paused` → `PauseOFF()`, иначе `PauseON()`.
  - `public void PauseON()` — если `!Application.isPlaying` return; если `_paused` уже true return; `_paused = true; OnPauseSwitched?.Invoke(_paused);`.
  - `public void PauseOFF()` — если `!Application.isPlaying` return; если `!_paused` return; `_paused = false; OnPauseSwitched?.Invoke(_paused);`.
- Хук `protected override void COnRegister()`: `base; _instance = this;`
- Требования: компонент в сцене для регистрации/инспектора; статический `IsPaused` доступен и без инстанса (по умолчанию `false`).
- Поведение в Edit/Play Mode: `PauseON`/`PauseOFF`/`SwitchPause` в Edit Mode ничего не делают (`!Application.isPlaying`), событие не поднимается; инспекторские кнопки в Edit Mode бесполезны (текст `Paused` остаётся `False`). В Play Mode меняют статический флаг и поднимают `OnPauseSwitched`.
- Инспектор `PauseControllerEditor` (`Scripts/PauseController/Editor/PauseControllerEditor.cs`): `[CustomEditor(typeof(PauseController), true)]`; `OnInspectorGUI`: `GUILayout.TextArea("Paused: " + PauseController.IsPaused)`, кнопки `Switch Pause` → `SwitchPause()`, `Pause ON` → `PauseON()`, `Pause OFF` → `PauseOFF()`. Стандартные поля `Controller` не рисуются.
- Ограничения: статический `_paused` не сбрасывается при выгрузке сцены/отключении/уничтожении `PauseController` (в Play Mode сбрасывается только перезагрузкой домена); при отключённом Domain Reload может «залипнуть» между запусками; события статические, подписчики обязаны отписываться.

#### `AnimatorPause` (`Scripts/PauseController/PauseDependent/AnimatorPause.cs`)
- Назначение: подписчик паузы для `Animator` на том же GameObject.
- Объявление: `public class AnimatorPause : MonoBehaviour`; приватные поля `_selfAnimator`, `_eventSubscribed`, `_speedBeforePause = 1f`.
- Жизненный цикл: `Awake()` берёт `GetComponent<Animator>()` и подписывается (`SubscribeEvents`); `OnEnable()` подписывается; `OnDisable()`/`OnDestroy()` отписываются (`UnSubscribeEvents`). Подписка идёт на `PauseController.OnPauseSwitched += PauseSwitched`, с флагом `_eventSubscribed` против двойной подписки.
- `PauseSwitched(bool value)`: при `true` сохраняет `_speedBeforePause = _selfAnimator.speed` и ставит `speed = 0f`; при `false` восстанавливает `speed = _speedBeforePause`.
- Требования: `Animator` на том же GameObject; `PauseController` в сцене (иначе событие никогда не поднимется, подписка безопасна).
- Поведение в Edit/Play Mode: нет `[ExecuteInEditMode]`, работает в Play Mode; в Edit Mode подписки нет (жизненный цикл не идёт).
- Ограничения: нет проверки `_selfAnimator == null` → `NullReferenceException` при событии, если `Animator` отсутствует; при повторном `PauseON` событие не повторяется (защита в `PauseController`); изменение скорости аниматора во время паузы перезапишется сохранённым значением при снятии.

#### `ParticlePause` (`Scripts/PauseController/PauseDependent/ParticlePause.cs`)
- Назначение: подписчик паузы для `ParticleSystem` на том же GameObject.
- Объявление: `public class ParticlePause : MonoBehaviour`; приватные `_selfParticleSystem`, `_eventSubscribed`.
- Жизненный цикл как у `AnimatorPause`: `Awake` кэширует `GetComponent<ParticleSystem>()`, `OnEnable` подписывается, `OnDisable`/`OnDestroy` отписываются.
- `PauseSwitched(bool value)`: если `_selfParticleSystem == null` — return; при `true`: если `isPlaying`, `_selfParticleSystem.Pause(true)`; при `false`: если `isPaused`, `_selfParticleSystem.Play(true)` (оба вызова с `withChildren = true`).
- Требования: `ParticleSystem` на том же GameObject; `PauseController` в сцене.
- Поведение в Edit/Play Mode: только Play Mode; без `[ExecuteInEditMode]`.
- Ограничения: влияет только на системы, которые уже играют/стоят на паузе на момент события; вложенные дочерние системы затрагиваются параметром `withChildren = true`; при отсутствии `ParticleSystem` тихо ничего не делает (проверка есть).

#### `TrailPause` (`Scripts/PauseController/PauseDependent/TrailPause.cs`)
- Назначение: подписчик паузы для `TrailRenderer` на том же GameObject; сохраняет след во время паузы и плавно восстанавливает исходную длину следа.
- Объявление: `public class TrailPause : MonoBehaviour`.
- Публичные члены:
  - `[Range(0.001f, 0.2f)] public float TimeRecoverySpeed = 0.02f;` — коэффициент восстановления времени следа в `Update`.
  - `public void FinishTrail()` — сохраняет `_beforeFinish = _selfTrail.time;` и ставит `_selfTrail.time = 0f;`.
  - `public void ResumeFromeFinish()` (имя с опечаткой в коде) — `_selfTrail.time = _beforeFinish;`.
- Приватные поля: `_selfTrail`, `_pauseTime`, `_resumeTime`, `_trailTime = 1.0f`, `_beforeFinish`, `_eventSubscribed`, `_paused = false`.
- Жизненный цикл: `Awake()` — `GetComponent<TrailRenderer>()`, `_trailTime = _selfTrail.time` (без проверки `null`), подписка; `OnEnable` подписка; `OnDisable`/`OnDestroy` отписка.
- `PauseSwitched(bool value)`:
  - `_paused = value;`
  - при `true`: `_pauseTime = Time.time; _selfTrail.time = Mathf.Infinity;`
  - при `false`: `_resumeTime = Time.time; _selfTrail.time = (_resumeTime - _pauseTime) + _trailTime;`
- `Update()`: если `_paused` — return; если `_selfTrail.time > _trailTime`: `_selfTrail.time -= (_selfTrail.time - _trailTime) * TimeRecoverySpeed;` (экспоненциальное приближение к `_trailTime` по кадрам).
- Требования: `TrailRenderer` на том же GameObject; `PauseController` в сцене.
- Поведение в Edit/Play Mode: только Play Mode; в Edit Mode не работает.
- Ограничения: нет проверки `_selfTrail == null`; скорость восстановления зависит от FPS (не умножена на `deltaTime`); использует `Time.time` (если проект ставит `Time.timeScale = 0`, разница времён при паузе/возобновлении может исказиться); при паузе выставляется `Infinity` (след не укорачивается, пока идёт пауза); `ResumeFromeFinish` восстанавливает последнее сохранение `FinishTrail`.

---

### `SceneController` и `SceneLoaderHelper`

#### `SceneController` (`Scripts/SceneController/SceneController.cs`)
- Назначение: контроллер высокоуровневой загрузки сцен с событиями и опциональной задержкой через `MonoTweenUnit`.
- Объявление: `[DefaultExecutionOrder(-10)] public class SceneController : Controller`.
- Публичные члены:
  - `public static SceneController Instance { get; }` — при `null` `Debug.LogError("SceneController is not registered yet!")`, возвращает `_instance`.
  - `public string LoadingSceneName => _loadingSceneName;`
  - `public bool IsLoading => _isLoading;`
  - `public event UnityAction<string> OnLoadStarted;`
  - `public event UnityAction<string, float> OnLoading;`
  - `public event UnityAction<string> OnLoadFinished;`
  - `public void LoadSceneImmediate(string sName, float delay = 0f)`:
    - если `_isLoading` — return;
    - `_isLoading = true; _loadingSceneName = sName;`
    - если `delay > 0f` — `LoadSceneImmediateWithDelay(sName, delay); return;`
    - иначе: `OnLoadStarted?.Invoke(sName); OnLoading?.Invoke(sName, 1f); SceneManager.LoadScene(sName, LoadSceneMode.Single);`
  - `public void LoadSceneAsync(string sName)`:
    - если `_isLoading` — return;
    - если `!Application.isPlaying` — `Debug.Log("Please enter play mode"); return;`
    - `_isLoading = true; _loadingSceneName = sName;`
    - вызывает `SceneLoaderHelper.LoadSceneAsync(this, sName, progress => { Debug.Log($"Loading progress: {progress * 100f}%"); }, LoadSceneMode.Single);` (возвращаемая корутина игнорируется; события `OnLoadStarted`/`OnLoading` не поднимаются).
- Приватное:
  - `LoadSceneImmediateWithDelay(string sName, float delay)`:
    - если `_sceneDelayTween == null`: создаёт `new MonoTweenUnit(delay: delay, duration: 0f, onStart: () => {}, onLerp: (float lerp) => {}, onEnd: () => { SceneManager.LoadScene(sName, LoadSceneMode.Single); })` (захват первого переданного `sName`);
    - `_sceneDelayTween.Delay = delay; OnLoadStarted?.Invoke(sName); _sceneDelayTween.Start();`
- Хуки:
  - `protected override void COnRegister()`: `base; _instance = this;`
  - `public override void COnSceneLoaded(Scene scene, LoadSceneMode mode)`: если `!_registered` — return; `base.COnSceneLoaded(scene, mode); _isLoading = false; _loadingSceneName = ""; OnLoadFinished?.Invoke(scene.name);`
  - `public override void COnSceneUnloading(Scene scene)`: `base.COnSceneUnloading(scene);`
- Требования: компонент в сцене, `ControllersHub` (через `Controller`), для `LoadSceneImmediate` с задержкой — активный `MonoTweenController` (иначе твин никогда не обновится и загрузка не произойдёт); для `LoadSceneAsync` — Play Mode.
- Поведение в Edit/Play Mode: `LoadSceneAsync` в Edit Mode сразу пишет в лог `"Please enter play mode"` и выходит; `LoadSceneImmediate` не имеет явной проверки Play Mode и вызывает `SceneManager.LoadScene` напрямую (в Edit Mode это не штатная операция Unity); `COnSceneLoaded` вызывается хабом после загрузки сцены (с задержкой в 2 кадра из `ControllersHub.FinishOnSceneLoaded`), только если контроллер зарегистрирован и не уничтожен по `PersistsAtScenes`.
- Инспектор `SceneControllerEditor` (`Scripts/SceneController/Editor/SceneControllerEditor.cs`): `[CustomEditor(typeof(SceneController), true)]`; `OnInspectorGUI`: `serializedObject.Update(); SetDefaultParameters(); DrawFields(); serializedObject.ApplyModifiedProperties();`, где `SetDefaultParameters` принудительно ставит `ShowCLogs = false`, `ShowLogs = false`, `UniqueTag = ""`, `PersistsAtScenes.Clear()`; `DrawFields` рисует `ExecuteOrder`, текстовые поля `"Is Loading: " + targetScript.IsLoading`, `"LoadingSceneName: " + targetScript.LoadingSceneName`.
- Ограничения:
  - кэшированный `_sceneDelayTween` захватывает `sName` из **первого** вызова `LoadSceneImmediateWithDelay`; повторные вызовы с задержкой отложат загрузку первого имени сцены (меняется только `Delay`);
  - в ветке задержки не поднимается `OnLoading`; `_isLoading` остаётся true до `COnSceneLoaded`; если твин не обновляется/сломан, загрузки не будет и `_isLoading` останется true;
  - в `LoadSceneAsync` не поднимаются `OnLoadStarted`/`OnLoading`; прогресс пишется в `Debug.Log` каждый кадр; результат `SceneLoaderHelper.LoadSceneAsync` не проверяется на `null`;
  - `OnLoadFinished` вызывается для любой загруженной сцены, если `SceneController` зарегистрирован (в т. ч. если загрузка инициирована не им);
  - контроллер, как и другие `Controller`, при пустом `PersistsAtScenes` является дочерним к хабу (хаб `DontDestroyOnLoad` в Play Mode) и переживает загрузку сцен; при непустом `PersistsAtScenes` может быть уничтожен хабом.

#### `SceneLoaderHelper` (`Scripts/SceneController/SceneLoaderHelper.cs`)
- Назначение: статические низкоуровневые хелперы загрузки сцен и работы с активной сценой.
- Объявление: `public static class SceneLoaderHelper`.
- Публичные члены:
  - `public static bool IsLoading => _isLoading;` (приватный статический `_isLoading = false`; в текущем коде нигде не устанавливается в `true` — только в `false`).
  - `public static void MarkActiveSceneDirty()` — если `Application.isPlaying` return; под `#if UNITY_EDITOR` берёт `SceneManager.GetActiveScene()`, если сцена валидна — `EditorSceneManager.MarkSceneDirty(scene)`.
  - `public static void SaveActiveScene()` — если `Application.isPlaying` return; под `#if UNITY_EDITOR` для валидной активной сцены — `EditorSceneManager.SaveScene(scene)`.
  - `public static void LoadScene(string sceneName, LoadSceneMode mode = LoadSceneMode.Single)` — `SceneManager.LoadScene(sceneName, mode);`.
  - `public static bool IsSceneLoaded(string sceneName)` — перебирает `SceneManager.sceneCount` / `GetSceneAt(i).name` и возвращает `true` при точном совпадении.
  - `public static Coroutine LoadSceneAsync(MonoBehaviour runner, string sceneName, Action<float> onProgress = null, LoadSceneMode mode = LoadSceneMode.Single)`:
    - если `_isLoading` — return `null`; (флаг не выставляется в `true`, поэтому проверка фактически всегда пропускает);
    - иначе `return runner.StartCoroutine(LoadSceneRoutine(sceneName, onProgress, mode));`.
- Приватная корутина `LoadSceneRoutine(string sceneName, Action<float> onProgress, LoadSceneMode mode)`:
  - `AsyncOperation operation = SceneManager.LoadSceneAsync(sceneName, mode);`
  - если `operation == null` → `Debug.LogError($"Scene {sceneName} not found!"); _isLoading = false; yield break;`
  - `operation.allowSceneActivation = false;`
  - `while (operation.progress < 0.9f) { onProgress?.Invoke(operation.progress); yield return null; }`
  - `onProgress?.Invoke(1f); _isLoading = false; operation.allowSceneActivation = true;`
- Требования: для `LoadSceneAsync`/`LoadScene` — Play Mode и активный `runner`; `MarkActiveSceneDirty`/`SaveActiveScene` — редактор и не Play Mode (иначе no-op); `Runner` не должен быть `null`.
- Поведение в Edit/Play Mode: `LoadScene`/`LoadSceneAsync` предназначены для Play Mode (в Edit Mode `SceneManager.LoadScene` не работает штатно, а `StartCoroutine` не выполняется); `MarkActiveSceneDirty`/`SaveActiveScene` работают только в Edit Mode.
- Ограничения: `_isLoading` никогда не выставляется в `true` (защита от параллельной загрузки не работает); при исключении до `_isLoading = false` флаг остаётся false в любом случае; прогресс сообщает `onProgress` значения `< 0.9` каждый кадр, затем `1f` до активации; после `allowSceneActivation = true` корутина завершается, не дожидаясь фактической загрузки; `operation` не освобождается явно.

---

### Взаимодействие компонентов на практике
- HUD/диагностика: `GUIFps` + `GUILogViewer` + `GUIPermanentMessage` (все `Controller`, регистрируются в `ControllersHub`) + кнопки `GUIButtons`/`SceneLoadingButtons`.
- Пауза: `PauseController` управляет флагом и событием; `AnimatorPause`, `ParticlePause`, `TrailPause` вешаются на те же GameObject, что и соответствующие `Animator`/`ParticleSystem`/`TrailRenderer`.
- Загрузка сцен: `SceneController` (события/задержка/async) поверх `SceneLoaderHelper`; для немедленной загрузки с задержкой нужен `MonoTweenController`.
- Замеры: `TimeTracker` используется в `PlaneGridObjectCreator`, `MonoTweenController` (при `PerformMeasurements`), примерах `IterationsTest`/`TimeTrackerExample`.
- Редакторское редактирование enum: `EnumEditAsset` + `EnumEditAssetEditor` + `Configs/EnumEditAsset.asset`; цель по умолчанию — `TestEnum`.
