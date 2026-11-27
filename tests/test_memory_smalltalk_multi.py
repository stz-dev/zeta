"""Память ассистента, плагин «Общение», несколько команд в одном сообщении, отдельный текст озвучки."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, core
from zeta.api import Reply
from zeta.core import Assistant, DEFAULT_CONFIG
from zeta.parser import set_wake_words

STUB = ("open_app", "close_app", "vol_set", "vol_up", "vol_down", "mute", "lock", "play_pause", "next_track", "prev_track", "weather")


class FakeSpeaker:
    kind = "fake"

    def __init__(self):
        self.said = []
        self.speaking = threading.Event()

    def say(self, t):
        self.said.append(t)

    def stop(self): ...
    def set_speed(self, v): ...
    def close(self): ...


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    api._stores.clear()
    out = []
    a = Assistant(dict(DEFAULT_CONFIG), speaker=FakeSpeaker(), out=out.append)
    a.out, a.calls = out, []
    for c in a.router.commands:
        if c.func.__name__ in STUB or c.plugin in ("power", "windows", "files"):
            c.func = (lambda n: lambda ctx, **kw: (a.calls.append((n, kw)), f"ran:{n}")[1])(c.func.__name__)
    yield a
    set_wake_words("Zeta")


# ===================== общение =====================
def test_greeting_and_variants(zeta):
    from zeta.builtin import smalltalk
    for phrase in ("привет", "здравствуйте", "добрый вечер"):
        r = zeta.handle(phrase)
        assert any(r.startswith(g.split("{")[0]) for g in smalltalk.GREETINGS if g.split("{")[0]) or r.split("!")[0] in (
            "Доброе утро", "Добрый день", "Добрый вечер", "Доброй ночи"), r


def test_how_are_you_and_who_are_you(zeta):
    from zeta.builtin import smalltalk
    assert zeta.handle("как дела") in smalltalk.HOW
    r = zeta.handle("ты кто")
    assert "Zeta" in r and "офлайн" in r
    assert zeta.last_speech and "Zeta" in zeta.last_speech              # у ответа есть отдельный текст озвучки


def test_who_are_you_uses_current_name(zeta):
    zeta.config["assistant_name"] = "Ева"
    zeta.apply_name()
    assert zeta.handle("как тебя зовут").startswith("Я Ева")


@pytest.mark.parametrize("phrase,needle", [
    ("спасибо", ("Пожалуйста", "помочь", "Обращайся", "Не за что")),
    ("пока", ("Пока", "До встречи", "Всего доброго", "ночи")),
    ("ты здесь", ("слушаю", "здесь", "связи")),
    ("извини", ("страшного", "порядке", "переживай")),
    ("мне грустно", ("жаль", "Держись", "с тобой")),
    ("кто тебя создал", ("собрали",)),
    ("ты человек", ("программа",)),
    ("почему ты офлайн", ("офлайн",)),
])
def test_basic_questions_answered(zeta, phrase, needle):
    r = zeta.handle(phrase)
    assert any(n in r for n in needle), (phrase, r)


def test_smalltalk_phrases_do_not_trigger_other_commands(zeta):
    for phrase in ("привет", "как дела", "ты кто", "спасибо", "пока", "мне скучно"):
        zeta.handle(phrase)
    assert zeta.calls == []


# ===================== память =====================
def test_remember_name_and_personalization(zeta):
    assert "Иван" in zeta.handle("меня зовут иван")
    assert zeta.memory.get("name") == "Иван"
    assert zeta.handle("как меня зовут") == "Тебя зовут Иван"
    assert ", Иван" in zeta.handle("привет")                            # приветствие по имени
    assert "Иван" in zeta.handle("ты меня помнишь")


def test_memory_survives_restart(zeta, tmp_path):
    zeta.handle("меня зовут мария")
    zeta.handle("я живу в казани")
    zeta.handle("я люблю зелёный чай")
    zeta.handle("запомни что ключи лежат в синей сумке")
    again = Assistant(dict(DEFAULT_CONFIG), out=lambda t: None)        # «перезапуск»: новый объект, тот же файл
    assert again.memory.get("name") == "Мария" and again.memory.get("city") == "Казани"
    assert any("зеленый чай" in f["text"] for f in again.memory.by_kind("like"))
    assert "синей сумке" in again.handle("что ты помнишь про ключи")
    assert (tmp_path / "memory.json").exists()


def test_profile_questions(zeta):
    assert "Пока не знаю" in zeta.handle("как меня зовут")
    zeta.handle("я живу в москве")
    assert zeta.handle("где я живу") == "Ты живёшь в городе Москве"
    zeta.handle("мне тридцать лет")
    assert zeta.handle("сколько мне лет") == "Тебе 30"
    assert "Не поняла" in zeta.handle("мне пять минут")
    assert zeta.memory.get("age") == "30"


def test_likes_and_summary(zeta):
    zeta.handle("я люблю чай")
    zeta.handle("я не люблю кофе")
    r = zeta.handle("что я люблю")
    assert "чай" in r and "кофе" in r
    zeta.handle("меня зовут анна")
    summary = zeta.handle("что ты обо мне знаешь")
    assert "Имя: Анна" in summary and "чай" in summary
    assert "Анна" in zeta.last_speech                                   # голосом — связный текст, а не список


def test_forget_requires_confirmation(zeta):
    zeta.handle("запомни что пароль от сейфа в ящике")
    assert "Скажи «да»" in zeta.handle("забудь про сейф")
    assert zeta.memory.facts                                            # пока не подтвердили — всё на месте
    zeta.handle("нет")
    assert zeta.memory.facts
    zeta.handle("забудь про сейф")
    zeta.handle("да")
    assert not zeta.memory.facts


def test_clear_all(zeta):
    zeta.handle("меня зовут олег")
    zeta.handle("запомни что завтра экзамен")
    zeta.handle("очисти память")
    zeta.handle("да")
    assert not zeta.memory.profile and not zeta.memory.facts


def test_memory_switch_off(zeta):
    zeta.config["memory"] = False
    assert "Память выключена" in zeta.handle("меня зовут пётр")
    assert zeta.memory.profile == {}
    assert "Пётр" not in zeta.handle("привет")


def test_memory_dedup_and_search():
    from zeta.memory import Memory
    import tempfile
    m = Memory(Path(tempfile.mkdtemp()) / "m.json")
    a = m.add("ключи лежат в синей сумке")
    b = m.add("ключи лежат в синей сумке")
    assert a["id"] == b["id"] and len(m.facts) == 1
    m.add("встреча в пятницу в десять")
    assert m.search("где ключи")[0]["text"].startswith("ключи")
    assert m.search("пятница")[0]["text"].startswith("встреча")
    assert m.search("совсем другое") == []


# ===================== несколько команд =====================
def test_two_commands(zeta):
    zeta.handle("открой блокнот и включи музыку")
    assert zeta.calls == [("open_app", {"app": "блокнот"}), ("play_pause", {})]
    assert any(o.startswith("≈ разобрала на 2 команды") for o in zeta.out)


def test_three_commands_with_commas_and_then(zeta):
    zeta.handle("открой блокнот, потом громкость 30, затем включи музыку")
    assert [c[0] for c in zeta.calls] == ["open_app", "vol_set", "play_pause"]
    assert zeta.calls[1][1] == {"n": 30}


def test_shared_verb(zeta):
    zeta.handle("открой блокнот и калькулятор")
    assert zeta.calls == [("open_app", {"app": "блокнот"}), ("open_app", {"app": "калькулятор"})]


def test_free_text_is_not_split(zeta):
    zeta.handle("запиши купить хлеб и молоко")
    assert zeta.calls == [] and "Записала" in zeta.out[-1]
    zeta.handle("найди кошки и собаки")
    assert not any(o.startswith("≈ разобрала") for o in zeta.out)
    zeta.handle("запомни что ключи в сумке и очки на столе")
    assert len(zeta.memory.facts) == 1


def test_math_and_time_in_one_message(zeta):
    zeta.handle("сколько будет двенадцать умножить на пять и который час")
    assert "12 × 5 = 60" in zeta.out and zeta.out[-1].startswith("Сейчас")


def test_smalltalk_combo(zeta):
    zeta.handle("привет и как дела")
    assert len([o for o in zeta.out if not o.startswith("≈")]) == 2


def test_name_and_city_in_one_sentence(zeta):
    zeta.handle("меня зовут иван и я живу в москве")
    assert zeta.memory.get("name") == "Иван" and zeta.memory.get("city") == "Москве"


def test_pronoun_across_steps(zeta):
    zeta.handle("открой блокнот и закрой его")
    assert zeta.calls[-1] == ("close_app", {"app": "блокнот"})


def test_each_step_in_context(zeta):
    zeta.handle("открой блокнот и включи музыку")
    zeta.calls.clear()
    zeta.handle("повтори")
    assert zeta.calls == [("play_pause", {})]                           # повторяется последний шаг


def test_confirmation_defers_remaining_steps(zeta):
    zeta.handle("добавь задачу тест")
    zeta.out.clear()
    reply = zeta.handle("очисти список дел и включи музыку")
    assert zeta.pending and zeta.calls == []                            # музыка ждёт ответа
    assert any("после твоего ответа" in o for o in zeta.out)
    zeta.handle("да")
    assert zeta.calls == [("play_pause", {})]
    assert zeta.handle("что в списке дел") == "Список дел пуст"


def test_declined_confirmation_still_runs_rest(zeta):
    zeta.handle("добавь задачу тест")
    zeta.handle("очисти список дел и включи музыку")
    zeta.handle("нет")
    assert zeta.calls == [("play_pause", {})]


def test_unknown_part_means_no_split(zeta):
    zeta.handle("включи музыку и абракадабра")
    assert not any(o.startswith("≈ разобрала") for o in zeta.out)


def test_multi_can_be_disabled(zeta):
    zeta.config["multi"] = False
    zeta.handle("открой блокнот и включи музыку")
    assert not any(o.startswith("≈ разобрала") for o in zeta.out)


def test_combined_timer_is_one_command(zeta):
    import zeta.builtin.timers as t
    assert "2 минуты 30 секунд" in zeta.handle("таймер на 2 минуты и 30 секунд")
    for x in list(t.ACTIVE.values()):
        x["timer"].cancel()
    t.ACTIVE.clear()


# ===================== отдельный текст для озвучки =====================
def test_reply_speech_goes_to_voice_not_to_chat(zeta):
    zeta.config["tts_mode"] = "replies"
    zeta.handle("сколько будет двенадцать множить пять")
    assert zeta.out[-1] == "12 × 5 = 60"                                 # в чате — аккуратное выражение
    assert zeta.speaker.said[-1] == "12 умножить на 5 будет 60"          # голосом — как сказал бы человек
    assert zeta.last_speech == "12 умножить на 5 будет 60"


def test_plain_reply_has_no_separate_speech(zeta):
    zeta.handle("спасибо")
    assert zeta.last_speech is None


def test_ctx_say_with_speech(zeta, monkeypatch):
    seen = []
    zeta.speaker.say = seen.append
    zeta.say("Готово ✔", speech="Всё готово")
    assert zeta.out[-1] == "Готово ✔" and seen == ["Всё готово"]


def test_todo_list_spoken_naturally(zeta):
    zeta.handle("добавь задачу купить хлеб")
    zeta.handle("добавь задачу позвонить маме")
    shown = zeta.handle("что в списке дел")
    assert shown == "1. купить хлеб\n2. позвонить маме"
    assert zeta.last_speech == "В списке 2 задачи: купить хлеб; позвонить маме."


def test_pronunciation_dictionary():
    from zeta.speechtext import humanize, set_pronunciations
    set_pronunciations({"GPT": "джи пи ти", "Zeta": "зэта"})
    try:
        assert humanize("Спроси GPT, а потом Zeta") == "Спроси джи пи ти, а потом зэта."
        assert humanize("gptx") == "гпткс."                              # слово целиком, а не кусок слова
    finally:
        set_pronunciations({})


def test_calc_by_words_variants(zeta):
    assert zeta.handle("сколько будет двенадцать множить пять") == "12 × 5 = 60"
    assert zeta.handle("двенадцать умножить на пять") == "12 × 5 = 60"     # даже без слова «посчитай»
    assert "ноль" in zeta.handle("пять разделить на ноль")
