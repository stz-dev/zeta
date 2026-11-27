"""Запуск интерфейса: сервер + окно Edge/Chrome в режиме приложения (без адресной строки и вкладок)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

from ..controller import Controller
from ..core import ROOT
from .server import start_server

CANDIDATES = [
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
]
INSTANCE = ROOT / "data" / "instance.json"


def find_browser() -> str | None:
    for c in CANDIDATES:
        p = os.path.expandvars(c)
        if os.path.isfile(p):
            return p
    return shutil.which("msedge") or shutil.which("chrome")


def open_window(url: str, width: int = 1280, height: int = 840):
    """Открывает окно-приложение. -> Popen (процесс живёт, пока окно открыто) или None."""
    exe = find_browser()
    if not exe:
        return None
    profile = ROOT / "data" / "webprofile"        # свой профиль: отдельный процесс, не мешает обычному браузеру
    profile.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={width},{height}",
                             "--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble",
                             "--disable-features=Translate,msEdgeSidebarV2"])


def _running_instance() -> str | None:
    """Если Zeta уже запущена — её адрес (чтобы просто открыть второе окно, а не ещё одну копию)."""
    try:
        info = json.loads(INSTANCE.read_text(encoding="utf-8"))
        base = info["url"].split("?")[0]
        with urllib.request.urlopen(base + "api/ping", timeout=1.5) as r:
            if json.loads(r.read()).get("app") == "zeta":
                return info["url"]
    except Exception:  # noqa: BLE001
        pass
    return None


def run_web(no_window: bool = False, port: int = 0, tts: bool = True) -> None:
    existing = None if no_window else _running_instance()
    if existing:
        if not open_window(existing):
            webbrowser.open(existing)
        return
    controller = Controller(tts=tts)
    app, httpd, url = start_server(controller, port)
    controller._emit = app.broadcast
    controller.start_watcher()
    controller.prepare_voice()          # модели распознавания грузим сразу: клавиша работает ещё до открытия окна
    INSTANCE.parent.mkdir(exist_ok=True)
    INSTANCE.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
    if sys.stdout:
        print(f"Zeta: {url}", flush=True)
    try:
        if not no_window:
            proc = open_window(url)
            if proc is None:                      # нет Edge/Chrome — обычный браузер, закрытие вкладки определяем по SSE
                app.exit_when_closed = True
                webbrowser.open(url)
            else:
                threading.Thread(target=lambda: (proc.wait(), app.stop_event.set()), daemon=True).start()
        app.stop_event.wait()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            INSTANCE.unlink()
        except OSError:
            pass
        httpd.shutdown()
        os._exit(0)  # фоновые потоки (микрофон, таймеры) не должны держать процесс
