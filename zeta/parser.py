"""Парсер команд Zeta.

Гибридный подход (без обучения нейросети):
  1. Нормализация текста (регистр, ё->е, пунктуация, wake-word "зета").
  2. Шаблоны плагинов вида "открой {app}" / "громкость {n:int}" сопоставляются
     с фразой по токенам. Литералы сравниваются НЕЧЁТКО (устойчиво к ошибкам
     распознавания речи и словоформам), слоты захватывают 1..N слов.
  3. Побеждает шаблон с максимальным score; ниже порога -> "не понял".

Скорость: десятки-сотни шаблонов матчатся за доли миллисекунды.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

try:  # rapidfuzz быстрее, но не обязателен
    from rapidfuzz import fuzz as _fuzz

    def similarity(a: str, b: str) -> float:
        return _fuzz.ratio(a, b) / 100.0
except ImportError:  # pragma: no cover
    from difflib import SequenceMatcher

    def similarity(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()


WAKE_WORDS: list[str] = ["зета", "zeta"]  # меняется через set_wake_words() при смене имени ассистента
LITERAL_THRESHOLD = 0.78  # минимальное сходство токена-литерала
MIN_SCORE = 0.80          # минимальный итоговый score команды

_RU_UNITS = {
    "ноль": 0, "один": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4,
    "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
    "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
    "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18,
    "девятнадцать": 19,
}
_RU_TENS = {
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
}
_EN_NUM = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100, "сто": 100,
}


def normalize(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s%+\-*/.,:]", " ", text)
    text = re.sub(r"(?<!\d)[.,:](?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_TR = [("shch", "щ"), ("sch", "щ"), ("zh", "ж"), ("kh", "х"), ("ch", "ч"), ("sh", "ш"), ("ts", "ц"), ("yu", "ю"),
       ("ya", "я"), ("yo", "ё"), ("ph", "ф"), ("th", "т"), ("j", "дж"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"),
       ("e", "е"), ("f", "ф"), ("g", "г"), ("h", "х"), ("i", "и"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"),
       ("o", "о"), ("p", "п"), ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"), ("w", "в"),
       ("x", "кс"), ("y", "и"), ("z", "з")]


def translit(text: str) -> str:
    """'Zeta' -> 'зета' (так распознаватель речи запишет латинское имя по-русски)."""
    text, out, i = text.lower(), "", 0
    while i < len(text):
        for lat, cyr in _TR:
            if text.startswith(lat, i):
                out += cyr
                i += len(lat)
                break
        else:
            out += text[i]
            i += 1
    return out


def set_wake_words(name: str, aliases: list[str] | None = None) -> list[str]:
    """Имя ассистента + варианты, по которым ловим обращение. -> итоговый список."""
    words = [normalize(name), normalize(translit(name))] + [normalize(a) for a in (aliases or [])]
    if normalize(name) == "zeta":
        words += ["зетта", "зэта", "зита", "зэда"]
    WAKE_WORDS[:] = [w for i, w in enumerate(words) if w and w not in words[:i]]
    return list(WAKE_WORDS)


def strip_wake_word(text: str) -> tuple[str, bool]:
    toks = text.split()
    for w in WAKE_WORDS:
        n = len(w.split())
        if len(toks) >= n and similarity(" ".join(toks[:n]), w) >= 0.85:
            return " ".join(toks[n:]), True
    return text, False


def words_to_int(tokens: list[str]) -> int | None:
    """'двадцать пять' -> 25, 'сто двадцать' -> 120, 'тысяча' -> 1000, '40' -> 40."""
    from .mathwords import parse_int
    return parse_int(tokens)


@dataclass
class Pattern:
    raw: str
    # элементы: ("lit", "открой") | ("slot", "app", "str")
    parts: list[tuple] = field(default_factory=list)

    @classmethod
    def compile(cls, raw: str) -> "Pattern":
        parts: list[tuple] = []
        for tok in raw.replace("{", " {").replace("}", "} ").split():
            m = re.fullmatch(r"\{(\w+)(?::(\w+))?\}", tok)
            if m:
                parts.append(("slot", m.group(1), m.group(2) or "str"))
            else:
                parts.extend(("lit", t) for t in normalize(tok).split())
        return cls(raw, parts)

    @property
    def literal_count(self) -> int:
        return sum(1 for p in self.parts if p[0] == "lit")

    @property
    def typed_count(self) -> int:
        """Слоты с ограничением (число, одно слово): такой шаблон конкретнее, чем свободный {text}."""
        return sum(1 for p in self.parts if p[0] == "slot" and p[2] != "str")


@dataclass
class Match:
    score: float
    args: dict
    pattern: str
    literals: int = 0
    typed: int = 0


def _match(parts, toks, i, j, memo):
    """Возвращает (суммарное сходство литералов, args) или None."""
    key = (i, j)
    if key in memo:
        return memo[key]
    res = None
    if i == len(parts):
        res = (0.0, {}) if j == len(toks) else None
    else:
        kind = parts[i][0]
        if kind == "lit":
            if j < len(toks):
                s = similarity(parts[i][1], toks[j])
                if s >= LITERAL_THRESHOLD:
                    rest = _match(parts, toks, i + 1, j + 1, memo)
                    if rest:
                        res = (rest[0] + s, rest[1])
        else:
            _, name, typ = parts[i]
            # слот захватывает 1..N слов; перебираем длины, берём лучший score
            max_len = 1 if typ in ("w", "word") else len(toks) - j
            best = None
            for k in range(j + 1, j + max_len + 1):
                chunk = toks[j:k]
                if typ == "int":
                    val = words_to_int(chunk)
                    if val is None:
                        continue
                else:
                    val = " ".join(chunk)
                rest = _match(parts, toks, i + 1, k, memo)
                if rest and (best is None or rest[0] > best[0]):
                    best = (rest[0], {**rest[1], name: val})
            res = best
    memo[key] = res
    return res


def match_pattern(pat: Pattern, toks: list[str]) -> Match | None:
    if not pat.parts:
        return None
    # быстрый отсев: слишком мало слов
    if len(toks) < len(pat.parts):
        return None
    r = _match(pat.parts, toks, 0, 0, {})
    if not r:
        return None
    lits = pat.literal_count
    sim = (r[0] / lits) if lits else 0.5
    # бонус за длину шаблона: длинное совпадение надёжнее короткого
    score = sim * (0.96 + 0.04 * min(lits, 4) / 4)
    return Match(score, r[1], pat.raw)


@dataclass
class Command:
    patterns: list[Pattern]
    func: Callable
    plugin: str
    description: str = ""
    examples: list[str] = field(default_factory=list)  # перефразировки для семантического поиска
    atomic: bool = False  # свободный текст в слоте: «запиши купить хлеб и молоко» не режем на две команды
    meta: bool = False  # команда про сам диалог («повтори», «а для …»): не запоминается как «последняя команда»

    @property
    def has_slots(self) -> bool:
        return any(p[0] == "slot" for pat in self.patterns for p in pat.parts)


class CommandRouter:
    def __init__(self) -> None:
        self.commands: list[Command] = []

    def add(self, cmd: Command) -> None:
        self.commands.append(cmd)

    def parse_all(self, text: str, limit: int = 8):
        """Все подходящие команды из ВСЕХ плагинов, лучшие первыми: [(Command, Match)].

        Для каждой команды берётся её лучший шаблон. Ничья по score решается в пользу более конкретного шаблона
        (больше «твёрдых» слов), поэтому «открой последний скачанный файл» обгоняет общее «открой {app}».
        """
        text, _ = strip_wake_word(normalize(text))
        toks = text.split()
        if not toks:
            return []
        out = []
        for cmd in self.commands:
            best = None
            for pat in cmd.patterns:
                m = match_pattern(pat, toks)
                if m and m.score >= MIN_SCORE and (best is None or (m.score, pat.literal_count) > (best.score, best.literals)):
                    m.literals, m.typed = pat.literal_count, pat.typed_count
                    best = m
            if best:
                out.append((cmd, best))
        out.sort(key=lambda cm: (-cm[1].score, -cm[1].literals, -cm[1].typed))
        return out[:limit]

    def parse(self, text: str):
        """-> (Command, Match) | None — самый подходящий кандидат."""
        found = self.parse_all(text, 1)
        return found[0] if found else None

    def suggest(self, text: str, n: int = 3) -> list[str]:
        """Самые похожие шаблоны, когда команда не распознана."""
        text, _ = strip_wake_word(normalize(text))
        scored = []
        for cmd in self.commands:
            for pat in cmd.patterns:
                lit = " ".join(p[1] for p in pat.parts if p[0] == "lit")
                if lit:
                    scored.append((similarity(lit, text), pat.raw))
        scored.sort(reverse=True)
        return [raw for _, raw in scored[:n]]
