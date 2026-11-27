import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta.speechtext import humanize, number_to_words, ordinal_genitive, split_sentences


@pytest.mark.parametrize("n,words", [
    (0, "ноль"), (1, "один"), (12, "двенадцать"), (21, "двадцать один"), (100, "сто"), (101, "сто один"),
    (2026, "две тысячи двадцать шесть"), (1000, "одна тысяча"), (21000, "двадцать одна тысяча"),
    (1_500_000, "один миллион пятьсот тысяч"), (250, "двести пятьдесят"), (-5, "минус пять"),
])
def test_numbers(n, words):
    assert number_to_words(n) == words


def test_feminine():
    assert number_to_words(2, True) == "две" and number_to_words(21, True) == "двадцать одна"


@pytest.mark.parametrize("n,w", [(1, "первого"), (22, "двадцать второго"), (30, "тридцатого"), (2026, "две тысячи двадцать шестого"),
                                  (2000, "двухтысячного")])
def test_ordinals(n, w):
    assert ordinal_genitive(n) == w


@pytest.mark.parametrize("src,out", [
    ("Сейчас 00:24", "Сейчас ноль часов двадцать четыре минуты."),
    ("Сейчас 13:00", "Сейчас тринадцать часов ровно."),
    ("Сейчас 09:01", "Сейчас девять часов одна минута."),
    ("15% от 2000 = 300", "пятнадцать процентов от две тысячи равно триста."),
    ("100 °C = 212 °F", "сто градусов Цельсия равно двести двенадцать градусов Фаренгейта."),
    ("Потрачено 250 ₽", "Потрачено двести пятьдесят рублей."),
    ("5 километров = 3.1069 мили", "пять километров равно три запятая одна тысяча шестьдесят девять мили."),
    ("Сегодня 22.11.2026", "Сегодня двадцать второго ноября две тысячи двадцать шестого года."),
    ("Привет, я Zeta 🎉", "Привет, я зета."),
])
def test_humanize(src, out):
    assert humanize(src) == out


def test_strips_markup_and_lists():
    r = humanize("Последние заметки:\n• купить молоко\n• позвонить маме")
    assert "•" not in r and "\n" not in r
    assert r == "Последние заметки: купить молоко. позвонить маме."


def test_url_and_arrow():
    assert humanize("Открой https://example.com/x → потом") == "Открой ссылка, потом."


def test_decimal_with_zeros():
    assert humanize("1.05") == "один запятая ноль пять."


def test_split_sentences():
    s = split_sentences("Первая фраза. Вторая фраза! Третья?")
    assert s == ["Первая фраза.", "Вторая фраза!", "Третья?"]
    long = ("слово " * 80).strip()
    parts = split_sentences(long, 100)
    assert all(len(p) <= 100 for p in parts) and " ".join(parts).split() == long.split()
