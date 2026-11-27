import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, core
from zeta.core import Assistant, DEFAULT_CONFIG


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)          # данные плагинов — во временную папку
    api._stores.clear()
    out = []
    a = Assistant(dict(DEFAULT_CONFIG), out=out.append)
    a.out = out
    return a


def parse(z, text):
    r = z.router.parse(text)
    return (r[0].func.__name__, r[1].args) if r else None


def test_all_plugins_load(zeta):
    assert not zeta.errors, zeta.errors
    names = {p.name for p in zeta.plugins}
    assert {"system", "timers", "todo", "power", "sysinfo", "files", "clipboard", "windows", "web", "fun", "notes"} <= names
    for p in zeta.plugins:
        assert p.icon and p.category and p.description


def test_every_pattern_resolves_to_itself(zeta):
    """Ни одна фраза плагина не перехватывается чужой командой."""
    sample = {"int": "5"}
    bad = []
    for cmd in zeta.router.commands:
        for pat in cmd.patterns:
            text = " ".join(p[1] if p[0] == "lit" else sample.get(p[2], "тест") for p in pat.parts)
            r = zeta.router.parse(text)
            if not r or r[0] is not cmd:
                bad.append((pat.raw, r[0].func.__name__ if r else None))
    assert not bad, bad


@pytest.mark.parametrize("text,func,args", [
    ("таймер на пять минут", "timer", {"n": 5, "unit": "минут"}),
    ("напомни через десять минут позвонить маме", "remind", {"n": 10, "unit": "минут", "text": "позвонить маме"}),
    ("будильник на семь тридцать", "alarm_hm", {"h": 7, "m": 30}),
    ("будильник на 8 часов", "alarm_h", {"h": 8}),
    ("добавь задачу купить хлеб", "add", {"text": "купить хлеб"}),
    ("открой загрузки", "downloads", {}),
    ("открой папку видео", "open_folder", {"name": "видео"}),
    ("найди в ютубе котики", "youtube", {"query": "котики"}),
    ("напечатай привет мир", "dictate", {"text": "привет мир"}),
    ("выбери число от 1 до 10", "rand", {"a": 1, "b": 10}),
])
def test_new_commands_parse(zeta, text, func, args):
    assert parse(zeta, text) == (func, args)


def test_todo_flow(zeta):
    zeta.handle("добавь задачу купить хлеб")
    zeta.handle("добавь задачу позвонить маме")
    assert zeta.handle("что в списке дел") == "1. купить хлеб\n2. позвонить маме"
    assert "Готово" in zeta.handle("я сделал задачу 1")
    assert zeta.handle("что в списке дел") == "1. позвонить маме"
    assert "нет" in zeta.handle("удали задачу 7")
    assert Path(core.DATA_DIR / "todo.json").exists()


def test_confirm_yes_no_and_ignore(zeta):
    reply = zeta.handle("очисти список дел")
    assert "Скажи «да»" in reply and zeta.pending
    assert zeta.handle("нет") == "Хорошо, отменила."
    assert zeta.pending is None
    zeta.handle("добавь задачу тест")
    zeta.handle("очисти список дел")
    assert zeta.handle("да") == "Список дел очищен"
    zeta.handle("очисти список дел")
    zeta.handle("который час")            # посторонняя фраза отменяет вопрос и выполняется как обычно
    assert zeta.pending is None
    assert zeta.handle("что в списке дел") == "Список дел пуст"


def test_dangerous_requires_confirmation(zeta, monkeypatch):
    from zeta.builtin import power  # noqa: F401  (модуль ради импортируемости)
    ran = []
    import zeta.winutil as w
    monkeypatch.setattr(w, "run_hidden", lambda *a, **k: ran.append(a))
    cmd = next(c for c in zeta.router.commands if c.func.__name__ == "shutdown")
    assert not cmd.examples                                   # по смыслу не вызывается
    reply = zeta.handle("выключи компьютер")
    assert "Скажи «да»" in reply and not ran                  # без «да» ничего не происходит


def test_timers_and_cancel(zeta):
    import zeta.builtin.timers as t
    for x in list(t.ACTIVE.values()):
        x["timer"].cancel()
    t.ACTIVE.clear()
    assert "запущен" in zeta.handle("таймер на 100 секунд")
    assert "1 минута 40 секунд" in zeta.handle("какие таймеры")
    assert zeta.handle("отмени таймеры") == "Отменила таймеров: 1"
    assert zeta.handle("таймер на 5 парсеков").startswith("Не поняла единицу")


def test_sysinfo_runs(zeta):
    for phrase in ("заряд батареи", "сколько свободно на диске", "сколько свободно оперативной памяти",
                   "сколько работает компьютер", "какой у меня айпи"):
        r = zeta.handle(phrase)
        assert r and "Ошибка" not in r, (phrase, r)
    assert "%" in zeta.handle("загрузка процессора")


def test_plural():
    from zeta.winutil import plural
    f = ("минута", "минуты", "минут")
    assert [plural(n, f) for n in (1, 2, 5, 11, 21, 22, 112)] == ["минута", "минуты", "минут", "минут", "минута", "минуты", "минут"]
