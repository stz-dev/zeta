"""Локальный веб-сервер интерфейса Zeta.

Слушает только 127.0.0.1. Защита от чужих сайтов и DNS-rebinding: случайный токен на каждый запуск
(в заголовке X-Zeta-Token), проверка Host и Origin. Страница открывается по адресу с ?t=<токен>.
События уходят в окно через Server-Sent Events (/api/events).
"""
from __future__ import annotations

import json
import mimetypes
import queue
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..core import FROZEN, RES, ROOT

STATIC = (RES / "zeta" / "web" / "static") if FROZEN else Path(__file__).parent / "static"
ASSETS = RES / "assets"
GRACE_SECONDS = 10          # сколько ждать переподключения окна, прежде чем считать, что его закрыли


class WebApp:
    """Состояние сервера: подписчики событий, токен, контроллер."""

    def __init__(self, token: str | None = None) -> None:
        self.token = token or secrets.token_urlsafe(24)
        self.controller = None
        self.subs: list[queue.Queue] = []
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.had_client = False
        self.exit_when_closed = False
        self.port = 0

    def broadcast(self, kind: str, **data) -> None:
        msg = json.dumps({"kind": kind, **data}, ensure_ascii=False, default=str)
        with self.lock:
            for q in self.subs:
                q.put(msg)

    def client_count(self) -> int:
        with self.lock:
            return len(self.subs)

    def _watch_close(self) -> None:
        time.sleep(GRACE_SECONDS)
        if self.exit_when_closed and self.client_count() == 0:
            self.stop_event.set()


class Handler(BaseHTTPRequestHandler):
    server_version = "Zeta"

    def log_message(self, *a) -> None:  # тихо
        pass

    @property
    def app(self) -> WebApp:
        return self.server.app

    # ---------- проверки ----------
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin in (f"http://127.0.0.1:{self.app.port}", f"http://localhost:{self.app.port}")

    def _token_ok(self, supplied: str | None) -> bool:
        return bool(supplied) and secrets.compare_digest(supplied, self.app.token)

    def _deny(self, code=403, msg="forbidden") -> None:
        self._json({"error": msg}, code)

    def _json(self, obj, code=200) -> None:
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path, ctype: str | None = None) -> None:
        if not path.is_file():
            return self._deny(404, "not found")
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # ---------- GET ----------
    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._deny()
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        path = url.path
        if path == "/":
            if not self._token_ok((qs.get("t") or [""])[0]):
                return self._deny()
            html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", self.app.token)
            data = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        elif path.startswith("/static/"):
            rel = path[len("/static/"):]
            target = (STATIC / rel).resolve()
            if STATIC.resolve() not in target.parents:
                return self._deny(404, "not found")
            self._file(target)
        elif path in ("/icon.png", "/favicon.ico"):
            self._file(ASSETS / "zeta.png", "image/png")
        elif path == "/api/ping":
            self._json({"ok": True, "app": "zeta"})
        elif path == "/api/state":
            if not self._token_ok(self.headers.get("X-Zeta-Token")):
                return self._deny()
            self._json(self.app.controller.state())
        elif path == "/api/events":
            if not self._token_ok((qs.get("t") or [""])[0]):
                return self._deny()
            self._events()
        else:
            self._deny(404, "not found")

    def _events(self) -> None:
        app = self.app
        q: queue.Queue = queue.Queue()
        with app.lock:
            app.subs.append(q)
        app.had_client = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        threading.Timer(0.6, lambda: app.controller and app.controller.startup_check()).start()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            while not app.stop_event.is_set():
                try:
                    msg = q.get(timeout=15)
                    self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with app.lock:
                if q in app.subs:
                    app.subs.remove(q)
            if app.exit_when_closed and app.client_count() == 0:
                threading.Thread(target=app._watch_close, daemon=True).start()

    # ---------- POST ----------
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if 0 < length <= 100_000 else b""      # тело читаем до проверок: иначе Windows рвёт соединение
        if not (self._host_ok() and self._origin_ok() and self._token_ok(self.headers.get("X-Zeta-Token"))):
            return self._deny()
        if length > 100_000:
            return self._deny(413, "too large")
        try:
            body = json.loads(raw or b"{}")
            result = self._route(urlparse(self.path).path, body)
            self._json(result if result is not None else {"ok": True})
        except (ValueError, KeyError, TypeError) as e:
            self._deny(400, str(e))
        except Exception as e:  # noqa: BLE001
            self._deny(500, str(e))

    def _route(self, path: str, b: dict):
        c = self.app.controller
        if path == "/api/submit":
            c.submit(str(b["text"]))
        elif path == "/api/mic":
            c.toggle_mic()
        elif path == "/api/ptt":
            if b["down"]:
                c.ptt_down()
            else:
                c.ptt_up(cancel=bool(b.get("cancel")))
        elif path == "/api/settings":
            return c.set_setting(b["key"], b["value"])
        elif path == "/api/plugin":
            c.toggle_plugin(str(b["name"]), bool(b["enabled"]))
        elif path == "/api/plugin/settings":
            c.plugin_settings(str(b["name"]), dict(b["values"]))
        elif path == "/api/plugins/reload":
            c.reload_plugins()
        elif path == "/api/plugins/new":
            return {"file": c.new_plugin()}
        elif path == "/api/plugin/spec":
            return {"spec": c.plugin_spec(str(b["name"]))}
        elif path == "/api/plugin/save":
            return c.plugin_save(b["spec"], b.get("original"))
        elif path == "/api/plugin/delete":
            c.plugin_delete(str(b["name"]))
        elif path == "/api/plugin/code":
            return {"file": c.plugin_to_python(str(b["name"]))}
        elif path == "/api/plugin/open":
            c.plugin_open_code(str(b["name"]))
        elif path == "/api/plugin/test":
            return c.plugin_test(b["spec"], str(b["phrase"]))
        elif path == "/api/apps/set":
            return c.apps_set(str(b["aliases"]), str(b["target"]), str(b.get("args", "")), b.get("old"))
        elif path == "/api/apps/delete":
            c.apps_delete(str(b["alias"]))
        elif path == "/api/apps/pick":
            return c.apps_pick()
        elif path == "/api/apps/scan":
            return {"apps": c.apps_scan()}
        elif path == "/api/apps/test":
            return c.apps_test(str(b["alias"]))
        elif path == "/api/open":
            c.open_path(str(b["what"]))
        elif path == "/api/ask-download":
            c.ask_download(list(b["ids"]))
        elif path == "/api/download":
            c.download(list(b["ids"]), str(b.get("then", "")))
        elif path == "/api/download/decline":
            c.decline_download(list(b["ids"]))
        elif path == "/api/download/cancel":
            c.cancel_download()
        elif path == "/api/chat/clear":
            c.clear_chat()
        elif path == "/api/tts/say":
            c.say_text(str(b["text"])[:600])
        elif path == "/api/tts/stop":
            c.stop_speaking()
        elif path == "/api/tts/preview":
            c.preview_voice()
        elif path == "/api/memory/profile":
            c.memory_set_profile(str(b["key"]), str(b["value"]))
        elif path == "/api/memory/add":
            c.memory_add(str(b["text"]), str(b.get("kind", "fact")))
        elif path == "/api/memory/delete":
            c.memory_delete(str(b["id"]))
        elif path == "/api/memory/clear":
            c.memory_clear()
        elif path == "/api/context/clear":
            c.clear_context()
        elif path == "/api/shutdown":
            threading.Timer(0.2, self.app.stop_event.set).start()
        else:
            raise KeyError("unknown route")


def start_server(controller, port: int = 0, token: str | None = None):
    """Поднимает сервер в фоновом потоке. -> (WebApp, ThreadingHTTPServer, url)."""
    app = WebApp(token)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    httpd.app = app
    app.port = httpd.server_port
    app.controller = controller
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return app, httpd, f"http://127.0.0.1:{app.port}/?t={app.token}"
