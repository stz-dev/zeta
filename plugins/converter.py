"""Конвертер единиц (в том числе времени и скорости) и проценты: «переведи 5 километров в мили», «чаевые 10 процентов с 2000»."""
from __future__ import annotations

import re

from zeta.api import Plugin, Skip

plugin = Plugin("converter", "Единицы измерения, время, скорость, температура, проценты, скидки и чаевые", version="1.2", icon="🧮",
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
    "секунд": ("время", 1), "минут": ("время", 60), "час": ("время", 3600), "сутк": ("время", 86400),
    "недел": ("время", 604800),
}
ORDER = sorted(UNITS, key=len, reverse=True)
# скорость называют несколькими словами, поэтому сначала сводим её к одному обозначению: метров в секунду и коэффициент
SPEEDS = {"кмч": (1 / 3.6, "км/ч"), "мс": (1.0, "м/с"), "мильч": (0.44704, "миль/ч"), "узел": (0.514444, "узлов")}
SPEED_DEFAULT = {"кмч": "мс", "мс": "кмч", "мильч": "кмч", "узел": "кмч"}
_PER = r"\s*(?:в|/|за)\s*"
_SPEED_FORMS = [
    (r"(?:километр\w*|км)" + _PER + r"(?:час\w*|ч)(?!\w)|(?<!\w)кмч(?!\w)", "кмч"),
    (r"(?<!\w)(?:мил[ьия]\w*)" + _PER + r"(?:час\w*|ч)(?!\w)", "мильч"),
    (r"(?<!\w)(?:метр\w*|мет|м)" + _PER + r"(?:секунд\w*|сек|с)(?!\w)", "мс"),     # «мет» — обрезанное «метры»
    (r"(?<!\w)уз(?:ел|л\w*)", "узел"),
]


# так единицы приходят из распознавания речи: сокращениями («2 л в мл») или недослышанные «мили»
ALIASES = {"км": "километр", "м": "метр", "см": "сантиметр", "мм": "миллиметр", "кг": "килограмм", "г": "грамм", "грам": "грамм",
           "мл": "миллилитр", "л": "литр", "мели": "мил", "меле": "мил", "мель": "мил", "мел": "мил",
           "сек": "секунд", "мин": "минут", "ч": "час",
           **{w: "сутк" for w in ("день", "дня", "дней", "дни", "днях", "сутки", "суток", "сутках")}}
SHOWN = {"километр": "км", "метр": "м", "сантиметр": "см", "миллиметр": "мм", "килограмм": "кг", "грамм": "г",
         "миллилитр": "мл", "литр": "л", "мил": "миль", "фут": "футов", "дюйм": "дюймов", "фунт": "фунтов", "галлон": "галлонов",
         "секунд": "с", "минут": "мин", "час": "ч", "сутк": "сут."}
# во что переводить, если вторую единицу не назвали (или она потерялась при распознавании)
DEFAULT_TARGET = {"километр": "мил", "мил": "километр", "метр": "фут", "фут": "метр", "сантиметр": "дюйм",
                  "дюйм": "сантиметр", "килограмм": "фунт", "фунт": "килограмм", "литр": "галлон", "галлон": "литр",
                  "минут": "секунд", "час": "минут", "сутк": "час", "недел": "сутк"}


def _key(word: str) -> str | None:
    w = word.lower().replace("ё", "е").strip(" .")
    return ALIASES.get(w) or next((k for k in ORDER if w.startswith(k)), None)


def _unit(word: str):
    key = _key(word)
    return UNITS[key] if key else None


def _fmt(x: float) -> str:
    return f"{x:,.4f}".rstrip("0").rstrip(".").replace(",", " ")


def _speed_reply(n: int, src: str, dst: str) -> str:
    return f"{n} {SPEEDS[src][1]} = {_fmt(n * SPEEDS[src][0] / SPEEDS[dst][0])} {SPEEDS[dst][1]}"


@plugin.command("переведи {n:int} {src:w} в {dst:w}", "сколько будет {n:int} {src:w} в {dst:w}", "convert {n:int} {src:w} to {dst:w}",
                "переведи {n:int} {src:w} {dst:w}",
                description="Длина, масса, объём, данные: «переведи 5 километров в мили»")
def convert(ctx, n, src, dst):
    speed = _speed(f"{src} в {dst}")           # «90 км в час», «90 км/ч в м/с»
    if speed:
        return _speed_reply(n, *speed)
    a, b = _unit(src), _unit(dst)
    if not a or not b:
        raise Skip(f"Не знаю единицу: {src if not a else dst}")    # возможно, это «переведи {текст}» на другой язык
    if a[0] != b[0]:
        return f"Не могу перевести {src} в {dst}: это разные величины"
    key = _key(dst)
    shown = SHOWN.get(key, dst) if dst.lower().strip(" .") in ALIASES and key != "сутк" else dst
    return f"{n} {src} = {_fmt(n * a[1] / b[1])} {shown}"


@plugin.command("переведи {n:int} {src}",
                description="Скорость и перевод без второй единицы: «переведи 90 километров в час в метры в секунду»")
def convert_default(ctx, n, src):
    speed = _speed(src)
    if speed:
        return _speed_reply(n, *speed)
    words = src.split()
    if words[-1:] == ["в"]:                    # вторая единица потерялась: «переведи 2 час в»
        words.pop()
    key = _key(words[0]) if len(words) == 1 else None
    src = " ".join(words)
    target = DEFAULT_TARGET.get(key)
    if not target:
        raise Skip(f"Не знаю, во что переводить: {src}")
    value = n * UNITS[key][1] / UNITS[target][1]
    return f"{n} {src} = {_fmt(value)} {SHOWN[target]}"


def _speed(text: str) -> tuple[str, str] | None:
    """«километров в час в метры в секунду» -> ("кмч", "мс"); без второй единицы берётся парная."""
    t = text.lower().replace("ё", "е")
    for pattern, key in _SPEED_FORMS:
        t = re.sub(pattern, f" {key} ", t)
    words = t.strip(" .").split()
    if words and words[-1] == "в":
        words.pop()
    if len(words) == 3 and words[1] == "в":
        del words[1]
    if not 1 <= len(words) <= 2 or any(w not in SPEEDS for w in words):
        return None
    return words[0], words[1] if len(words) == 2 else SPEED_DEFAULT[words[0]]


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
