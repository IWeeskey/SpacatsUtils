#!/usr/bin/env python3
"""blocker_guard.py — сторож модальных окон и зависших GUI-процессов.

Зачем: внешний GUI (Unity Editor, IDE, браузер) может встать на модальном окне.
Логи и shell при этом молчат, а циклы «подождать и повторить» сжигают время и токены.
Сторож умеет:

  probe       перечислить видимые окна и сохранить снимок целевого окна;
  dismiss     нажать конкретную кнопку в стандартном диалоге (#32770) после подтверждения;
  unity-wait  дождаться готовности QA Bridge, снимая известные безопасные модалки Unity
              (URP Material upgrade -> OK; Recovering Scene Backups -> архив
              Temp/__Backupscenes в Logs/blockers, затем No); на неизвестной модалке
              сохранить снимок её окна и выйти с кодом 2, чтобы агент/человек разобрали
              картинку;
  watch       циклически следить за модалками Unity: снимать известные безопасные, писать
              JSONL-лог событий и скриншоты, фиксировать смены OS-фокуса (focus-changed).
              Фокус НЕ возвращается и окна НЕ активируются: это само по себе отбирало бы
              фокус. Неизвестный диалог не нажимать и остановиться с кодом 2.

Recovering Scene Backups — штатный startup-диалог Unity после аварийного завершения.
Перед нажатием No guard копирует Temp/__Backupscenes в Logs/blockers/scene-backups-* и
проверяет копию по SHA-256: это отказ от восстановления устаревшего временного бэкапа
без потери улики. Если сохранить бэкап не удалось, кнопка не нажимается (код 2).
Кнопка нажимается только адресным оконным сообщением (WM_COMMAND/BM_CLICK конкретному
диалогу/кнопке), без OS-ввода, активации окон и без возврата фокуса. Скриншоты тоже
адресные: PrintWindow целевого окна, а не копия всего рабочего стола или foreground.

Диалог «The open scene(s) have been modified externally» (Reload/Ignore) по умолчанию не
снимается: Reload может потерять несохранённые правки сцены. Он подключается только явным
--allow-scene-reload (unity-wait/watch) и только после проверки чистой сцены через
editor status (sceneDirty=false, ready, stopped, не compiling). Неизвестные диалоги не
нажимаются: сохраняется скриншот, JSONL-лог и код 2.

Только Windows. Зависимостей нет: ctypes + PowerShell для адресного снимка окна.
Ответ всегда JSON в stdout. Коды: 0 — успех/готово, 2 — блокер/неоднозначность,
3 — таймаут ожидания, 4 — ошибка запуска/окружения.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

DIALOG_CLASS = "#32770"
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Белый список: только эти диалоги разрешено закрывать без человека.
# Правило срабатывает, только если совпали процесс, подстрока заголовка/текста и кнопка.
RECOVERY_DIALOG_TITLE = "Recovering Scene Backups"
RECOVERY_BUTTON = "No"
SCENE_BACKUP_EVIDENCE = "scene-backups"
SAFE_DIALOG_RULES: tuple[dict[str, Any], ...] = (
    {
        "process": "unity",
        "title_contains": "URP Material upgrade",
        "button": "OK",
    },
    {
        "process": "unity",
        "title_contains": RECOVERY_DIALOG_TITLE,
        "button": RECOVERY_BUTTON,
        "risk": "discard-stale-recovery-backup",
        "evidence": SCENE_BACKUP_EVIDENCE,
    },
)

# Диалог «The open scene(s) have been modified externally» (Reload/Ignore) появляется,
# когда git switch/rebase/merge переписал открытую сцену на диске. Reload может потерять
# несохранённые правки сцены, поэтому по умолчанию этот диалог НЕ снимается: правило
# подключается только явным --allow-scene-reload и только после проверки чистой сцены.
SCENE_RELOAD_NEEDLE = "open scene(s) have been modified externally"
SCENE_RELOAD_RULES: tuple[dict[str, Any], ...] = (
    {
        "process": "unity",
        "control_contains": SCENE_RELOAD_NEEDLE,
        "button": "Reload",
        "requires_clean_scene": True,
        "risk": "reload-scene",
    },
)
SCENE_RELOAD_HINT = (
    "Диалог внешних изменений открытой сцены. Reload не нажимается по умолчанию: он может "
    "потерять несохранённые правки. Сними его только после подготовки сцены (untitled/clean) "
    "и явного --allow-scene-reload; иначе решение Reload/Ignore — за человеком. "
    "Не оставляй модалку висеть без следа: blocker_guard.py watch сохранит скриншот и JSON-лог."
)


class GuardError(RuntimeError):
    """Ошибка окружения или вызова, а не найденный блокер."""


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _norm_process(name: str) -> str:
    value = (name or "").strip().casefold()
    return value[:-4] if value.endswith(".exe") else value


def _norm_text(value: Any) -> str:
    """Текст для сравнения: схлопнуть пробелы/переносы и привести к нижнему регистру."""
    return " ".join(str(value or "").split()).casefold()


def find_rule(
    window: dict[str, Any],
    rules: Sequence[dict[str, Any]],
    controls: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Первое безопасное правило для окна (процесс + заголовок и/или текст контролов)."""
    process = _norm_process(str(window.get("process", "")))
    title = _norm_text(window.get("title", ""))
    control_texts = [_norm_text(control.get("text", "")) for control in (controls or ())]
    for rule in rules:
        if process != _norm_process(str(rule.get("process", ""))):
            continue
        title_needle = _norm_text(rule.get("title_contains", ""))
        if title_needle and title_needle not in title:
            continue
        control_needle = _norm_text(rule.get("control_contains", ""))
        if control_needle and not any(control_needle in text for text in control_texts):
            continue
        return rule
    return None


def is_scene_reload_dialog(window: dict[str, Any], controls: Sequence[dict[str, Any]]) -> bool:
    """Это диалог внешних изменений сцены Unity (по тексту окна или его контролов)."""
    if _norm_process(str(window.get("process", ""))) != "unity":
        return False
    needle = _norm_text(SCENE_RELOAD_NEEDLE)
    haystack = [_norm_text(window.get("title", ""))]
    haystack.extend(_norm_text(control.get("text", "")) for control in controls)
    return any(needle in text for text in haystack)


def _unknown_dialog(window: dict[str, Any], controls: list[dict[str, Any]]) -> dict[str, Any]:
    item: dict[str, Any] = {"window": window, "controls": controls}
    if is_scene_reload_dialog(window, controls):
        item["recognized"] = "scene-reload"
        item["hint"] = SCENE_RELOAD_HINT
    return item


def _is_progress_dialog(controls: Sequence[dict[str, Any]]) -> bool:
    """Служебное окно прогресса Unity: индикатор без кнопок решения не блокер.

    Импорт/интеграция показывают `#32770` с `msctls_progress32` и текстом файла, но без
    кнопок выбора. Такое окно исчезает само; `watch`/`unity-wait` должны его игнорировать,
    а не принимать за неизвестную модалку и останавливаться.
    """
    classes = [str(control.get("class_name", "")).casefold() for control in controls]
    return "msctls_progress32" in classes and "button" not in classes


def find_button(controls: Iterable[dict[str, Any]], label: str) -> dict[str, Any] | None:
    """Кнопка с точным (без регистра) текстом."""
    wanted = label.strip().casefold()
    for control in controls:
        if str(control.get("class_name", "")).casefold() != "button":
            continue
        if str(control.get("text", "")).strip().casefold() == wanted:
            return control
    return None


def classify_dialogs(
    windows: Sequence[dict[str, Any]],
    controls_for: Callable[[int], list[dict[str, Any]]],
    rules: Sequence[dict[str, Any]] = SAFE_DIALOG_RULES,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Разделить видимые стандартные диалоги на безопасные и неизвестные."""
    safe: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for window in windows:
        if window.get("class_name") != DIALOG_CLASS:
            continue
        controls = controls_for(int(window["hwnd"]))
        rule = find_rule(window, rules, controls)
        button = find_button(controls, rule["button"]) if rule is not None else None
        if rule is not None and button is not None:
            safe.append({"window": window, "rule": rule, "button": button})
        elif _is_progress_dialog(controls):
            continue
        else:
            unknown.append(_unknown_dialog(window, controls))
    return safe, unknown


def _is_unity_window(window: dict[str, Any]) -> bool:
    return _norm_process(str(window.get("process", ""))) == "unity"


def _safe_windows_for_report(windows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for window in windows:
        result.append({
            "hwnd": window.get("hwnd"),
            "pid": window.get("pid"),
            "process": window.get("process", ""),
            "class_name": window.get("class_name", ""),
            "title": window.get("title", ""),
        })
    return result


def _make_screenshot_path(out_dir: Path, prefix: str) -> Path:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe_prefix = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in prefix) or "probe"
    return (out_dir / f"{safe_prefix}-{stamp}.png").resolve()


def _try_screenshot(
    backend: "Win32Backend",
    out_dir: Path,
    prefix: str,
    hwnd: int | None = None,
) -> tuple[str | None, str | None]:
    """Снять только целевое окно; снимка всего экрана/foreground здесь нет.

    hwnd обязателен: для unknown-modal это окно диалога Unity, для dismissed-safe —
    снимаемый диалог, для timeout — выбранное окно Unity. Если цель не выбрана,
    возвращаем ошибку, а не подменяем улику чужим окном на переднем плане.
    """
    if hwnd is None:
        return None, "не выбрано целевое окно для адресного снимка (снимок экрана запрещён)"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = _make_screenshot_path(out_dir, prefix)
        backend.screenshot(path, int(hwnd))
        return str(path), None
    except Exception as exc:  # noqa: BLE001 - снимок не должен маскировать сам блокер
        return None, str(exc)


class Win32Backend:
    """Тонкая обёртка над Win32. Тесты подменяют её, CLI создаёт эту."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise GuardError("blocker_guard поддерживает только Windows")
        from ctypes import wintypes

        self._wt = wintypes
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._process_names: dict[int, str] = {}
        self._setup_prototypes()

    def _setup_prototypes(self) -> None:
        wt = self._wt
        u = self._user32
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        u.EnumWindows.argtypes = [enum_proc, wt.LPARAM]
        u.EnumWindows.restype = wt.BOOL
        u.EnumChildWindows.argtypes = [wt.HWND, enum_proc, wt.LPARAM]
        u.EnumChildWindows.restype = wt.BOOL
        u.IsWindowVisible.argtypes = [wt.HWND]
        u.IsWindowVisible.restype = wt.BOOL
        u.IsWindowEnabled.argtypes = [wt.HWND]
        u.IsWindowEnabled.restype = wt.BOOL
        u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        u.GetWindowThreadProcessId.restype = wt.DWORD
        u.GetDlgCtrlID.argtypes = [wt.HWND]
        u.GetDlgCtrlID.restype = ctypes.c_int
        u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u.PostMessageW.restype = wt.BOOL
        k = self._kernel32
        k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        k.OpenProcess.restype = wt.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            wt.LPWSTR,
            ctypes.POINTER(wt.DWORD),
        ]
        k.QueryFullProcessImageNameW.restype = wt.BOOL
        k.CloseHandle.argtypes = [wt.HANDLE]
        k.CloseHandle.restype = wt.BOOL

    def _window_text(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(1024)
        self._user32.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value

    def _class_name(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, buf, len(buf))
        return buf.value

    def _pid_of(self, hwnd: int) -> int:
        pid = self._wt.DWORD(0)
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def process_name(self, pid: int) -> str:
        if pid in self._process_names:
            return self._process_names[pid]
        name = ""
        handle = self._kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = self._wt.DWORD(len(buf))
                if self._kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                    name = Path(buf.value).name
            finally:
                self._kernel32.CloseHandle(handle)
        self._process_names[pid] = name
        return name

    def list_windows(self) -> list[dict[str, Any]]:
        windows: list[dict[str, Any]] = []
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, self._wt.HWND, self._wt.LPARAM)

        def visit(hwnd: int, _lparam: int) -> bool:
            if not self._user32.IsWindowVisible(hwnd):
                return True
            pid = self._pid_of(hwnd)
            windows.append({
                "hwnd": int(hwnd),
                "pid": pid,
                "process": self.process_name(pid),
                "class_name": self._class_name(hwnd),
                "title": self._window_text(hwnd),
            })
            return True

        self._user32.EnumWindows(callback_type(visit), 0)
        return windows

    def controls(self, hwnd: int) -> list[dict[str, Any]]:
        children: list[dict[str, Any]] = []
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, self._wt.HWND, self._wt.LPARAM)

        def visit(child: int, _lparam: int) -> bool:
            if not self._user32.IsWindowVisible(child):
                return True
            children.append({
                "hwnd": int(child),
                "id": int(self._user32.GetDlgCtrlID(child)),
                "class_name": self._class_name(child),
                "text": self._window_text(child),
                "enabled": bool(self._user32.IsWindowEnabled(child)),
            })
            return True

        self._user32.EnumChildWindows(hwnd, callback_type(visit), 0)
        return children

    def click_button(self, dialog_hwnd: int, button: dict[str, Any]) -> bool:
        control_id = int(button.get("id", 0))
        button_hwnd = int(button["hwnd"])
        if control_id:
            return bool(self._user32.PostMessageW(
                dialog_hwnd, WM_COMMAND, control_id & 0xFFFF, button_hwnd,
            ))
        return bool(self._user32.PostMessageW(button_hwnd, BM_CLICK, 0, 0))

    def is_visible(self, hwnd: int) -> bool:
        return bool(self._user32.IsWindowVisible(hwnd))

    def foreground(self) -> int:
        """HWND окна, которое сейчас в фокусе ОС (переиспользуем unity_guard)."""
        import unity_guard

        return int(unity_guard.foreground())

    def screenshot(self, path: Path, hwnd: int | None = None) -> None:
        """Снять содержимое конкретного HWND через PrintWindow, не активируя его.

        PrintWindow просит окно нарисовать себя в переданный DC. Он не меняет
        foreground, z-order, видимость и не использует OS-ввод. GetWindowRect +
        PrintWindow работают для перекрытого диалога, поэтому улика остаётся уликой
        именно Unity, даже если пользователь работает в другом приложении.
        """
        if hwnd is None:
            raise GuardError("адресный снимок требует HWND целевого окна")
        script = r"""
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BlockerWindowCapture {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
}
"@
[void][BlockerWindowCapture]::SetProcessDPIAware()
$hwnd = [IntPtr]([long]$env:BLOCKER_GUARD_HWND)
if (-not [BlockerWindowCapture]::IsWindow($hwnd) -or -not [BlockerWindowCapture]::IsWindowVisible($hwnd)) {
    throw 'целевое окно больше не существует или не видимо'
}
$rect = New-Object BlockerWindowCapture+RECT
if (-not [BlockerWindowCapture]::GetWindowRect($hwnd, [ref]$rect)) {
    throw 'GetWindowRect не вернул границы целевого окна'
}
$width = [int]($rect.Right - $rect.Left)
$height = [int]($rect.Bottom - $rect.Top)
if ($width -le 0 -or $height -le 0) { throw 'у целевого окна нулевой размер' }
$bitmap = New-Object System.Drawing.Bitmap $width, $height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$hdc = $graphics.GetHdc()
try {
    $printed = [BlockerWindowCapture]::PrintWindow($hwnd, $hdc, 2)
    if (-not $printed) { $printed = [BlockerWindowCapture]::PrintWindow($hwnd, $hdc, 0) }
} finally {
    $graphics.ReleaseHdc($hdc)
}
if (-not $printed) {
    $graphics.Dispose()
    $bitmap.Dispose()
    throw 'PrintWindow не смог снять целевое окно'
}
try {
    $bitmap.Save($env:BLOCKER_GUARD_SCREENSHOT, [System.Drawing.Imaging.ImageFormat]::Png)
} finally {
    $graphics.Dispose()
    $bitmap.Dispose()
}
"""
        env = os.environ.copy()
        env["BLOCKER_GUARD_SCREENSHOT"] = str(path)
        env["BLOCKER_GUARD_HWND"] = str(int(hwnd))
        try:
            proc = subprocess.run(
                [
                    "powershell", "-NoProfile", "-NonInteractive", "-STA", "-WindowStyle", "Hidden",
                    "-Command", script,
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GuardError(f"не удалось снять скриншот: {exc}") from exc
        if proc.returncode != 0 or not path.is_file() or path.stat().st_size == 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise GuardError(f"снимок окна не создан: {detail[-800:]}")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive_scene_backups(project_path: Path, out_dir: Path) -> tuple[bool, dict[str, Any]]:
    """Сохранить Temp/__Backupscenes как evidence до отказа от recovery.

    Unity держит аварийные бэкапы сцены в Temp/__Backupscenes и после падения
    показывает «Recovering Scene Backups». Перед нажатием No копируем весь
    каталог в Logs/blockers/scene-backups-<время>, сверяем SHA-256 каждого файла
    и пишем manifest.json. Исходный Temp не удаляем. Если каталога нет, он пуст,
    копирование или проверка не удались — возвращаем allowed=false: без
    сохранённой улики автоматически отказываться от recovery нельзя.
    """
    project = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    source = project / "Temp" / "__Backupscenes"
    base: dict[str, Any] = {
        "allowed": False,
        "archived": False,
        "verified": False,
        "source": str(source),
    }
    if not source.is_dir():
        return False, {**base, "reason": "Temp/__Backupscenes не найден: нечего сохранить как evidence"}
    files = sorted(path for path in source.rglob("*") if path.is_file())
    if not files:
        return False, {**base, "reason": "Temp/__Backupscenes пуст: нечего сохранить как evidence"}

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    destination = out_dir / f"scene-backups-{stamp}"
    staging = out_dir / f".scene-backups-{stamp}.tmp"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, staging, copy_function=shutil.copy2)
        records: list[dict[str, Any]] = []
        total_bytes = 0
        for original in files:
            relative = original.relative_to(source)
            copied = staging / relative
            if not copied.is_file():
                raise OSError(f"в копии нет файла {relative.as_posix()}")
            source_sha = _sha256_file(original)
            copied_sha = _sha256_file(copied)
            if source_sha != copied_sha:
                raise OSError(f"SHA-256 копии не совпал: {relative.as_posix()}")
            size = copied.stat().st_size
            total_bytes += size
            records.append({
                "path": relative.as_posix(),
                "bytes": size,
                "sha256": copied_sha,
            })
        manifest = destination / "manifest.json"
        # Манифест пишем в staging до атомарного переименования каталога.
        (staging / "manifest.json").write_text(json.dumps({
            "source": str(source),
            "archivedAt": _now(),
            "files": records,
            "totalBytes": total_bytes,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(staging, destination)
    except Exception as exc:  # noqa: BLE001 - отказ архивации должен вернуть блокер, а не упасть
        try:
            if staging.exists():
                shutil.rmtree(staging)
        except OSError:
            pass
        return False, {**base, "reason": f"не удалось сохранить Temp/__Backupscenes: {exc}", "error": str(exc)}

    return True, {
        "allowed": True,
        "archived": True,
        "verified": True,
        "source": str(source),
        "destination": str(destination),
        "manifest": str(manifest),
        "files": records,
        "fileCount": len(records),
        "totalBytes": total_bytes,
    }


def _resolve_unity_cli(explicit: str | None) -> str:
    if explicit:
        return explicit
    found = shutil.which("unity")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Unity" / "bin" / "unity.exe"
        if candidate.is_file():
            return str(candidate)
    raise GuardError("Unity CLI не найден: добавь unity в PATH или передай --unity-cli")


def _unity_ready(project_path: Path, unity_cli: str) -> tuple[bool, dict[str, Any]]:
    cmd = [
        unity_cli, "command", "qa status",
        "--project-path", str(project_path),
        "--timeout", "8", "--json",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
        )
    except subprocess.TimeoutExpired:
        return False, {"reason": "unity CLI не ответил за 15 с"}
    except OSError as exc:
        return False, {"reason": f"unity CLI не запустился: {exc}"}
    text = (proc.stdout or "").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        detail = (proc.stderr or text or "").strip()[-400:]
        return False, {"reason": "ответ unity CLI не JSON", "detail": detail}
    if payload.get("success") is True and payload.get("data", {}).get("success") is True:
        return True, {"command": "qa status", "result": payload.get("data", {}).get("result")}
    errors = payload.get("errors") or []
    message = "; ".join(str(item.get("message", item)) for item in errors)[:500]
    return False, {"reason": message or "qa status недоступен"}


def _ci_get(mapping: object, name: str) -> Any:
    """Поле объекта без учёта регистра: Pipeline отдаёт playMode/PlayMode."""
    if not isinstance(mapping, dict):
        return None
    for key, value in mapping.items():
        if isinstance(key, str) and key.lower() == name.lower():
            return value
    return None


def _scene_dirty(status: dict[str, Any]) -> bool | None:
    """Явное состояние сцены из editor status или None, если поле не отдано."""
    for name in ("sceneDirty", "isSceneDirty", "sceneIsDirty", "activeSceneDirty", "dirtyScene"):
        value = _ci_get(status, name)
        if isinstance(value, bool):
            return value
    for name in ("allScenesSaved", "scenesSaved", "isSceneSaved"):
        value = _ci_get(status, name)
        if isinstance(value, bool):
            return not value
    for name in ("dirtyScenes", "unsavedScenes", "modifiedScenes"):
        value = _ci_get(status, name)
        if isinstance(value, list):
            return len(value) > 0
    return None


def _prefab_stage_open(status: dict[str, Any]) -> bool | None:
    for name in ("prefabStageOpen", "isPrefabStageOpen", "inPrefabStage", "prefabStageDirty"):
        value = _ci_get(status, name)
        if isinstance(value, bool):
            return value
    value = _ci_get(status, "prefabStage")
    if isinstance(value, bool):
        return value
    if isinstance(value, (dict, list, str)):
        return bool(value)
    return None


def scene_clean_proof(status: dict[str, Any] | None) -> tuple[bool, dict[str, Any]]:
    """Можно ли нажимать Reload: только при подтверждённо чистой/подготовленной сцене.

    Вызывается перед кликом по Reload (в unity-wait/watch с --allow-scene-reload).
    Если editor status не отдаёт sceneDirty или редактор в PlayMode/компиляции —
    Reload запрещён: лучше остановиться с артефактом, чем потерять правки.
    """
    if not isinstance(status, dict):
        return False, {"allowed": False, "reason": "editor status не вернул объект"}
    state = str(_ci_get(status, "status") or "").strip().lower()
    busy_reason = str(_ci_get(status, "busyReason") or "").strip().lower()
    play_mode = str(_ci_get(status, "playMode") or "").strip().lower()
    dialog_open = state == "blocked_by_dialog" or busy_reason == "blocked_by_dialog"

    info: dict[str, Any] = {
        "allowed": False,
        "status": state or None,
        "playMode": play_mode or None,
        "compiling": _ci_get(status, "compiling"),
        "domainReloadInProgress": _ci_get(status, "domainReloadInProgress"),
        "sceneDirty": _scene_dirty(status),
        "dialogOpen": dialog_open,
    }
    if state not in ("ready", "blocked_by_dialog"):
        return False, {**info, "reason": f"редактор не готов: status={state or '?'}"}
    if busy_reason not in ("", "blocked_by_dialog"):
        return False, {**info, "reason": f"редактор занят: busyReason={busy_reason}"}
    if play_mode != "stopped":
        return False, {**info, "reason": f"редактор не в stopped Play Mode: playMode={play_mode or '?'}"}
    if _ci_get(status, "compiling") is True:
        return False, {**info, "reason": "редактор компилируется (compiling=true)"}
    if _ci_get(status, "domainReloadInProgress") is True:
        return False, {**info, "reason": "идёт domain reload"}
    if _prefab_stage_open(status) is True:
        return False, {**info, "reason": "открыт Prefab Stage"}
    dirty = _scene_dirty(status)
    if dirty is None:
        return False, {
            **info,
            "reason": "editor status не отдаёт sceneDirty: чистота сцены не подтверждена",
        }
    if dirty:
        return False, {**info, "reason": "сцена dirty: Reload может потерять несохранённые правки"}
    return True, {**info, "allowed": True, "sceneDirty": False}


def _scene_clean_check(project_path: Path, unity_cli: str) -> tuple[bool, dict[str, Any]]:
    """Проверить чистоту сцены через живой editor status (для --allow-scene-reload)."""
    try:
        import gate  # общий разбор CLI-ответов Pipeline; импорт ленивый

        outcome = gate.cli_call(unity_cli, project_path, ["editor", "status"])
    except Exception as exc:  # noqa: BLE001 — проверка не должна ронять сторож
        return False, {"allowed": False, "reason": f"editor status не выполнен: {exc}"}
    if outcome.get("no_editor"):
        return False, {
            "allowed": False,
            "reason": outcome.get("error") or "editor status не видит живой редактор",
        }
    status = gate.find_dict(outcome, gate.is_editor_status)
    if status is None:
        return False, {
            "allowed": False,
            "reason": outcome.get("error") or "editor status не вернул статус",
        }
    return scene_clean_proof(status)


def _check_safe_preconditions(
    safe: list[dict[str, Any]],
    scene_reload_check: Callable[[], tuple[bool, dict[str, Any]]] | None,
    scene_backup_archiver: Callable[[], tuple[bool, dict[str, Any]]] | None,
) -> dict[str, Any] | None:
    """Проверить все предусловия безопасных кликов до первого нажатия.

    Возвращает описание первого отказа или None. Для recovery-правила заранее
    вызывает архиватор: нельзя нажать No, не сохранив Temp/__Backupscenes.
    Успешная улика прикрепляется к item["backup_evidence"] для incidents/JSONL.
    """
    for item in safe:
        rule = item["rule"]
        if rule.get("requires_clean_scene"):
            if scene_reload_check is None:
                allowed, info = False, {
                    "allowed": False,
                    "reason": "нет проверки чистоты сцены (scene_reload_check)",
                }
            else:
                allowed, info = scene_reload_check()
            if not allowed:
                return {
                    "item": item,
                    "reason": "scene-reload-not-allowed",
                    "clean_check": info,
                }
        if rule.get("evidence") == SCENE_BACKUP_EVIDENCE:
            if scene_backup_archiver is None:
                allowed, info = False, {
                    "allowed": False,
                    "archived": False,
                    "reason": "нет архиватора Temp/__Backupscenes (scene_backup_archiver)",
                }
            else:
                try:
                    allowed, info = scene_backup_archiver()
                except Exception as exc:  # noqa: BLE001 - ошибка архивации = отказ, не клик
                    allowed, info = False, {
                        "allowed": False,
                        "archived": False,
                        "reason": f"архивация Temp/__Backupscenes упала: {exc}",
                    }
            if not allowed:
                return {
                    "item": item,
                    "reason": "scene-backup-archive-failed",
                    "backup_check": info,
                }
            item["backup_evidence"] = info
    return None


def wait_for_unity(
    backend: Any,
    ready: Callable[[], tuple[bool, dict[str, Any]]],
    out_dir: Path,
    *,
    timeout: float = 900.0,
    interval: float = 10.0,
    rules: Sequence[dict[str, Any]] = SAFE_DIALOG_RULES,
    scene_reload_check: Callable[[], tuple[bool, dict[str, Any]]] | None = None,
    scene_backup_archiver: Callable[[], tuple[bool, dict[str, Any]]] | None = None,
    max_safe_attempts: int = 3,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """Ждать готовности Unity, снимая только безопасные модалки.

    Возвращает (код выхода, JSON-полезная нагрузка). Реальная сеть/CLI/часы
    передаются снаружи, поэтому логика проверяется без живого редактора.
    """
    started = clock()
    deadline = started + float(timeout)
    incidents: list[dict[str, Any]] = []
    safe_clicks: dict[int, int] = {}
    last_ready: dict[str, Any] = {}

    def blocked(
        unknown: list[dict[str, Any]],
        reason: str,
        code: int = 2,
        clean_check: dict[str, Any] | None = None,
        backup_check: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        first = unknown[0]
        target_hwnd = int(first["window"]["hwnd"])
        screenshot, screenshot_error = _try_screenshot(
            backend, out_dir, "unknown-modal", target_hwnd,
        )
        payload = {
            "ok": False,
            "status": "blocked",
            "reason": reason,
            "at": _now(),
            "window": {
                **first["window"],
                "controls": first.get("controls", []),
            },
            "dialogs": [
                {
                    key: item[key]
                    for key in ("window", "controls", "recognized", "hint")
                    if key in item
                }
                for item in unknown
            ],
            "screenshot": screenshot,
            "screenshot_error": screenshot_error,
            "screenshot_hwnd": target_hwnd,
            "incidents": incidents,
            "last_ready": last_ready,
            "waited_seconds": round(clock() - started, 1),
        }
        if clean_check is not None:
            payload["clean_check"] = clean_check
        if backup_check is not None:
            payload["backup_check"] = backup_check
        if any(item.get("recognized") == "scene-reload" for item in unknown):
            payload["scene_reload"] = {"recognized": True, "hint": SCENE_RELOAD_HINT}
        return code, payload

    while True:
        windows = [window for window in backend.list_windows() if _is_unity_window(window)]
        safe, unknown = classify_dialogs(windows, backend.controls, rules)

        if unknown:
            return blocked(unknown, "unknown-modal")

        if safe:
            exhausted = [
                _unknown_dialog(item["window"], backend.controls(int(item["window"]["hwnd"])))
                for item in safe
                if safe_clicks.get(int(item["window"]["hwnd"]), 0) >= max_safe_attempts
            ]
            if exhausted:
                return blocked(exhausted, "dismiss-retry-limit")

            # Все предусловия (чистая сцена для Reload, архив recovery-бэкапов) —
            # до любого клика: нельзя снять часть диалогов, а потом отказаться.
            refusal = _check_safe_preconditions(
                safe, scene_reload_check, scene_backup_archiver,
            )
            if refusal is not None:
                item = refusal["item"]
                hwnd = int(item["window"]["hwnd"])
                refused = _unknown_dialog(item["window"], backend.controls(hwnd))
                return blocked(
                    [refused],
                    refusal["reason"],
                    clean_check=refusal.get("clean_check"),
                    backup_check=refusal.get("backup_check"),
                )

            for item in safe:
                window = item["window"]
                hwnd = int(window["hwnd"])
                screenshot, screenshot_error = _try_screenshot(
                    backend, out_dir, "dismissed-safe-dialog", hwnd,
                )
                clicked = bool(backend.click_button(hwnd, item["button"]))
                safe_clicks[hwnd] = safe_clicks.get(hwnd, 0) + 1
                incident = {
                    "at": _now(),
                    "action": "dismissed-safe",
                    "window": window.get("title", ""),
                    "button": item["button"].get("text", ""),
                    "rule_risk": item["rule"].get("risk"),
                    "screenshot": screenshot,
                    "screenshot_error": screenshot_error,
                    "screenshot_hwnd": hwnd,
                    "clicked": clicked,
                }
                if item.get("backup_evidence") is not None:
                    incident["backup_evidence"] = item["backup_evidence"]
                incidents.append(incident)
                if not clicked:
                    return blocked(
                        [{"window": window, "controls": backend.controls(hwnd)}],
                        "dismiss-click-failed",
                    )
            sleep(max(0.1, min(interval, 5.0)))
            continue

        ready_ok, ready_info = ready()
        last_ready = ready_info
        if ready_ok:
            return 0, {
                "ok": True,
                "status": "ready",
                "at": _now(),
                "ready": ready_info,
                "incidents": incidents,
                "waited_seconds": round(clock() - started, 1),
            }
        if clock() >= deadline:
            all_windows = backend.list_windows()
            targets = [window for window in all_windows if _is_unity_window(window)]
            targets.sort(key=lambda window: 0 if window.get("class_name") == DIALOG_CLASS else 1)
            timeout_target = targets[0] if targets else None
            screenshot, screenshot_error = _try_screenshot(
                backend,
                out_dir,
                "unity-timeout",
                int(timeout_target["hwnd"]) if timeout_target is not None else None,
            )
            return 3, {
                "ok": False,
                "status": "timeout",
                "reason": "Unity QA Bridge не ответил за отведённое время",
                "at": _now(),
                "last_ready": last_ready,
                "windows": _safe_windows_for_report(all_windows),
                "screenshot": screenshot,
                "screenshot_error": screenshot_error,
                "screenshot_hwnd": int(timeout_target["hwnd"]) if timeout_target is not None else None,
                "incidents": incidents,
                "waited_seconds": round(clock() - started, 1),
            }
        sleep(max(0.1, min(interval, max(0.1, deadline - clock()))))


class EventLog:
    """JSONL-лог событий watch: пишется построчно, чтобы не потерять след при сбое."""

    def __init__(self, out_dir: Path, prefix: str = "watch") -> None:
        out_dir = Path(out_dir)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise GuardError(f"не удалось создать каталог логов {out_dir}: {exc}") from exc
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.path = (out_dir / f"{prefix}-events-{stamp}.jsonl").resolve()
        self.events: list[dict[str, Any]] = []
        self.error: str | None = None
        try:
            self.path.touch()
        except OSError as exc:
            raise GuardError(f"не удалось создать JSON-лог {self.path}: {exc}") from exc

    def add(self, event: dict[str, Any]) -> dict[str, Any]:
        record = {"at": _now(), **event}
        self.events.append(record)
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.error = str(exc)
        return record


def watch_dialogs(
    backend: Any,
    out_dir: Path,
    *,
    timeout: float = 300.0,
    interval: float = 1.0,
    rules: Sequence[dict[str, Any]] = SAFE_DIALOG_RULES,
    scene_reload_check: Callable[[], tuple[bool, dict[str, Any]]] | None = None,
    scene_backup_archiver: Callable[[], tuple[bool, dict[str, Any]]] | None = None,
    max_safe_attempts: int = 3,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """Циклически смотреть за модалками Unity, снимая только разрешённые.

    * известные безопасные диалоги (URP -> OK; Recovering Scene Backups -> архив
      Temp/__Backupscenes и No) снимаются, счётчик попыток не даёт закликивать
      неисчезающий диалог;
    * Reload внешних изменений сцены — только если правило подключено и
      scene_reload_check подтверждает чистую сцену;
    * неизвестный диалог не нажимается: скриншот + JSONL-лог + код 2;
    * смена OS-фокуса только фиксируется событием focus-changed: сторож не
      активирует окна и не возвращает фокус (это запрещено);
    * по таймауту без блокеров — успешное завершение (0), лог остаётся.
    """
    out_dir = Path(out_dir)
    log = EventLog(out_dir)
    started = clock()
    deadline = started + float(timeout)
    incidents: list[dict[str, Any]] = []
    safe_clicks: dict[int, int] = {}
    last_foreground: int | None = None

    log.add({
        "event": "watch-started",
        "timeout": float(timeout),
        "interval": float(interval),
        "rules": [
            str(rule.get("risk") or rule.get("title_contains") or rule.get("control_contains") or "?")
            for rule in rules
        ],
    })

    def focus_current() -> int | None:
        try:
            value = int(backend.foreground())
        except Exception:  # noqa: BLE001 — фокус не должен ломать сторож
            return None
        return value or None

    def window_title(windows: Sequence[dict[str, Any]], hwnd: int | None) -> str:
        if hwnd is None:
            return ""
        for window in windows:
            if int(window.get("hwnd", -1)) == int(hwnd):
                return str(window.get("title", ""))
        return ""

    def base_result(status: str, ok: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": ok,
            "status": status,
            "at": _now(),
            "incidents": incidents,
            "events": log.events,
            "event_log": str(log.path),
            "waited_seconds": round(clock() - started, 1),
        }
        if log.error:
            payload["event_log_error"] = log.error
        return payload

    last_foreground = focus_current()
    while True:
        all_windows = backend.list_windows()
        windows = [window for window in all_windows if _is_unity_window(window)]
        safe, unknown = classify_dialogs(windows, backend.controls, rules)
        current_focus = focus_current()
        if current_focus is not None and current_focus != last_foreground:
            event = log.add({
                "event": "focus-changed",
                "from_hwnd": last_foreground,
                "to_hwnd": current_focus,
                "to_title": window_title(all_windows, current_focus),
            })
            incidents.append(event)
            last_foreground = current_focus

        if unknown:
            first = unknown[0]
            target_hwnd = int(first["window"]["hwnd"])
            screenshot, screenshot_error = _try_screenshot(
                backend, out_dir, "watch-unknown", target_hwnd,
            )
            event = log.add({
                "event": "unknown-modal",
                "window": first["window"],
                "controls": first.get("controls", []),
                "recognized": first.get("recognized"),
                "screenshot": screenshot,
                "screenshot_error": screenshot_error,
                "screenshot_hwnd": target_hwnd,
            })
            incidents.append(event)
            payload = base_result("blocked", False)
            payload.update({
                "reason": "unknown-modal",
                "window": {
                    **first["window"],
                    "controls": first.get("controls", []),
                },
                "dialogs": [
                    {
                        key: item[key]
                        for key in ("window", "controls", "recognized", "hint")
                        if key in item
                    }
                    for item in unknown
                ],
                "windows": _safe_windows_for_report(backend.list_windows()),
                "screenshot": screenshot,
                "screenshot_error": screenshot_error,
                "screenshot_hwnd": target_hwnd,
            })
            if any(item.get("recognized") == "scene-reload" for item in unknown):
                payload["scene_reload"] = {"recognized": True, "hint": SCENE_RELOAD_HINT}
            return 2, payload

        if safe:
            exhausted = [
                item for item in safe
                if safe_clicks.get(int(item["window"]["hwnd"]), 0) >= max_safe_attempts
            ]
            if exhausted:
                item = exhausted[0]
                hwnd = int(item["window"]["hwnd"])
                screenshot, screenshot_error = _try_screenshot(
                    backend, out_dir, "watch-retry-limit", hwnd,
                )
                event = log.add({
                    "event": "dismiss-retry-limit",
                    "window": item["window"].get("title", ""),
                    "hwnd": hwnd,
                    "screenshot": screenshot,
                    "screenshot_error": screenshot_error,
                    "screenshot_hwnd": hwnd,
                })
                incidents.append(event)
                payload = base_result("blocked", False)
                payload.update({
                    "reason": "dismiss-retry-limit",
                    "window": {
                        **item["window"],
                        "controls": backend.controls(hwnd),
                    },
                    "screenshot": screenshot,
                    "screenshot_error": screenshot_error,
                    "screenshot_hwnd": hwnd,
                })
                return 2, payload

            refusal = _check_safe_preconditions(
                safe, scene_reload_check, scene_backup_archiver,
            )
            if refusal is not None:
                item = refusal["item"]
                reason = refusal["reason"]
                window = item["window"]
                hwnd = int(window["hwnd"])
                screenshot_prefix = (
                    "watch-backup-archive-refused"
                    if reason == "scene-backup-archive-failed"
                    else "watch-reload-refused"
                )
                screenshot, screenshot_error = _try_screenshot(
                    backend, out_dir, screenshot_prefix, hwnd,
                )
                if reason == "scene-reload-not-allowed":
                    event = log.add({
                        "event": "scene-reload-refused",
                        "window": window,
                        "controls": backend.controls(hwnd),
                        "clean_check": refusal.get("clean_check"),
                        "screenshot": screenshot,
                        "screenshot_error": screenshot_error,
                        "screenshot_hwnd": hwnd,
                    })
                    incidents.append(event)
                    payload = base_result("blocked", False)
                    payload.update({
                        "reason": reason,
                        "window": {**window, "controls": backend.controls(hwnd)},
                        "clean_check": refusal.get("clean_check"),
                        "scene_reload": {"recognized": True, "hint": SCENE_RELOAD_HINT},
                        "screenshot": screenshot,
                        "screenshot_error": screenshot_error,
                        "screenshot_hwnd": hwnd,
                    })
                else:
                    event = log.add({
                        "event": "scene-backup-archive-refused",
                        "window": window,
                        "controls": backend.controls(hwnd),
                        "backup_check": refusal.get("backup_check"),
                        "screenshot": screenshot,
                        "screenshot_error": screenshot_error,
                        "screenshot_hwnd": hwnd,
                    })
                    incidents.append(event)
                    payload = base_result("blocked", False)
                    payload.update({
                        "reason": reason,
                        "window": {**window, "controls": backend.controls(hwnd)},
                        "backup_check": refusal.get("backup_check"),
                        "screenshot": screenshot,
                        "screenshot_error": screenshot_error,
                        "screenshot_hwnd": hwnd,
                    })
                return 2, payload

            for item in safe:
                window = item["window"]
                hwnd = int(window["hwnd"])
                screenshot, screenshot_error = _try_screenshot(
                    backend, out_dir, "watch-dismissed-safe", hwnd,
                )
                clicked = bool(backend.click_button(hwnd, item["button"]))
                safe_clicks[hwnd] = safe_clicks.get(hwnd, 0) + 1
                event = log.add({
                    "event": "dismissed-safe",
                    "window": window.get("title", ""),
                    "hwnd": hwnd,
                    "button": item["button"].get("text", ""),
                    "rule_risk": item["rule"].get("risk"),
                    "screenshot": screenshot,
                    "screenshot_error": screenshot_error,
                    "screenshot_hwnd": hwnd,
                    "clicked": clicked,
                })
                if item.get("backup_evidence") is not None:
                    event["backup_evidence"] = item["backup_evidence"]
                incidents.append(event)
                if not clicked:
                    payload = base_result("blocked", False)
                    payload.update({
                        "reason": "dismiss-click-failed",
                        "window": {
                            **window,
                            "controls": backend.controls(hwnd),
                        },
                        "screenshot": screenshot,
                        "screenshot_error": screenshot_error,
                        "screenshot_hwnd": hwnd,
                    })
                    return 2, payload
            sleep(max(0.1, min(interval, 5.0)))
            continue

        # Диалоги ушли: счётчик попыток относится к конкретному появлению окна, а не к
        # переиспользованному Windows HWND в далёком будущем.
        safe_clicks.clear()
        if clock() >= deadline:
            log.add({
                "event": "watch-completed",
                "dismissed": sum(1 for event in incidents if event.get("event") == "dismissed-safe"),
            })
            return 0, base_result("completed", True)
        sleep(max(0.05, min(interval, max(0.0, deadline - clock()))))


def _emit(payload: dict[str, Any]) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _filter_windows(windows: Sequence[dict[str, Any]], process: str | None) -> list[dict[str, Any]]:
    if not process:
        return list(windows)
    needle = process.casefold()
    return [
        window for window in windows
        if needle in str(window.get("process", "")).casefold()
        or needle == str(window.get("pid", ""))
    ]


def _dialog_report(windows: Sequence[dict[str, Any]], controls_for: Callable[[int], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    result = []
    for window in windows:
        if window.get("class_name") != DIALOG_CLASS:
            continue
        result.append({
            "hwnd": window.get("hwnd"),
            "pid": window.get("pid"),
            "process": window.get("process", ""),
            "title": window.get("title", ""),
            "class_name": window.get("class_name", ""),
            "controls": controls_for(int(window["hwnd"])),
        })
    return result


def cmd_probe(args: argparse.Namespace) -> int:
    backend = Win32Backend()
    windows = _filter_windows(backend.list_windows(), args.process)
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else Path(tempfile.gettempdir()) / "dsh-blockers"
    # Снимаем именно окно выбранного процесса: диалог, если он есть, иначе первое
    # видимое окно. Foreground/рабочий стол вообще не используются как источник улики.
    capture_target = next(
        (window for window in windows if window.get("class_name") == DIALOG_CLASS),
        windows[0] if windows else None,
    )
    if args.no_screenshot:
        screenshot, screenshot_error = None, None
    elif capture_target is None:
        screenshot, screenshot_error = _try_screenshot(backend, out_dir, "probe", None)
    else:
        screenshot, screenshot_error = _try_screenshot(
            backend, out_dir, "probe", int(capture_target["hwnd"]),
        )
    payload = {
        "ok": True,
        "at": _now(),
        "platform": sys.platform,
        "process_filter": args.process,
        "screenshot": screenshot,
        "screenshot_error": screenshot_error,
        "screenshot_target": _safe_windows_for_report([capture_target])[0] if capture_target else None,
        "dialogs": _dialog_report(windows, backend.controls),
        "windows": _safe_windows_for_report(windows),
    }
    _emit(payload)
    return 0


def _visible_dialogs(backend: Win32Backend, title: str, process: str | None) -> list[dict[str, Any]]:
    windows = backend.list_windows()
    needle = title.casefold()
    result = []
    for window in windows:
        if window.get("class_name") != DIALOG_CLASS:
            continue
        if needle not in str(window.get("title", "")).casefold():
            continue
        if process and process.casefold() not in str(window.get("process", "")).casefold():
            continue
        result.append(window)
    return result


def cmd_dismiss(args: argparse.Namespace) -> int:
    if not args.confirm:
        _emit({
            "ok": False,
            "status": "confirmation-required",
            "message": "нужен --confirm: сними только диалог, который человек или ИИ уже признал безопасным",
        })
        return 2
    backend = Win32Backend()
    matches = _visible_dialogs(backend, args.title, args.process)
    candidates = []
    for window in matches:
        controls = backend.controls(int(window["hwnd"]))
        button = find_button(controls, args.button)
        candidates.append({"window": window, "button": button, "controls": controls})
    actionables = [item for item in candidates if item["button"] is not None]
    if len(actionables) != 1:
        _emit({
            "ok": False,
            "status": "ambiguous-or-missing",
            "reason": f"найдено диалогов: {len(matches)}, с кнопкой {args.button!r}: {len(actionables)}",
            "candidates": candidates,
        })
        return 2
    chosen = actionables[0]
    clicked = bool(backend.click_button(int(chosen["window"]["hwnd"]), chosen["button"]))
    time.sleep(0.5)
    payload = {
        "ok": clicked,
        "status": "clicked" if clicked else "click-failed",
        "at": _now(),
        "window": chosen["window"],
        "button": chosen["button"],
        "visible_after": backend.is_visible(int(chosen["window"]["hwnd"])),
    }
    _emit(payload)
    return 0 if clicked else 1


def cmd_unity_wait(args: argparse.Namespace) -> int:
    project = Path(args.project_path).expanduser().resolve()
    if not project.is_dir():
        raise GuardError(f"нет каталога проекта: {project}")
    cli = _resolve_unity_cli(args.unity_cli)
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else project / "Logs" / "blockers"
    backend = Win32Backend()
    rules = () if args.no_auto_safe else SAFE_DIALOG_RULES
    scene_reload_check = None
    if args.allow_scene_reload:
        rules = (*rules, *SCENE_RELOAD_RULES)
        scene_reload_check = lambda: _scene_clean_check(project, cli)
    code, payload = wait_for_unity(
        backend,
        lambda: _unity_ready(project, cli),
        out_dir,
        timeout=args.timeout,
        interval=args.interval,
        rules=rules,
        scene_reload_check=scene_reload_check,
        scene_backup_archiver=lambda: archive_scene_backups(project, out_dir),
    )
    _emit(payload)
    return code


def cmd_watch(args: argparse.Namespace) -> int:
    project = Path(args.project_path).expanduser().resolve()
    if not project.is_dir():
        raise GuardError(f"нет каталога проекта: {project}")
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else project / "Logs" / "blockers"
    rules = SAFE_DIALOG_RULES
    scene_reload_check = None
    if args.allow_scene_reload:
        cli = _resolve_unity_cli(args.unity_cli)
        rules = SAFE_DIALOG_RULES + SCENE_RELOAD_RULES
        scene_reload_check = lambda: _scene_clean_check(project, cli)
    backend = Win32Backend()
    code, payload = watch_dialogs(
        backend,
        out_dir,
        timeout=args.timeout,
        interval=args.interval,
        rules=rules,
        scene_reload_check=scene_reload_check,
        scene_backup_archiver=lambda: archive_scene_backups(project, out_dir),
    )
    _emit(payload)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Сторож модальных окон и зависших GUI-процессов")
    sub = parser.add_subparsers(dest="command", required=True)

    probe = sub.add_parser("probe", help="показать окна и сохранить снимок целевого окна")
    probe.add_argument("--process", help="фильтр по имени процесса (подстрока)")
    probe.add_argument("--out-dir", help="куда сохранить скриншот (по умолчанию %%TEMP%%/dsh-blockers)")
    probe.add_argument("--no-screenshot", action="store_true", help="не снимать окно")
    probe.set_defaults(func=cmd_probe)

    dismiss = sub.add_parser("dismiss", help="нажать кнопку в конкретном стандартном диалоге")
    dismiss.add_argument("--title", required=True, help="подстрока заголовка диалога")
    dismiss.add_argument("--button", required=True, help="точный текст кнопки (без регистра)")
    dismiss.add_argument("--process", help="ограничить процессом (подстрока)")
    dismiss.add_argument("--confirm", action="store_true", help="подтверждение намеренного действия")
    dismiss.set_defaults(func=cmd_dismiss)

    wait = sub.add_parser("unity-wait", help="ждать готовности живого Unity и снимать известные модалки")
    wait.add_argument("--project-path", default=".", help="корень Unity-проекта")
    wait.add_argument("--timeout", type=float, default=900.0, help="общий таймаут ожидания, с")
    wait.add_argument("--interval", type=float, default=10.0, help="пауза между проверками, с")
    wait.add_argument("--out-dir", help="куда сохранять скриншоты (по умолчанию <проект>/Logs/blockers)")
    wait.add_argument("--unity-cli", help="путь к unity.exe")
    wait.add_argument("--no-auto-safe", action="store_true", help="не нажимать даже известные безопасные кнопки")
    wait.add_argument(
        "--allow-scene-reload",
        action="store_true",
        help="разрешить Reload в диалоге внешних изменений сцены только при подтверждённо чистой сцене",
    )
    wait.set_defaults(func=cmd_unity_wait)

    watch = sub.add_parser("watch", help="цикл по модалкам Unity: безопасные снять, неизвестные зафиксировать")
    watch.add_argument("--project-path", default=".", help="корень Unity-проекта")
    watch.add_argument("--timeout", type=float, default=300.0, help="сколько следить за диалогами, с")
    watch.add_argument("--interval", type=float, default=1.0, help="пауза между проверками, с")
    watch.add_argument("--out-dir", help="куда сохранять скриншоты и JSONL-лог (по умолчанию <проект>/Logs/blockers)")
    watch.add_argument("--unity-cli", help="путь к unity.exe (нужен только для --allow-scene-reload)")
    watch.add_argument(
        "--allow-scene-reload",
        action="store_true",
        help="разрешить Reload внешних изменений сцены только при подтверждённо чистой сцене (editor status sceneDirty=false)",
    )
    watch.set_defaults(func=cmd_watch)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except GuardError as exc:
        _emit({"ok": False, "status": "error", "reason": str(exc)})
        return 4
    except KeyboardInterrupt:
        _emit({"ok": False, "status": "interrupted"})
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
