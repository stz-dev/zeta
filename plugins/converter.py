"""Конвертер единиц и проценты: «переведи 5 километров в мили», «чаевые 10 процентов с 2000»."""
from __future__ import annotations

from zeta.api import Plugin, Skip

plugin = Plugin("converter", "Единицы измерения, температура, проценты, скидки и чаевые", version="1.0", icon="🧮",
                category="Продуктивность", author="Zeta", title="Конвертер и проценты")

# основа слова -> (величина, коэффициент к базовой единице). Длинные основы проверяются первыми.
UNITS = {
    "километр": ("длина", 1000), "сантиметр": ("длина", 0.01), "миллиметр": ("длина", 0.001), "метр": ("длина", 1),
    "мил": ("длина", 1609.344), "фут": ("длина", 0.3048), "дюйм": ("длина", 0.0254), "ярд": ("длина", 0.9144),
    "килограмм": ("масса", 1), "грамм": ("масса", 0.001), "тонн": ("масса", 1000), "фунт": ("масса", 0.45359237),
    "унци": ("масса", 0.0283495),
    "миллилитр": ("объём", 0.001), "литр": ("объём", 1), "галлон": ("объём", 3.78541), "стакан": ("объём", 0.25),
    "килобайт": ("данные", 1024), "мегабайт": ("данные", 1024 ** 2), "гигабайт": ("данные", 1024 ** 3),
    "терабайт": ("данные", 1024 ** 4), "байт": ("данные", 1),
    "километр в час": ("скорость", 1),
}
ORDER = sorted(UNITS, key=len, reverse=True)
BASE_NAMES = {"длина": "м", "масса": "кг", "объём": "л", "данные": "байт"}


def _unit(word: str):
    w = word.lower().replace("ё", "е")
    return next((UNITS[k] for k in ORDER if w.startswith(k)), None)


def _fmt(x: float) -> str:
    return f"{x:,.4f}".rstrip("0").rstrip(".").replace(",", " ")


@plugin.command("переведи {n:int} {src:w} в {dst:w}", "сколько будет {n:int} {src:w} в {dst:w}", "convert {n:int} {src:w} to {dst:w}",
                description="Длина, масса, объём, данные: «переведи 5 километров в мили»")
def convert(ctx, n, src, dst):
    a, b = _unit(src), _unit(dst)
    if not a or not b:
        raise Skip(f"Не знаю единицу: {src if not a else dst}")    # возможно, это «переведи {текст}» на другой язык
    if a[0] != b[0]:
        return f"Не могу перевести {src} в {dst}: это разные величины"
    return f"{n} {src} = {_fmt(n * a[1] / b[1])} {dst}"


@plugin.command("переведи {n:int} градусов цельсия в фаренгейты", "сколько будет {n:int} градусов цельсия в фаренгейтах")
def c_to_f(ctx, n):
    return f"{n} °C = {_fmt(n * 9 / 5 + 32)} °F"


@plugin.command("переведи {n:int} градусов фаренгейта в цельсии", "сколько будет {n:int} градусов фаренгейта в цельсиях")
def f_to_c(ctx, n):
    return f"{n} °F = {_fmt((n - 32) * 5 / 9)} °C"


@plugin.command("переведи {n:int} градусов цельсия в кельвины")
def c_to_k(ctx, n):
    return f"{n} °C = {_fmt(n + 273.15)} K"


@plugin.command("сколько будет {p:int} процентов от {n:int}", "сколько это {p:int} процентов от {n:int}",
                description="Процент от числа")
def percent_of(ctx, p, n):
    return f"{p}% от {n} = {_fmt(n * p / 100)}"


@plugin.command("сколько процентов составляет {a:int} от {b:int}", "какую часть от {b:int} составляет {a:int}")
def what_percent(ctx, a, b):
    if b == 0:
        return "На ноль делить нельзя"
    return f"{a} — это {_fmt(a / b * 100)}% от {b}"


@plugin.command("скидка {p:int} процентов на {n:int}", "цена со скидкой {p:int} процентов на {n:int}", description="Цена после скидки")
def discount(ctx, p, n):
    return f"Со скидкой {p}%: {_fmt(n * (100 - p) / 100)} (экономия {_fmt(n * p / 100)})"


@plugin.command("прибавь {p:int} процентов к {n:int}", "{n:int} плюс {p:int} процентов", description="Прибавить процент (НДС, наценка)")
def add_percent(ctx, p, n):
    return f"{n} + {p}% = {_fmt(n * (100 + p) / 100)}"


@plugin.command("чаевые {p:int} процентов с {n:int}", "чаевые {p:int} процентов от {n:int}", description="Чаевые и итоговая сумма")
def tip(ctx, p, n):
    t = n * p / 100
    return f"Чаевые {_fmt(t)}, всего {_fmt(n + t)}"
