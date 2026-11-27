"""Мелочи на каждый день: монетка, кубик, случайное число, пароль, шутки."""
from __future__ import annotations

import random
import secrets
import string

from zeta.api import Plugin
from zeta.winutil import set_clipboard

plugin = Plugin("fun", "Монетка, кубик, случайное число, пароль, шутки", icon="🎲", category="Развлечения", title="Развлечения")

JOKES = [
    "Почему программисты путают Хэллоуин и Рождество? Потому что 31 октября — это 25 декабря.",
    "— Сколько программистов нужно, чтобы поменять лампочку? — Ни одного, это аппаратная проблема.",
    "Жена программисту: «Сходи в магазин, купи батон, а если будут яйца — возьми десяток». Он вернулся с десятью батонами.",
    "Есть всего 10 типов людей: те, кто понимает двоичную систему, и те, кто нет.",
    "Работает — не трогай. Не работает — тоже не трогай, пока не сделаешь резервную копию.",
    "Я бы рассказала шутку про UDP, но не уверена, что она до вас дойдёт.",
]
COMPLIMENTS = ["Ты отлично справляешься!", "У тебя хороший вкус на ассистентов.", "Сегодня определённо продуктивный день.",
               "Ты умеешь ставить интересные задачи."]


@plugin.command("подбрось монетку", "орёл или решка", "flip a coin",
                examples=["брось монетку", "кинь монетку чтобы решить", "давай решим жребием", "орёл или решка выпало"])
def coin(ctx):
    return random.choice(["Орёл", "Решка"])


@plugin.command("брось кубик", "кинь кубик", "roll a dice", examples=["кинь игральную кость", "брось кость", "выпади мне число на кубике"])
def dice(ctx):
    return f"Выпало {random.randint(1, 6)}"


@plugin.command("выбери число от {a:int} до {b:int}", "случайное число от {a:int} до {b:int}", "random number from {a:int} to {b:int}")
def rand(ctx, a, b):
    lo, hi = sorted((a, b))
    return f"Выпало {random.randint(lo, hi)}"


@plugin.command("придумай пароль", "сгенерируй пароль", "generate password",
                examples=["мне нужен надёжный пароль", "создай случайный пароль", "дай новый пароль"],
                description="Пароль 16 символов — копируется в буфер, вслух не произносится")
def password(ctx):
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_"
    pwd = "".join(secrets.choice(alphabet) for _ in range(16))
    set_clipboard(pwd)
    return "Пароль из 16 символов скопирован в буфер обмена"


@plugin.command("расскажи шутку", "пошути", "tell a joke", examples=["рассмеши меня", "расскажи что-нибудь смешное", "хочу анекдот"])
def joke(ctx):
    return random.choice(JOKES)


@plugin.command("скажи комплимент", "похвали меня", "compliment me", examples=["сделай мне приятное", "подними мне настроение"])
def compliment(ctx):
    return random.choice(COMPLIMENTS)
