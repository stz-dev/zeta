import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta.mathwords import MathError, calculate, looks_like_math, parse_int, read_number


@pytest.mark.parametrize("words,val", [
    ("пять", 5), ("двенадцать", 12), ("двадцать пять", 25), ("сто", 100), ("сто двадцать три", 123), ("двести пятьдесят", 250),
    ("тысяча", 1000), ("две тысячи двадцать шесть", 2026), ("пять тысяч триста", 5300), ("миллион", 1_000_000),
    ("три миллиона пятьсот тысяч", 3_500_000), ("42", 42), ("zero", 0), ("twenty five", 25),
])
def test_parse_int(words, val):
    assert parse_int(words.split()) == val


def test_fuzzy_and_inflected_numbers():
    assert parse_int(["двенадцати"]) == 12 and parse_int(["пятьдесять"]) == 50


def test_decimals():
    assert read_number("две целых пять десятых".split())[0] == 2.5
    assert read_number("полтора".split())[0] == 1.5
    assert read_number(["1,5"])[0] == 1.5


@pytest.mark.parametrize("expr,result", [
    ("двенадцать множить пять", "12 × 5 = 60"),                 # ← тот самый случай
    ("двенадцать умножить на пять", "12 × 5 = 60"),
    ("двенадцать помножить на пять", "12 × 5 = 60"),
    ("сто двадцать плюс тридцать пять", "120 + 35 = 155"),
    ("десять разделить на четыре", "10 ÷ 4 = 2.5"),
    ("десять поделить на два", "10 ÷ 2 = 5"),
    ("сорок два минус сто", "42 − 100 = -58"),
    ("два плюс два умножить на три", "2 + 2 × 3 = 8"),          # приоритет операций
    ("три в квадрате", "3 ^ 2 = 9"),
    ("пять в степени три", "5 ^ 3 = 125"),
    ("корень из шестнадцати", "√16 = 4"),
    ("1,5 умножить на 4", "1.5 × 4 = 6"),
    ("2 + 3 * 4", "2 + 3 × 4 = 14"),
    ("сколько будет двадцать плюс двадцать", "20 + 20 = 40"),
    ("тысяча плюс двести", "1000 + 200 = 1200"),
])
def test_calculate(expr, result):
    assert calculate(expr)[1] == result


def test_spoken_form_for_tts():
    assert calculate("двенадцать множить пять")[2] == "12 умножить на 5 будет 60"


@pytest.mark.parametrize("bad", ["привет мир", "", "плюс", "пять плюс слон"])
def test_errors(bad):
    with pytest.raises(MathError):
        calculate(bad)


def test_errors_messages():
    with pytest.raises(MathError, match="ноль"):
        calculate("пять разделить на ноль")
    with pytest.raises(MathError):
        calculate("десять в степени сто тысяч")


def test_unsafe_input_never_evaluated():
    for evil in ("__import__('os').system('x')", "2 ** 99999999", "открой блокнот"):
        with pytest.raises(MathError):
            calculate(evil)


@pytest.mark.parametrize("text,yes", [("двенадцать умножить на пять", True), ("2 плюс 2", True), ("пять", False),
                                      ("открой блокнот", False), ("который час", False), ("двадцать пять", False)])
def test_looks_like_math(text, yes):
    assert looks_like_math(text) is yes
