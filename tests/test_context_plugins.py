"""Контекст диалога, смена имени и пользовательские плагины из plugins/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, core
from zeta.core import Assistant, DEFAULT_CONFIG
from zeta.parser import set_wake_words, strip_wake_word, translit


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    api._stores.clear()
    out = []
    a = Assistant(dict(DEFAULT_CONFIG), out=out.append)
    a.out = out
    # не трогаем реальную систему: все «действующие» функции заменяем заглушками, результат сохраняем для проверок
    a.calls = []
    for c in a.router.commands:
        if c.plugin in ("power", "windows", "files") or c.func.__name__ in (
                "open_app", "close_app", "vol_set", "vol_up", "vol_down", "mute", "lock", "play_pause", "next_track", "prev_track"):
            c.func = (lambda n: lambda ctx, **kw: (a.calls.append((n, kw)), f"ran:{n}")[1])(c.func.__name__)
    yield a
    set_wake_words("Zeta")


# ---------- имя ----------
def test_translit():
    assert translit("Zeta") == "зета" and translit("Jarvis") == "джарвис"


def test_rename_changes_wake_word(zeta):
    zeta.config["assistant_name"] = "Jarvis"
    zeta.apply_name()
    assert strip_wake_word("джарвис который час") == ("который час", True)
    assert strip_wake_word("jarvis который час") == ("который час", True)
    assert strip_wake_word("зета который час")[1] is False
    assert zeta.handle("Джарвис") == "Слушаю."
    assert zeta.name == "Jarvis"


def test_aliases(zeta):
    zeta.config.update(assistant_name="Ева", assistant_aliases=["эва"])
    zeta.apply_name()
    assert strip_wake_word("эва привет")[1] and strip_wake_word("ева привет")[1]


# ---------- контекст ----------
def test_repeat(zeta):
    zeta.handle("открой блокнот")
    zeta.handle("повтори")
    zeta.handle("ещё раз")
    assert [c for c in zeta.calls if c[0] == "open_app"] == [("open_app", {"app": "блокнот"})] * 3
    assert len([t for t in zeta.history if t.cmd]) == 3     # «повтори» не засоряет историю


def test_repeat_without_history(zeta):
    assert "нечего" in zeta.handle("повтори")


def test_followup_replaces_slot(zeta):
    zeta.handle("открой блокнот")
    zeta.handle("а калькулятор")
    assert zeta.calls[-1] == ("open_app", {"app": "калькулятор"})


def test_followup_with_number_and_preposition(zeta):
    zeta.handle("громкость 30")
    zeta.handle("а на 70")
    assert zeta.calls[-1] == ("vol_set", {"n": 70})
    import zeta.builtin.timers as t
    zeta.handle("таймер на 5 минут")
    r = zeta.handle("а на 10 минут")
    assert "10 минут" in r
    for x in list(t.ACTIVE.values()):
        x["timer"].cancel()
    t.ACTIVE.clear()


def test_followup_fallback_is_plain_command(zeta):
    zeta.handle("открой блокнот")
    assert zeta.handle("а который час").startswith("Сейчас")


def test_pronoun(zeta):
    zeta.handle("открой блокнот")
    zeta.handle("закрой его")
    assert zeta.calls[-1] == ("close_app", {"app": "блокнот"})


def test_say_again_and_history_and_forget(zeta):
    zeta.handle("посчитай 2 плюс 2")
    assert zeta.handle("что ты сказала") == "2 + 2 = 4"
    assert "посчитай 2 плюс 2" in zeta.handle("что я просил")
    zeta.handle("забудь контекст")
    assert zeta.history == [] and "нечего" in zeta.handle("повтори")


def test_context_can_be_disabled(zeta):
    zeta.config["context"] = False
    zeta.handle("открой блокнот")
    assert zeta.history == [] and "выключен" in zeta.handle("повтори")


def test_on_turn_callback(zeta):
    seen = []
    zeta.on_turn = seen.append
    zeta.handle("открой блокнот")
    assert seen and seen[-1].text == "открой блокнот"
    zeta.clear_context()
    assert seen[-1] is None


# ---------- новые плагины ----------
def test_memory(zeta):
    zeta.handle("запомни что ключи лежат в синей сумке")
    assert "синей сумке" in zeta.handle("что ты помнишь про ключи")
    assert "Ничего не помню" in zeta.handle("что ты помнишь про машину")
    assert "Скажи «да»" in zeta.handle("забудь про ключи")
    zeta.handle("да")
    assert zeta.handle("что ты помнишь") == "Память пуста"


def test_expenses(zeta):
    assert "Сегодня всего 250" in zeta.handle("потратил 250 на кофе")
    zeta.handle("купил книгу за 700")
    assert "950" in zeta.handle("сколько я потратил сегодня")
    assert "950" in zeta.handle("сколько я потратил за месяц")
    assert "книгу" in zeta.handle("на что я трачу больше всего")
    assert "Удалила" in zeta.handle("удали последний расход")


def test_converter(zeta):
    assert zeta.handle("переведи 5 километров в мили") == "5 километров = 3.1069 мили"
    assert zeta.handle("переведи 100 градусов цельсия в фаренгейты") == "100 °C = 212 °F"
    assert zeta.handle("сколько будет 15 процентов от 2000") == "15% от 2000 = 300"
    assert "1 800" in zeta.handle("скидка 10 процентов на 2000")
    assert "Чаевые 200" in zeta.handle("чаевые 10 процентов с 2000")
    assert "разные величины" in zeta.handle("переведи 5 литров в метры")


def test_calendar(zeta):
    assert zeta.handle("какой сегодня день недели").startswith("Сегодня")
    assert "До Нового года" in zeta.handle("сколько дней до нового года")
    assert zeta.handle("какая дата будет через 10 дней")


def test_macros_from_context(zeta):
    zeta.handle("открой блокнот")
    zeta.handle("громкость 30")
    assert "сохранён" in zeta.handle("сохрани последние 2 команды как сценарий работа")
    zeta.calls.clear()
    reply = zeta.handle("запусти сценарий работа")
    assert "выполнен" in reply
    assert [c[0] for c in zeta.calls] == ["open_app", "vol_set"]
    assert zeta.last_turn().text.endswith("работа")          # в контексте — сам сценарий, а не его шаги
    assert "утро" in zeta.handle("какие сценарии")


def test_snippets_store(zeta):
    assert "сохранён" in zeta.handle("запомни сниппет подпись это с уважением Иван")
    assert "подпись" in zeta.handle("какие сниппеты")
    assert "Нет сниппета" in zeta.handle("скопируй сниппет адрес")


def test_wellbeing(zeta):
    assert "Сегодня 1 из 8" in zeta.handle("я выпил стакан воды")
    assert "Сегодня 3 из 8" in zeta.handle("я выпил 2 стакана воды")
    assert "3 из 8" in zeta.handle("сколько воды я выпил")
    r = zeta.handle("напоминай каждые 30 минут пить воду")
    assert "каждые 30 минут" in r
    assert "30 минут" in zeta.handle("какие напоминания")
    assert "Отключила напоминаний: 1" == zeta.handle("отключи напоминания")
