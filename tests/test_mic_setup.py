import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import mic_setup  # noqa: E402

from zeta import asr  # noqa: E402
from zeta.controller import SETTINGS  # noqa: E402


def tone(freq, seconds=1.0, amp=0.1):
    t = np.arange(int(asr.SAMPLE_RATE * seconds)) / asr.SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_highpass_removes_hum_keeps_voice():
    assert np.abs(asr.apply_filter(tone(40), "highpass")).max() < 0.005
    assert np.abs(asr.apply_filter(tone(300), "highpass")).max() > 0.095


def test_normalize_is_limited():
    assert abs(float(np.abs(asr.apply_filter(tone(300, amp=0.3), "normalize")).max()) - 0.9) < 0.01
    assert float(np.abs(asr.apply_filter(tone(300, amp=0.01), "normalize")).max()) < 0.11
    assert not asr.apply_filter(np.zeros(100, np.float32), "normalize").any()


def test_none_and_unknown_filter_do_nothing():
    x = tone(300)
    assert np.array_equal(asr.apply_filter(x, "none"), x)
    assert np.array_equal(asr.apply_filter(x, "banana"), x)


def test_saved_mic_resolution(monkeypatch):
    monkeypatch.setattr(asr, "list_mics", lambda: [{"id": "Mic|MME", "name": "Mic", "api": "MME", "index": 7}])
    assert asr.stream_args("") == {}
    assert asr.stream_args("Mic|MME") == {"device": 7}
    assert asr.stream_args("Unplugged|MME") == {}


def test_settings_validate():
    assert SETTINGS["mic_filter"]("highpass") == "highpass"
    assert SETTINGS["mic_filter"]("banana") == "none"
    assert SETTINGS["mic_device"]("Mic|MME") == "Mic|MME"


def row(device, mode, commands, wer):
    return {"device": device, "filter": mode, "commands": commands, "total": 18, "wer": wer, "misses": []}


def test_choose_keeps_default_unless_clearly_better():
    base = row("", "none", 15, 10.0)
    assert mic_setup.choose([row("Mic|MME", "highpass", 16, 9.0), base]) is base
    better = row("Mic|MME", "none", 17, 9.0)
    assert mic_setup.choose([better, base]) is better
    fewer_errors = row("Mic|MME", "none", 15, 5.0)
    assert mic_setup.choose([fewer_errors, base]) is fewer_errors


def test_level_advice():
    assert mic_setup.advise_level(0.99, 0.3) == -1
    assert mic_setup.advise_level(0.1, 0.01) == 1
    assert mic_setup.advise_level(0.6, 0.1) == 0
