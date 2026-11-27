"""Веб-интерфейс: безопасность (токен/Host/Origin), состояние, события SSE, настройки, имя ассистента."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, core
from zeta.controller import Controller
from zeta.parser import set_wake_words
from zeta.web.server import start_server


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(core, "save_config", lambda *a, **k: None)      # не трогаем настоящий config.json
    import zeta.controller as ctl
    monkeypatch.setattr(ctl, "save_config", lambda *a, **k: None)
    api._stores.clear()
    c = Controller(tts=False, hotkey=False)
    app, httpd, url = start_server(c, 0, token="testtoken")
    c._emit = app.broadcast
    yield c, app, httpd, f"http://127.0.0.1:{app.port}"
    httpd.shutdown()
    app.stop_event.set()
    set_wake_words("Zeta")


def call(base, path, body=None, token="testtoken", headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["X-Zeta-Token"] = token
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=h,
                                 method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def read_events(base, n, timeout=6):
    """Читает до n событий из SSE в фоне."""
    out, ready = [], threading.Event()

    def run():
        with urllib.request.urlopen(base + "/api/events?t=testtoken", timeout=timeout) as r:
            ready.set()
            for line in r:
                if line.startswith(b"data: "):
                    out.append(json.loads(line[6:]))
                    if len(out) >= n:
                        return
    t = threading.Thread(target=run, daemon=True)
    t.start()
    ready.wait(3)
    return out, t


# ---------- безопасность ----------
def test_requires_token(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/state", token=None)[0] == 403
    assert call(base, "/api/state", token="wrong")[0] == 403
    assert call(base, "/api/submit", {"text": "привет"}, token=None)[0] == 403
    assert call(base, "/api/state")[0] == 200


def test_index_needs_token_query(srv):
    c, app, httpd, base = srv
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/", timeout=3)
    assert e.value.code == 403
    html = urllib.request.urlopen(base + "/?t=testtoken", timeout=3).read().decode()
    assert 'window.ZETA_TOKEN = "testtoken"' in html and "__TOKEN__" not in html


def test_host_and_origin_checks(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/state", headers={"Host": "evil.example.com"})[0] == 403       # DNS rebinding
    assert call(base, "/api/submit", {"text": "x"}, headers={"Origin": "http://evil.example.com"})[0] == 403


def test_static_path_traversal_blocked(srv):
    c, app, httpd, base = srv
    for p in ("/static/../server.py", "/static/..%2fserver.py", "/static/%2e%2e/controller.py"):
        try:
            urllib.request.urlopen(base + p, timeout=3)
            raise AssertionError("должно быть запрещено: " + p)
        except urllib.error.HTTPError as e:
            assert e.code in (403, 404)
    assert urllib.request.urlopen(base + "/static/app.css", timeout=3).status == 200


def test_unknown_route_and_bad_body(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/nope", {})[0] == 400
    assert call(base, "/api/submit", {})[0] == 400


# ---------- функциональность ----------
def test_state_shape(srv):
    c, app, httpd, base = srv
    st = call(base, "/api/state")[1]
    assert st["name"] == "Zeta" and st["mic"] == "off"
    assert len(st["plugins"]) >= 18 and {p["name"] for p in st["plugins"]} >= {"system", "context", "memory", "macros"}
    assert any(m["id"] == "e5-small" for m in st["models"])


def test_submit_streams_events(srv):
    c, app, httpd, base = srv
    events, t = read_events(base, 4)
    call(base, "/api/submit", {"text": "посчитай 2 плюс 2"})
    t.join(5)
    kinds = [e["kind"] for e in events]
    assert "user" in kinds and "zeta" in kinds
    assert any(e.get("text") == "2 + 2 = 4" for e in events)


def test_confirm_flag_and_context_events(srv):
    c, app, httpd, base = srv
    events, t = read_events(base, 6)
    call(base, "/api/submit", {"text": "очисти список дел"})
    t.join(5)
    zeta_ev = [e for e in events if e["kind"] == "zeta"][0]
    assert zeta_ev["pending"] is True
    assert any(e["kind"] == "context" for e in events)


def test_rename_via_api_changes_wake_word(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/settings", {"key": "assistant_name", "value": "Jarvis"})[1]["value"] == "Jarvis"
    assert call(base, "/api/state")[1]["name"] == "Jarvis"
    for _ in range(50):
        if c.busy == 0:
            break
        time.sleep(0.05)
    c.submit("джарвис")
    time.sleep(0.4)
    assert c.chat[-1]["text"] == "Слушаю."


def test_settings_validation(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/settings", {"key": "semantic_threshold", "value": 5})[1]["value"] == 0.96   # зажато в диапазон
    assert call(base, "/api/settings", {"key": "accent", "value": "<script>"})[1]["value"] == "violet"
    assert call(base, "/api/settings", {"key": "assistant_name", "value": ""})[1]["value"] == "Zeta"
    assert call(base, "/api/settings", {"key": "assistant_aliases", "value": "эва, ева"})[1]["value"] == ["эва", "ева"]
    assert call(base, "/api/settings", {"key": "evil", "value": 1})[0] == 400                          # неизвестный ключ


def test_plugin_toggle_and_system_locked(srv):
    c, app, httpd, base = srv
    call(base, "/api/plugin", {"name": "fun", "enabled": False})
    st = call(base, "/api/state")[1]
    assert next(p for p in st["plugins"] if p["name"] == "fun")["enabled"] is False
    call(base, "/api/plugin", {"name": "system", "enabled": False})              # базовый плагин не выключить
    assert next(p for p in call(base, "/api/state")[1]["plugins"] if p["name"] == "system")["enabled"] is True
    call(base, "/api/plugin", {"name": "fun", "enabled": True})


def test_chat_log_restores_after_reload(srv):
    c, app, httpd, base = srv
    call(base, "/api/submit", {"text": "посчитай 1 плюс 1"})
    time.sleep(0.5)
    chat = call(base, "/api/state")[1]["chat"]
    assert [m["kind"] for m in chat][:2] == ["user", "zeta"]
    call(base, "/api/chat/clear", {})
    assert call(base, "/api/state")[1]["chat"] == []


def test_no_tts_flag_not_persisted(monkeypatch):
    saved = []
    import zeta.controller as ctl
    monkeypatch.setattr(ctl, "save_config", lambda cfg, *a, **k: saved.append(dict(cfg)))
    monkeypatch.setattr(ctl, "load_config", lambda: {**core.DEFAULT_CONFIG, "tts": True})
    c = Controller(tts=False, hotkey=False)
    assert c.cfg["tts"] is False
    c.set_setting("accent", "ocean")
    assert saved[-1]["tts"] is True


# ---------- озвучка и оформление через API ----------
def test_tts_routes(srv):
    c, app, httpd, base = srv
    calls = []

    class Sp:
        kind = "fake"
        speaking = threading.Event()
        def say(self, t): calls.append(("say", t))
        def stop(self): calls.append(("stop",))
        def set_speed(self, v): calls.append(("speed", v))
        def close(self): pass

    c.speaker = Sp()
    c.zeta.speaker = c.speaker
    assert call(base, "/api/tts/say", {"text": "привет"})[0] == 200
    assert call(base, "/api/tts/stop", {})[0] == 200
    assert call(base, "/api/tts/preview", {})[0] == 200
    assert ("say", "привет") in calls and ("stop",) in calls
    assert any(x[0] == "say" and "Zeta" in x[1] for x in calls)          # проба голоса называет имя ассистента
    assert call(base, "/api/settings", {"key": "tts_speed", "value": 1.2})[1]["value"] == 1.2
    assert ("speed", 1.2) in calls


def test_appearance_and_voice_settings_over_api(srv):
    c, app, httpd, base = srv
    r = call(base, "/api/settings", {"key": "accent_colors", "value": ["#112233", "#445566", "#778899"]})
    assert r[0] == 200 and r[1]["value"] == ["#112233", "#445566", "#778899"]
    st = call(base, "/api/state")[1]
    assert st["settings"]["accent"] == "custom" and st["settings"]["accent_colors"][0] == "#112233"
    assert call(base, "/api/settings", {"key": "accent_colors", "value": ["javascript:alert(1)", "#000000", "#ffffff"]})[0] == 400
    assert call(base, "/api/settings", {"key": "theme", "value": "light"})[1]["value"] == "light"
    assert {"engine", "voices", "package", "speaking"} <= set(st["tts"])


def test_autostart_command_and_registry(monkeypatch, srv):
    c, app, httpd, base = srv
    cmd = c.autostart_command()
    assert cmd.startswith('"') and ("zeta_app.py" in cmd or cmd.endswith('.exe"'))
    import winreg
    writes = []
    monkeypatch.setattr(winreg, "OpenKey", lambda *a, **k: __import__("contextlib").nullcontext("key"))
    monkeypatch.setattr(winreg, "SetValueEx", lambda key, name, r, t, val: writes.append(("set", name, val)))
    monkeypatch.setattr(winreg, "DeleteValue", lambda key, name: writes.append(("del", name)))
    c.set_autostart(True)
    c.set_autostart(False)
    assert writes == [("set", "Zeta", cmd), ("del", "Zeta")]


def test_index_references_assets_that_exist():
    root = Path(__file__).resolve().parent.parent / "zeta" / "web" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    for ref in ("/static/app.css", "/static/app.js"):
        assert ref in html and (root / ref.split("/")[-1]).exists()
    js = (root / "app.js").read_text(encoding="utf-8")
    for needle in ("/api/tts/say", "/api/tts/stop", "/api/tts/preview", "tts_level", "speaking", "accent_colors"):
        assert needle in js


# ---------- память, несколько команд и озвучка через API ----------
def test_memory_api_and_events(srv):
    c, app, httpd, base = srv
    events, t = read_events(base, 3)
    assert call(base, "/api/memory/profile", {"key": "name", "value": "Иван"})[0] == 200
    assert call(base, "/api/memory/add", {"text": "ключи в синей сумке", "kind": "fact"})[0] == 200
    assert call(base, "/api/memory/add", {"text": "чай", "kind": "like"})[0] == 200
    t.join(5)
    mem = [e for e in events if e["kind"] == "memory"]
    assert mem and mem[-1]["profile"]["name"] == "Иван"                 # окно обновляется само, когда память меняется
    st = call(base, "/api/state")[1]["memory"]
    assert st["enabled"] and len(st["facts"]) == 2
    fid = next(f["id"] for f in st["facts"] if f["kind"] == "like")
    call(base, "/api/memory/delete", {"id": fid})
    assert len(call(base, "/api/state")[1]["memory"]["facts"]) == 1
    assert call(base, "/api/memory/profile", {"key": "password", "value": "x"})[0] == 400     # только известные поля
    call(base, "/api/memory/clear", {})
    st = call(base, "/api/state")[1]["memory"]
    assert st["profile"] == {} and st["facts"] == []


def test_voice_command_updates_memory_page(srv):
    c, app, httpd, base = srv
    events, t = read_events(base, 5)
    call(base, "/api/submit", {"text": "меня зовут анна и я живу в казани"})
    t.join(6)
    st = call(base, "/api/state")[1]["memory"]
    assert st["profile"].get("name") == "Анна" and st["profile"].get("city") == "Казани"
    assert any(e["kind"] == "note" and "разобрала на 2" in e["text"] for e in events)


def test_zeta_event_carries_separate_speech(srv):
    c, app, httpd, base = srv
    events, t = read_events(base, 4)
    call(base, "/api/submit", {"text": "сколько будет двенадцать множить пять"})
    t.join(5)
    z = [e for e in events if e["kind"] == "zeta"][0]
    assert z["text"] == "12 × 5 = 60" and z["speech"] == "12 умножить на 5 будет 60"


def test_new_settings_validation(srv):
    c, app, httpd, base = srv
    assert call(base, "/api/settings", {"key": "multi", "value": False})[1]["value"] is False
    assert call(base, "/api/settings", {"key": "memory", "value": False})[1]["value"] is False
    r = call(base, "/api/settings", {"key": "pronunciations", "value": "GPT = джи пи ти\nбез равно\nZeta=зэта"})[1]["value"]
    assert r == {"GPT": "джи пи ти", "Zeta": "зэта"}
    assert call(base, "/api/settings", {"key": "pronunciations", "value": 5})[0] == 400
    from zeta.speechtext import humanize, set_pronunciations
    try:
        assert humanize("GPT") == "джи пи ти."
    finally:
        set_pronunciations({})
