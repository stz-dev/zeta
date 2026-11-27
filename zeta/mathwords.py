"""Числа и арифметика, сказанные словами: «двенадцать множить пять», «сто двадцать плюс тридцать пять»,
«две целых пять десятых», «три в квадрате», «корень из шестнадцати».

Устойчиво к ошибкам распознавания речи: операторы и числительные сравниваются нечётко («множить» → «умножить»).
Никакого eval: выражение разбирается через ast с белым списком операций.
"""
from __future__ import annotations

import ast
import math
import operator
import re

try:
    from rapidfuzz import fuzz as _fuzz

    def _sim(a: str, b: str) -> float:
        return _fuzz.ratio(a, b) / 100.0
except ImportError:  # pragma: no cover
    from difflib import SequenceMatcher

    def _sim(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()

UNITS = {"ноль": 0, "нуль": 0, "один": 1, "одна": 1, "одно": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
         "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13,
         "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19}
TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90}
HUNDREDS = {"сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500, "шестьсот": 600, "семьсот": 700,
            "восемьсот": 800, "девятьсот": 900}
SCALES = {"тысяча": 10 ** 3, "тысячи": 10 ** 3, "тысяч": 10 ** 3, "тысячу": 10 ** 3, "миллион": 10 ** 6, "миллиона": 10 ** 6,
          "миллионов": 10 ** 6, "миллиард": 10 ** 9, "миллиарда": 10 ** 9, "миллиардов": 10 ** 9}
SPECIAL = {"полтора": 1.5, "полторы": 1.5, "половина": 0.5, "полтысячи": 500}
EN = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
      "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
      "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
      "hundred": 100, "thousand": 1000, "million": 10 ** 6}
FRACTION_DEN = {"десятых": 10, "десятая": 10, "сотых": 100, "сотая": 100, "тысячных": 1000, "тысячная": 1000}

_ALL = {**{k: ("u", v) for k, v in UNITS.items()}, **{k: ("t", v) for k, v in TENS.items()}, **{k: ("h", v) for k, v in HUNDREDS.items()},
        **{k: ("s", v) for k, v in SCALES.items()}, **{k: ("x", v) for k, v in SPECIAL.items()},
        **{k: ("e", v) for k, v in EN.items()}}
_FUZZY_KEYS = [k for k in _ALL if len(k) >= 4]
_NUM = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def _word(tok: str):
    if tok in _ALL:
        return _ALL[tok]
    if len(tok) >= 4:   # «двенадцати», «пятью», опечатки распознавания
        best = max(_FUZZY_KEYS, key=lambda k: _sim(tok, k))
        if _sim(tok, best) >= 0.86 and abs(len(tok) - len(best)) <= 3:
            return _ALL[best]
    return None


def read_number(tokens: list[str], i: int = 0):
    """Читает число с позиции i. -> (значение, индекс_после) или None."""
    if i >= len(tokens):
        return None
    if _NUM.match(tokens[i]):
        v = float(tokens[i].replace(",", "."))
        return (int(v) if v.is_integer() and "." not in tokens[i] and "," not in tokens[i] else v), i + 1
    total, cur, j, seen = 0, 0, i, False
    while j < len(tokens):
        w = _word(tokens[j])
        if w is None:
            break
        kind, v = w
        if kind == "x":
            return v, j + 1
        if kind == "s":
            total += max(cur, 1) * v
            cur = 0
        elif kind == "e" and v >= 100:
            cur = max(cur, 1) * v if v == 100 else cur
            if v >= 1000:
                total += max(cur, 1) * v
                cur = 0
        else:
            cur += v
        seen = True
        j += 1
    if not seen:
        return None
    value = total + cur
    # «две целых пять десятых»
    if j < len(tokens) and tokens[j].startswith("цел"):
        frac = read_number(tokens, j + 1)
        if frac and frac[1] < len(tokens) and tokens[frac[1]] in FRACTION_DEN:
            return value + frac[0] / FRACTION_DEN[tokens[frac[1]]], frac[1] + 1
        if frac:
            return value + frac[0] / 10 ** len(str(int(frac[0]))), frac[1]
    return value, j


def parse_int(tokens: list[str]) -> int | None:
    """Для слотов {n:int}: все слова — одно целое число."""
    r = read_number(tokens, 0) if tokens else None
    if r and r[1] == len(tokens) and float(r[0]).is_integer():
        return int(r[0])
    return None


# ---------- арифметика ----------
OPS = {
    "+": ["плюс", "прибавить", "прибавь", "добавить", "добавь", "сложить", "сложи"],
    "-": ["минус", "вычесть", "вычти", "отнять", "отними"],
    "*": ["умножить", "умножь", "помножить", "множить", "помножь", "умножения"],
    "/": ["разделить", "раздели", "поделить", "подели", "делить", "делённое", "деленное"],
}
OP_WORDS = {w: op for op, ws in OPS.items() for w in ws}
FILLER = {"сколько", "будет", "это", "равно", "получится", "чему", "равняется", "посчитай", "вычисли", "реши", "то", "на", "ответ"}
SYMBOLS = {"+": "+", "-": "-", "−": "-", "–": "-", "*": "*", "×": "*", "х": "*", "x": "*", "/": "/", "÷": "/", ":": "/", "^": "**"}
SPOKEN = {"+": "плюс", "-": "минус", "*": "умножить на", "/": "разделить на", "**": "в степени"}
SHOWN = {"+": "+", "-": "−", "*": "×", "/": "÷", "**": "^"}


class MathError(ValueError):
    pass


def _op_word(tok: str):
    if tok in OP_WORDS:
        return OP_WORDS[tok]
    if len(tok) >= 5:
        best = max(OP_WORDS, key=lambda k: _sim(tok, k))
        if _sim(tok, best) >= 0.8:
            return OP_WORDS[best]
    return None


def _tokens(text: str) -> list[str]:
    t = text.lower().replace("ё", "е").replace("ё", "е")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    return re.findall(r"\d+(?:\.\d+)?|[+\-−–*×/÷:^()]|[^\W\d_]+", t)


def to_tokens(text: str):
    """Текст → список ('n', число) / ('o', оператор) / ('(' | ')'). MathError, если встретилось что-то лишнее."""
    toks, out, i = _tokens(text), [], 0
    while i < len(toks):
        tok = toks[i]
        if tok in ("(", ")"):
            out.append((tok, tok)); i += 1; continue
        if tok in ("корень", "корня") and i + 1 < len(toks):
            j = i + 2 if toks[i + 1] == "из" else i + 1
            num = read_number(toks, j)
            if not num:
                raise MathError("после «корень из» нужно число")
            out.append(("f", ("sqrt", num[0]))); i = num[1]; continue
        if tok == "в" and i + 1 < len(toks) and toks[i + 1] in ("степени", "степень"):
            num = read_number(toks, i + 2)
            if not num:
                raise MathError("после «в степени» нужно число")
            out.append(("o", "**")); out.append(("n", num[0])); i = num[1]; continue
        if tok == "в" and i + 1 < len(toks) and toks[i + 1] in ("квадрате", "квадрат", "кубе", "куб"):
            out.append(("o", "**")); out.append(("n", 2 if toks[i + 1].startswith("квадрат") else 3)); i += 2; continue
        num = read_number(toks, i)
        if num:
            out.append(("n", num[0])); i = num[1]; continue
        op = SYMBOLS.get(tok) or _op_word(tok)
        if op:
            out.append(("o", op)); i += 1
            if i < len(toks) and toks[i] == "на" and op in ("*", "/"):   # «умножить НА пять»
                i += 1
            continue
        if tok in FILLER:
            i += 1; continue
        raise MathError(f"непонятное слово: {tok}")
    return out


_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.Mod: operator.mod}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 1000 or abs(a) > 10 ** 12):
            raise MathError("слишком большая степень")
        return _BIN[type(node.op)](a, b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sqrt" and len(node.args) == 1:
        v = _eval(node.args[0])
        if v < 0:
            raise MathError("корень из отрицательного числа")
        return math.sqrt(v)
    raise MathError("недопустимое выражение")


def fmt(x: float) -> str:
    if isinstance(x, float) and x.is_integer() and abs(x) < 10 ** 15:
        x = int(x)
    if isinstance(x, int):
        return str(x)
    return f"{x:.6g}" if abs(x) < 10 ** 15 else f"{x:.6e}"


def calculate(text: str):
    """-> (значение, показ «12 × 5 = 60», для озвучки «12 умножить на 5 будет 60»). MathError при неудаче."""
    seq = to_tokens(text)
    if not any(k == "n" or k == "f" for k, _ in seq):
        raise MathError("нет чисел")
    code, shown, spoken, prev = [], [], [], None
    for kind, v in seq:
        if kind == "n":
            code.append(repr(v)); shown.append(fmt(v)); spoken.append(fmt(v))
        elif kind == "f":
            code.append(f"sqrt({v[1]!r})"); shown.append(f"√{fmt(v[1])}"); spoken.append(f"корень из {fmt(v[1])}")
        elif kind == "o":
            code.append(v); shown.append(SHOWN[v]); spoken.append(SPOKEN[v])
        else:
            code.append(v); shown.append(v); spoken.append("скобка открывается" if v == "(" else "скобка закрывается")
    expr = " ".join(code)
    try:
        value = _eval(ast.parse(expr, mode="eval"))
    except ZeroDivisionError:
        raise MathError("На ноль делить нельзя") from None
    except SyntaxError:
        raise MathError("не получилось разобрать выражение") from None
    except OverflowError:
        raise MathError("слишком большое число") from None
    if isinstance(value, complex):
        raise MathError("результат не вещественное число")
    res = fmt(value)
    return value, f"{' '.join(shown)} = {res}", f"{' '.join(spoken)} будет {res}"


def looks_like_math(text: str) -> bool:
    """Фраза целиком — арифметика («двенадцать умножить на пять»): два числа и оператор, больше ничего."""
    try:
        seq = to_tokens(text)
    except MathError:
        return False
    nums = sum(1 for k, _ in seq if k in ("n", "f"))
    ops = sum(1 for k, _ in seq if k == "o")
    return nums >= 2 and ops >= 1
