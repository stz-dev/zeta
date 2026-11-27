"""Распознавание: сессия «пока держат клавишу», контроллер удержания, очистка текста, английские названия, докачка кусками."""
import http.server
import queue
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pytest

from zeta import api, core, models
from zeta.asr import BLOCK, SAMPLE_RATE, HoldSession, Microphone, clean_transcript, prepare
from zeta.core import DEFAULT_CONFIG
from zeta.parser import set_wake_words
from zeta.phonetic import best_app

SPEECH = np.full(BLOCK, 0.2, dtype=np.float32) * np.where(np.arange(BLOCK) % 2, 1, -1)
SILENCE = np.zeros(BLOCK, dtype=np.float32)


def is_speech(chunk):
    return float(np.abs(chunk).max()) > 0.05


class FakeModel:
    def __init__(self, text="открой блокнот", delay=0.0):
        self.text, self.delay, self.calls = text, delay, []

    def __call__(self, audio):
        self.calls.append(len(audio))
        time.sleep(self.delay)
        return self.text


def make(model, **kw):
    return HoldSession(model, is_speech, ThreadPoolExecutor(1), **kw)


def feed(s, chunk, seconds):
    for _ in range(int(seconds * SAMPLE_RATE / BLOCK)):
        s.feed(chunk)


# ===================== сессия =====================
def test_pause_before_release_gives_ready_result():
    m = FakeModel()
    s = make(m)
    feed(s, SPEECH, 1.0)
    feed(s, SILENCE, 0.4)                      # человек договорил, но клавишу ещё держит
    assert s.finish() == "открой блокнот"
    assert s.used_speculation and len(m.calls) == 1      # распознано заранее и ровно один раз


def test_release_right_after_speech_decodes_everything():
    m = FakeModel()
    s = make(m)
    feed(s, SPEECH, 1.0)
    assert s.finish() == "открой блокнот" and not s.used_speculation
    assert m.calls == [s.samples]


def test_speech_after_pause_invalidates_early_result():
    m = FakeModel()
    s = make(m)
    feed(s, SPEECH, 0.5)
    feed(s, SILENCE, 0.4)
    time.sleep(0.05)
    feed(s, SPEECH, 0.5)                       # заговорил снова — старый черновик не годится
    s.finish()
    assert not s.used_speculation and m.calls[-1] == s.samples


def test_quiet_for():
    s = make(FakeModel())
    assert s.quiet_for == 0.0
    feed(s, SPEECH, 0.3)
    assert s.quiet_for == 0.0
    feed(s, SILENCE, 0.32)
    assert 0.25 < s.quiet_for < 0.4


def test_silence_is_not_sent_to_model():
    m = FakeModel("выдуманные слова")
    s = make(m)
    feed(s, SILENCE, 1.0)
    assert s.finish() == "" and m.calls == []


def test_quiet_speech_missed_by_vad_still_decoded():
    m = FakeModel()
    s = HoldSession(m, lambda c: False, ThreadPoolExecutor(1))
    feed(s, SPEECH * 0.2, 0.5)
    assert s.finish() == "открой блокнот"


def test_partials_and_levels():
    partials, levels = [], []
    words = iter(["открой", "открой", "открой блокнот"])
    s = make(FakeModel(), stream_feed=lambda c: next(words, "открой блокнот"), on_partial=partials.append, on_level=levels.append)
    feed(s, SPEECH, 0.2)
    assert partials == ["открой", "открой блокнот"] and levels and max(levels) <= 1.0


def test_prepare_pads_without_amplifying():
    x = prepare(np.array([0.02, -0.02] * 800, dtype=np.float32))
    assert np.abs(x).max() == pytest.approx(0.02) and len(x) == 1600 + 2 * int(0.4 * SAMPLE_RATE)
    assert abs(float(prepare(np.full(100, 0.5, np.float32)).sum())) < 1e-3      # постоянная составляющая убрана


@pytest.mark.parametrize("raw,clean", [
    ("Открой, пожалуйста, блокнот.", "Открой, блокнот"), ("Эм, который час?", "который час"), ("Громкость тридцать.", "Громкость тридцать"),
    ("Открой блокнот и включи музыку.", "Открой блокнот и включи музыку"), ("2,5 километра", "2,5 километра"),
    ("Переведи 5 км в миле.", "Переведи 5 километров в миле"), ("Будильник на 7:30.", "Будильник на 7 30"),
    ("Найди в YouTube котиков.", "Найди в ютубе котиков"), ("Открой YouTube.", "Открой ютуб"),
    ("Скидка 15% на 2 000 ₽.", "Скидка 15 процентов на 2000 рублей"), ("Таймер на 5 мин.", "Таймер на 5 минут"),
])
def test_clean_transcript(raw, clean):
    assert clean_transcript(raw) == clean


def test_microphone_preroll():
    m = Microphone(preroll=0.1)
    for i in range(20):
        m._callback(np.full(BLOCK, i, np.float32))
    q = m.subscribe()
    got = [q.get_nowait()[0] for _ in range(q.qsize())]
    assert got == [17.0, 18.0, 19.0]            # только последние ~0.1 с
    assert m.subscribe(preroll=False).empty()
    m._callback(np.full(BLOCK, 99, np.float32))
    assert q.get_nowait()[0] == 99
    m.unsubscribe(q)
    m._callback(SILENCE)
    assert q.empty()


# ===================== названия =====================
APPS = ["discord", "google chrome", "telegram desktop", "steam", "steam support center", "visual studio code", "word", "excel", "obs studio",
        "photoshop 2024", "firefox", "spotify", "блокнот"]


@pytest.mark.parametrize("said,app", [
    ("дискорд", "discord"), ("хром", "google chrome"), ("гугл хром", "google chrome"), ("телеграм", "telegram desktop"), ("стим", "steam"),
    ("вижуал студио код", "visual studio code"), ("ворд", "word"), ("эксель", "excel"), ("обс", "obs studio"), ("фотошоп", "photoshop 2024"),
    ("файрфокс", "firefox"), ("спотифай", "spotify"), ("discord", "discord"),
])
def test_english_names_heard_in_russian(said, app):
    assert best_app(said, APPS)[0] == app


@pytest.mark.parametrize("said", ["последний скачанный файл", "какую-то штуку", "музыку", ""])
def test_no_false_app_matches(said):
    assert best_app(said, APPS) is None


# ===================== контроллер: удержание клавиши =====================
class FakeMic:
    def __init__(self):
        self.running, self.subs, self.starts, self.stops = False, [], 0, 0

    def start(self):
        self.starts += 1
        self.running = True

    def stop(self):
        self.stops += 1
        self.running = False

    def subscribe(self, preroll=True):
        q = queue.Queue()
        self.preroll = preroll
        for _ in range(20):
            q.put(SPEECH)
        self.subs.append(q)
        return q

    def unsubscribe(self, q):
        if q in self.subs:
            self.subs.remove(q)


class FakeEngine:
    def __init__(self, model):
        self.model = model

    def session(self, **kw):
        return make(self.model, **kw)


@pytest.fixture()
def ctl(tmp_path, monkeypatch):
    import zeta.controller as c
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(c, "save_config", lambda *a, **k: None)
    cfg = dict(DEFAULT_CONFIG, plugins_dir=str(tmp_path / "plugins"))
    monkeypatch.setattr(c, "load_config", lambda: dict(cfg))
    monkeypatch.setattr(c.models, "installed", lambda i: True)
    api._stores.clear()
    events = []
    ct = c.Controller(lambda k, **d: events.append((k, d)), tts=False, hotkey=False)
    ct.events, ct.engine, ct.microphone = events, FakeEngine(FakeModel("Посчитай 2 плюс 2.")), FakeMic()
    yield ct
    set_wake_words("Zeta")


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_hold_speak_release_runs_command(ctl):
    assert ctl.ptt_down() is True and ctl.mic == "on"
    assert ctl.ptt_down() is False                                   # повторное нажатие игнорируется
    time.sleep(0.35)
    ctl.ptt_up()
    assert wait_for(lambda: any(k == "zeta" for k, _ in ctl.events))
    user = next(d for k, d in ctl.events if k == "user")
    assert user["text"] == "🎤 Посчитай 2 плюс 2" and user["asr_ms"] >= 0
    assert any(d.get("text") == "2 + 2 = 4" for k, d in ctl.events if k == "zeta")
    assert wait_for(lambda: ctl.mic == "off" and ctl._ptt is None)
    assert ctl.microphone.subs == []


def test_short_tap_is_ignored(ctl):
    ctl.ptt_down()
    ctl.ptt_up()
    assert wait_for(lambda: ctl._ptt is None)
    assert not any(k == "user" for k, _ in ctl.events) and ctl.engine.model.calls == []


def test_cancel_on_shortcut(ctl):
    class E:
        def __init__(self, name, kind):
            self.name, self.event_type = name, kind
    ctl._on_key(E("right ctrl", "down"))
    assert wait_for(lambda: ctl._ptt is not None)
    time.sleep(0.35)
    ctl._on_key(E("c", "down"))                                      # Ctrl+C — это не голосовая команда
    assert wait_for(lambda: ctl._ptt is None)
    ctl._on_key(E("right ctrl", "up"))
    time.sleep(0.1)
    assert not any(k == "user" for k, _ in ctl.events)


def test_key_hold_flow_and_other_keys_ignored(ctl):
    class E:
        def __init__(self, name, kind):
            self.name, self.event_type = name, kind
    ctl._on_key(E("a", "down"))
    assert ctl._ptt is None
    ctl._on_key(E("right ctrl", "down"))
    ctl._on_key(E("right ctrl", "down"))                             # автоповтор клавиши
    assert wait_for(lambda: ctl._ptt is not None)
    time.sleep(0.35)
    ctl._on_key(E("right ctrl", "up"))
    assert wait_for(lambda: any(k == "user" for k, _ in ctl.events))


def test_ptt_disabled_key(ctl):
    ctl.cfg["ptt_key"] = "off"

    class E:
        name, event_type = "right ctrl", "down"
    ctl._on_key(E())
    time.sleep(0.1)
    assert ctl._ptt is None


def test_cold_mic_is_released(ctl):
    ctl.cfg["mic_warm"] = False
    ctl.ptt_down()
    assert ctl.microphone.preroll is False
    time.sleep(0.3)
    ctl.ptt_up()
    assert wait_for(lambda: ctl.microphone.stops == 1)


def test_missing_models_ask_download(ctl, monkeypatch):
    import zeta.controller as c
    monkeypatch.setattr(c.models, "installed", lambda i: i != "asr-gigaam")
    assert ctl.ptt_down() is False
    ask = next(d for k, d in ctl.events if k == "ask_download")
    assert ask["ids"] == ["asr-gigaam"]


def test_other_backend_explains(ctl):
    ctl.cfg["speech_backend"] = "vosk"
    assert ctl.ptt_down() is False and any("GigaAM" in d.get("text", "") for k, d in ctl.events if k == "toast")


def test_settings(ctl):
    assert ctl.set_setting("ptt_key", "f8")["value"] == "f8"
    assert ctl.set_setting("ptt_key", "banana")["value"] == "right ctrl"
    assert ctl.set_setting("speech_backend", "x")["value"] == "gigaam"


# ===================== загрузка кусками =====================
def test_parallel_ranged_download_with_retry(tmp_path, monkeypatch):
    payload = bytes(range(256)) * 4000
    hits = {"n": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()

        def do_GET(self):
            a, b = (int(x) for x in self.headers["Range"].split("=")[1].split("-"))
            hits["n"] += 1
            body = payload[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if hits["n"] == 2:                       # один кусок обрывается на середине
                self.wfile.write(body[:len(body) // 2])
                self.close_connection = True
                return
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(models, "PARALLEL_FROM", 1000)
    monkeypatch.setattr(models.time, "sleep", lambda s: None)
    seen = []
    try:
        models.download_file(f"http://127.0.0.1:{srv.server_port}/f", tmp_path / "f.bin", lambda d, t: seen.append((d, t)))
    finally:
        srv.shutdown()
    assert (tmp_path / "f.bin").read_bytes() == payload and hits["n"] > models.CONNECTIONS - 1
    assert seen[-1] == (len(payload), len(payload)) and not list(tmp_path.glob("*.part"))
