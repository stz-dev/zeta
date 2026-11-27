import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta.core import Assistant, DEFAULT_CONFIG


@pytest.fixture(scope="module")
def zeta():
    return Assistant(dict(DEFAULT_CONFIG), out=lambda *_: None)


def parse(zeta, text):
    r = zeta.router.parse(text)
    return (r[0].func.__name__, r[1].args) if r else None


def test_plugins_loaded(zeta):
    assert not zeta.errors
    names = {p.name for p in zeta.plugins}
    assert {"system", "notes"} <= names


@pytest.mark.parametrize("text,func,args", [
    ("открой блокнот", "open_app", {"app": "блокнот"}),
    ("Зета, открой калькулятор!", "open_app", {"app": "калькулятор"}),
    ("запусти диспетчер задач", "open_app", {"app": "диспетчер задач"}),
    ("open notepad", "open_app", {"app": "notepad"}),
    ("громкость пятьдесят", "vol_set", {"n": 50}),
    ("громкость 30", "vol_set", {"n": 30}),
    ("таймер на двадцать пять секунд", "timer", {"n": 25, "unit": "секунд"}),
    ("найди погода в москве", "web_search", {"query": "погода в москве"}),
    ("который час", "tell_time", {}),
    ("посчитай 2 плюс 2", "calc", {"expr": "2 плюс 2"}),
    ("запиши купить молоко", "add_note", {"text": "купить молоко"}),
])
def test_exact(zeta, text, func, args):
    assert parse(zeta, text) == (func, args)


@pytest.mark.parametrize("text,func", [
    ("откройте блокнот", "open_app"),      # словоформа
    ("открой блокнотт", "open_app"),       # опечатка
    ("запусти калькулятор", "open_app"),
    ("которы час", "tell_time"),           # ошибка распознавания
    ("зета заблокируй компьютр", "lock"),
])
def test_fuzzy(zeta, text, func):
    r = parse(zeta, text)
    assert r and r[0] == func


@pytest.mark.parametrize("text", ["бла бла бла", "съешь ещё этих мягких булок", ""])
def test_rejects_garbage(zeta, text):
    assert zeta.router.parse(text) is None


def test_calc_and_handle(zeta):
    assert zeta.handle("посчитай 12 умножить на 3") == "12 × 3 = 36"
    assert "Не поняла" in zeta.handle("абракадабра")


def test_speed(zeta):
    import time
    t = time.perf_counter()
    for _ in range(200):
        zeta.router.parse("открой блокнотт")
    per = (time.perf_counter() - t) / 200 * 1000
    print(f"parse: {per:.3f} ms")
    assert per < 20
