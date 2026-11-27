"""Подготовка текста к озвучке: числа, время, даты, проценты, валюта, латиница, эмодзи → то, что приятно слушать.

Синтезатор читает буквально: «00:24» превращается в кашу, «12%» — в «двенадцать знак процента».
`humanize()` приводит текст к виду, как его произнёс бы человек, а `split_sentences()` режет на фразы,
чтобы первая фраза начинала звучать сразу, пока синтезируются следующие.
"""
from __future__ import annotations

import re

from .parser import translit

_ONES_M = ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять", "одиннадцать",
           "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_ONES_F = {1: "одна", 2: "две"}
_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
_HUND = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
_SCALES = [("тысяча", "тысячи", "тысяч", True), ("миллион", "миллиона", "миллионов", False),
           ("миллиард", "миллиарда", "миллиардов", False)]


def plural(n: int, forms: tuple[str, str, str]) -> str:
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def _triple(n: int, feminine: bool = False) -> list[str]:
    out = []
    if n >= 100:
        out.append(_HUND[n // 100])
        n %= 100
    if n >= 20:
        out.append(_TENS[n // 10])
        n %= 10
    if n:
        out.append(_ONES_F[n] if feminine and n in _ONES_F else _ONES_M[n])
    return out


def number_to_words(n: int, feminine: bool = False) -> str:
    """12 -> 'двенадцать', 2026 -> 'две тысячи двадцать шесть'."""
    if n < 0:
        return "минус " + number_to_words(-n, feminine)
    if n == 0:
        return "ноль"
    if n >= 10 ** 12:
        return " ".join(number_to_words(int(d)) for d in str(n))  # огромные — по цифрам
    parts, i = [], 0
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    for idx in range(len(groups) - 1, -1, -1):
        g = groups[idx]
        if not g:
            continue
        if idx == 0:
            parts += _triple(g, feminine)
        else:
            one, few, many, fem = _SCALES[idx - 1]
            parts += _triple(g, fem) + [plural(g, (one, few, many))]
    return " ".join(parts)


_ORD_GEN_UNITS = ["", "первого", "второго", "третьего", "четвёртого", "пятого", "шестого", "седьмого", "восьмого", "девятого",
                  "десятого", "одиннадцатого", "двенадцатого", "тринадцатого", "четырнадцатого", "пятнадцатого", "шестнадцатого",
                  "семнадцатого", "восемнадцатого", "девятнадцатого"]
_ORD_GEN_TENS = ["", "", "двадцатого", "тридцатого", "сорокового", "пятидесятого", "шестидесятого", "семидесятого", "восьмидесятого",
                 "девяностого"]


_HUND_ORD = {1: "сотого", 2: "двухсотого", 3: "трёхсотого", 4: "четырёхсотого", 5: "пятисотого", 6: "шестисотого",
             7: "семисотого", 8: "восьмисотого", 9: "девятисотого"}
_THOUSAND_ORD = {1: "тысячного", 2: "двухтысячного", 3: "трёхтысячного", 4: "четырёхтысячного"}


def ordinal_genitive(n: int) -> str:
    """Для дат: 22 -> 'двадцать второго', 2026 -> 'две тысячи двадцать шестого'."""
    if n <= 0:
        return number_to_words(n)
    if n < 20:
        return _ORD_GEN_UNITS[n]
    if n < 100:
        return _ORD_GEN_TENS[n // 10] if n % 10 == 0 else f"{_TENS[n // 10]} {_ORD_GEN_UNITS[n % 10]}"
    if n % 1000 == 0 and n // 1000 in _THOUSAND_ORD:
        return _THOUSAND_ORD[n // 1000]
    if n % 100 == 0 and n % 1000 and n % 1000 // 100 in _HUND_ORD:
        return f"{number_to_words(n - n % 1000)} {_HUND_ORD[n % 1000 // 100]}".strip()
    last = n % 100
    return f"{number_to_words(n - last)} {ordinal_genitive(last)}"


MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⬀-⯿️‍]")
_URL = re.compile(r"https?://\S+|www\.\S+")


def _num(m_str: str, feminine: bool = False) -> str:
    return number_to_words(int(m_str), feminine)


def _decimal(m: re.Match) -> str:
    whole, frac = m.group(1), m.group(2)
    f = frac.lstrip("0")
    zeros = len(frac) - len(f)
    tail = " ".join(["ноль"] * zeros) + (" " if zeros and f else "") + (number_to_words(int(f)) if f else "")
    return f"{_num(whole)} запятая {tail}".strip()


_PRON: dict[str, str] = {}


def set_pronunciations(mapping: dict[str, str]) -> None:
    """Свои правила произношения: {"GPT": "джи пи ти", "Zeta": "зэта"} — применяются до всех остальных замен."""
    _PRON.clear()
    _PRON.update({str(k).strip(): str(v).strip() for k, v in (mapping or {}).items() if str(k).strip() and str(v).strip()})


def _apply_pronunciations(t: str) -> str:
    for word in sorted(_PRON, key=len, reverse=True):
        t = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", lambda m, w=word: _PRON[w], t, flags=re.IGNORECASE)
    return t


def humanize(text: str) -> str:
    """Текст для глаз → текст для ушей."""
    t = _apply_pronunciations(text)
    t = _URL.sub(" ссылка ", t)
    t = _EMOJI.sub(" ", t)
    t = t.replace("≈", " примерно ").replace("→", ", ").replace("•", " ").replace("·", ", ").replace("‹", "").replace("›", "")
    t = re.sub(r"[«»\"“”]", " ", t)
    # дата 22.11.2026 → «двадцать второго ноября две тысячи двадцать шестого года»
    def date(m):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)
        return f"{ordinal_genitive(d)} {MONTHS_GEN[mo - 1]} {ordinal_genitive(y)} года"
    t = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", date, t)
    # время 00:24 → «ноль часов двадцать четыре минуты»
    def clock(m):
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 23 or mi > 59:
            return m.group(0)
        hs = f"{number_to_words(h)} {plural(h, ('час', 'часа', 'часов'))}"
        if mi == 0:
            return hs + " ровно"
        return f"{hs} {number_to_words(mi, True)} {plural(mi, ('минута', 'минуты', 'минут'))}"
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", clock, t)
    # проценты, градусы, валюта
    t = re.sub(r"(\d+)\s*%", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('процент', 'процента', 'процентов'))}", t)
    t = re.sub(r"(-?\d+)\s*°\s*C\b", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('градус', 'градуса', 'градусов'))} Цельсия", t)
    t = re.sub(r"(-?\d+)\s*°\s*F\b", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('градус', 'градуса', 'градусов'))} Фаренгейта", t)
    t = re.sub(r"(-?\d+)\s*°\s*K\b|(-?\d+)\s*K\b", lambda m: f"{_num(m.group(1) or m.group(2))} кельвина", t)
    t = re.sub(r"(\d+)\s*[₽]|(\d+)\s*руб\.?", lambda m: f"{_num(m.group(1) or m.group(2))} {plural(int(m.group(1) or m.group(2)), ('рубль', 'рубля', 'рублей'))}", t)
    t = re.sub(r"(\d+)\s*(?:мс)\b", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('миллисекунда', 'миллисекунды', 'миллисекунд'))}", t)
    t = re.sub(r"(\d+)\s*ГБ\b", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('гигабайт', 'гигабайта', 'гигабайтов'))}", t)
    t = re.sub(r"(\d+)\s*МБ\b", lambda m: f"{_num(m.group(1))} {plural(int(m.group(1)), ('мегабайт', 'мегабайта', 'мегабайтов'))}", t)
    # «5-я неделя»: порядковые не обрабатываем — оставим число как есть словами
    t = re.sub(r"(\d+)[.,](\d+)", _decimal, t)
    t = re.sub(r"\d+", lambda m: _num(m.group(0)), t)
    # оставшиеся символы
    t = t.replace("&", " и ").replace("+", " плюс ").replace("=", " равно ").replace("×", " умножить на ")
    t = re.sub(r"(?<=\s)-(?=\s)", " ", t)
    # латиница → кириллица («Zeta» → «зета»)
    t = re.sub(r"[A-Za-z]{2,}", lambda m: translit(m.group(0)), t)
    # списки и переносы: каждая строка — отдельная фраза с паузой
    lines = [ln.strip(" -–—•*") for ln in t.splitlines()]
    t = " ".join((ln if ln[-1:] in ".!?…:;" else ln + ".") for ln in lines if ln)
    t = re.sub(r"\s+([,.!?;:…])", r"\1", t)
    t = re.sub(r"\.{2,}", "…", t)
    t = re.sub(r"[()\[\]{}<>_*#/\\|~^@]", " ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def split_sentences(text: str, max_len: int = 220) -> list[str]:
    """Режем на фразы по . ! ? … ; длинные — по запятым, чтобы не ждать синтеза всего абзаца."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    out: list[str] = []
    for p in parts:
        while len(p) > max_len:
            cut = p.rfind(",", 0, max_len)
            cut = cut if cut > 40 else p.rfind(" ", 0, max_len)
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    return out
