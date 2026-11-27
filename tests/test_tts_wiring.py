"""Режимы озвучки, события для анимации сферы, настройки голоса и цветов (без реального звука)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, core
from zeta.core import Assistant, DEFAULT_CONFIG


class FakeSpeaker:
    kind = "fake"

    def __init__(self):
        self.said, self.stopped = [], 0
        self.speaking = __import__("threading").Event()

    def say(self, t):
        self.said.append(t)

    def stop(self):
        self.stopped += 1

    def set_speed(self, v):
        self.speed = v

    def close(self):
        pass


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    api._stores.clear()
    cfg = dict(DEFAULT_CONFIG)
    a = Assistant(cfg, speaker=FakeSpeaker(), out=lambda t: None)
    return a


def test_mode_replies_speaks_answer_not_note(zeta):
    zeta.config["tts_mode"] = "replies"
    zeta.handle("посчитай 2 плюс 2")
    assert zeta.speaker.said == ["2 плюс 2 будет 4"]


def test_mode_off_is_silent(zeta):
    zeta.config["tts_mode"] = "off"
    zeta.handle("посчитай 2 плюс 2")
    assert zeta.speaker.said == []
    zeta.config.update(tts_mode="replies", tts=False)          # старый переключатель главнее
    zeta.handle("посчитай 2 плюс 2")
    assert zeta.speaker.said == []


def test_mode_voice_only_for_voice_commands(zeta):
    zeta.config["tts_mode"] = "voice"
    zeta.voice_turn = False
    zeta.handle("посчитай 1 плюс 1")
    assert zeta.speaker.said == []
    zeta.voice_turn = True
    zeta.handle("посчитай 1 плюс 2")
    assert zeta.speaker.said == ["1 плюс 2 будет 3"]


def test_mode_all_speaks_notes_and_unknown(zeta):
    zeta.config["tts_mode"] = "all"
    zeta.say("≈ поняла как «включи музыку» (0.93)", speak=False)
    assert zeta.speaker.said == ["поняла как «включи музыку»"]       # без оценки схожести
    zeta.speaker.said.clear()
    zeta.handle("абракадабра")
    assert zeta.speaker.said and zeta.speaker.said[0].startswith("Не поняла")


def test_notifications_spoken_even_in_voice_mode(zeta):
    zeta.config["tts_mode"] = "voice"
    zeta.notify("Таймер сработал!")
    assert zeta.speaker.said == ["Таймер сработал!"]
    zeta.config["tts_mode"] = "off"
    zeta.speaker.said.clear()
    zeta.notify("Ещё раз")
    assert zeta.speaker.said == []


def test_stop_command(zeta):
    zeta.handle("замолчи")
    assert zeta.speaker.stopped == 1
    zeta.handle("хватит говорить")
    assert zeta.speaker.stopped == 2
    assert not [t for t in zeta.history if t.cmd and t.cmd.func.__name__ == "be_quiet"]    # в контекст не попадает


# ---------- контроллер ----------
@pytest.fixture()
def ctl(monkeypatch, tmp_path):
    import zeta.controller as c
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(c, "save_config", lambda *a, **k: None)
    monkeypatch.setattr(c, "make_speaker", lambda cfg, on_state, on_level: _wired(on_state, on_level))
    api._stores.clear()
    events = []
    ct = c.Controller(lambda k, **d: events.append((k, d)), tts=True, hotkey=False)
    ct.cfg.update(tts=True, tts_mode="replies")
    ct.events = events
    yield ct
    core.Assistant  # noqa: B018


def _wired(on_state, on_level):
    sp = FakeSpeaker()
    sp.on_state, sp.on_level = on_state, on_level
    return sp


def test_controller_speaking_events(ctl):
    ctl.speaker = _wired(ctl._on_speaking, ctl._on_tts_level)
    ctl.zeta.speaker = ctl.speaker
    ctl.speaker.on_state(True)
    ctl.speaker.on_level(0.5)
    ctl.speaker.on_level(0.0)
    ctl.speaker.on_state(False)
    kinds = [k for k, _ in ctl.events]
    assert ("speaking", {"on": True}) in ctl.events and ("speaking", {"on": False}) in ctl.events
    assert [d["v"] for k, d in ctl.events if k == "tts_level"] == [0.5, 0.0]


def test_submit_interrupts_speech(ctl):
    ctl.speaker = FakeSpeaker()
    ctl.zeta.speaker = ctl.speaker
    ctl.submit("посчитай 1 плюс 1")
    assert ctl.speaker.stopped >= 1
    time.sleep(0.4)
    assert "1 плюс 1 будет 2" in ctl.speaker.said


def test_tts_settings_validation(ctl):
    assert ctl.set_setting("tts_speed", 5)["value"] == 1.4
    assert ctl.set_setting("tts_speed", 0.1)["value"] == 0.7
    assert ctl.set_setting("tts_voice", "hacker")["value"] == "irina"
    assert ctl.set_setting("tts_mode", "all")["value"] == "all"
    assert ctl.cfg["tts"] is True
    assert ctl.set_setting("tts_mode", "off")["value"] == "off" and ctl.cfg["tts"] is False
    assert ctl.set_setting("theme", "neon")["value"] == "dark"
    assert ctl.set_setting("effects", "lite")["value"] == "lite"


def test_custom_colors(ctl):
    r = ctl.set_setting("accent_colors", ["#FF0000", "#00ff00", "#0000FF"])
    assert r["value"] == ["#ff0000", "#00ff00", "#0000ff"] and ctl.cfg["accent"] == "custom"
    for bad in (["red", "green", "blue"], ["#fff", "#000", "#123"], ["#ff0000"], "#ff0000", ["#ff0000", "#00ff00", "url(x)"]):
        with pytest.raises(ValueError):
            ctl.set_setting("accent_colors", bad)
    assert ctl.set_setting("accent", "custom")["value"] == "custom"
    assert ctl.set_setting("accent", "<b>")["value"] == "violet"


def test_all_mode_speaks_sys_but_not_trivial_toasts(ctl):
    ctl.speaker = FakeSpeaker()
    ctl.zeta.speaker = ctl.speaker
    ctl.cfg["tts_mode"] = "all"
    ctl.emit("sys", text="Плагин не загружен: x")
    ctl.emit("toast", text="Сохранено", level="ok")
    ctl.emit("toast", text="Таймер сработал", level="warn", notify=True)       # его уже произнесёт notify()
    assert ctl.speaker.said == ["Плагин не загружен: x"]


def test_state_has_tts_info_and_ts(ctl):
    st = ctl.state()
    assert {v["id"] for v in st["tts"]["voices"]} == {"irina", "denis", "dmitri", "ruslan"}
    ctl.emit("sys", text="hi")
    assert "ts" in ctl.state()["chat"][-1]
