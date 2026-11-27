"""Конвертер должен понимать то, что на самом деле выдаёт распознавание речи."""
import pytest

from zeta.asr import clean_transcript
from zeta.core import Assistant, load_config


@pytest.fixture(scope="module")
def zeta():
    replies = []
    cfg = {**load_config(), "semantic": False, "memory": False, "context": False, "disabled_plugins": []}
    assistant = Assistant(cfg, out=replies.append)

    def ask(heard: str) -> str:
        replies.clear()
        assistant.handle(clean_transcript(heard))
        return " ".join(replies)
    return ask


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """Переводчик открывает браузер — в тестах только запоминаем адрес."""
    import webbrowser
    urls = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: urls.append(url) or True)
    return urls


@pytest.mark.parametrize("heard, expected", [
    ("Переведи 5 км в мили.", "3.1069"),
    ("Переведи 5 км.", "3.1069 миль"),              # «в мили» потерялось при распознавании
    ("Переведи 5 км в мели.", "3.1069 миль"),
    ("Переведи 5 км в меле.", "3.1069 миль"),
    ("Переведи 5 м.", "16.4042 футов"),
    ("Переведи 2 л в мл.", "2 000 мл"),
    ("Переведи 3 кг фунтов.", "6.6139"),            # без предлога
    ("Переведи 10 миль в километры.", "16.0934"),
    # время
    ("Переведи 2 часа в минуты.", "= 120 минуты"),
    ("Переведи 2 час в.", "= 120 мин"),
    ("Переведи 90 минут в секунды.", "5 400"),
    ("Переведи 3 дня в часы.", "= 72 часы"),
    ("Сколько будет 2 недели в днях?", "= 14 днях"),
    # скорость
    ("Переведи 90 км/ч в м/с.", "90 км/ч = 25 м/с"),
    ("Переведи 90 километров в час в метры в секунду", "= 25 м/с"),
    ("Переведи 36 км/ч в метрах в секунд.", "= 10 м/с"),
    ("Переведи 36 км/ч в мет/ секунд.", "= 10 м/с"),
    ("Переведи 10 м/с в км/ч.", "= 36 км/ч"),
    ("Переведи 10 метров в секунду", "= 36 км/ч"),
    ("Переведи 90 км в час.", "= 25 м/с"),
    ("Переведи 60 миль в час в километры в час", "96.5606 км/ч"),
    ("Переведи 10 узлов.", "18.52 км/ч"),
    ("Сколько будет 90 км/ч в м/с?", "= 25 м/с"),
])
def test_recognised_forms(zeta, heard, expected):
    assert expected in zeta(heard)


@pytest.mark.parametrize("heard", ["Переведи 100 долларов.", "Переведи 5 часто задаваемых вопросов.", "Переведи 5 яблок зелёных.", "Переведи hello world."])
def test_not_units_are_left_to_translator(zeta, heard, opened):
    reply = zeta(heard)
    assert "=" not in reply
    assert opened, reply
