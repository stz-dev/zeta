"""Самочувствие: счётчик воды, регулярные напоминания (перерыв, правило 20-20-20), советы."""
from __future__ import annotations

import datetime as dt
import itertools
import random
import threading
import winsound

from zeta.api import Plugin
from zeta.winutil import plural

plugin = Plugin("wellbeing", "Вода, перерывы и напоминания «каждые N минут»", version="1.0", icon="🌿", category="Здоровье",
                author="Zeta", title="Самочувствие")

GOAL = 8
TIPS = [
    "Встань, разомни шею: медленно наклони голову к каждому плечу.",
    "Посмотри вдаль на 20 секунд — глазам нужен отдых от экрана.",
    "Выпрями спину и опусти плечи. Сделай глубокий вдох на четыре счёта.",
    "Пройдись по комнате две минуты — это лучше ещё одной чашки кофе.",
    "Потянись вверх, сцепив руки в замок, и задержись на пять секунд.",
]
_ids = itertools.count(1)
REMINDERS: dict[int, dict] = {}
_UNITS = (("сек", 1), ("мин", 60), ("час", 3600))


def _secs(n: int, unit: str):
    return next((n * m for p, m in _UNITS if unit.lower().startswith(p)), None)


def _start(ctx, interval: float, text: str) -> int:
    rid = next(_ids)
    rec = {"text": text, "interval": interval}
    REMINDERS[rid] = rec

    def fire():
        if rid not in REMINDERS:
            return
        ctx.notify(text, "Напоминание")
        threading.Thread(target=lambda: winsound.Beep(988, 150), daemon=True).start()
        rec["timer"] = threading.Timer(interval, fire)
        rec["timer"].daemon = True
        rec["timer"].start()

    rec["timer"] = threading.Timer(interval, fire)
    rec["timer"].daemon = True
    rec["timer"].start()
    return rid


def _human(sec: float) -> str:
    m = round(sec / 60)
    return f"{m} {plural(m, ('минуту', 'минуты', 'минут'))}" if m else f"{int(sec)} сек."


# ---------- вода ----------
def _water(ctx) -> int:
    d = ctx.store.get("water", {})
    return d["count"] if d.get("date") == dt.date.today().isoformat() else 0


def _add_water(ctx, k: int) -> str:
    total = _water(ctx) + k
    ctx.store.set("water", {"date": dt.date.today().isoformat(), "count": total})
    goal = ctx.plugin_config.get("goal", GOAL)
    tail = " Дневная норма выполнена! 🎉" if total >= goal else f" До нормы ещё {goal - total}."
    return f"Засчитано! Сегодня {total} из {goal}.{tail}"


@plugin.command("я выпил стакан воды", "выпил стакан воды", "я выпила стакан воды", "выпил воды", "i drank water",
                description="Отметить стакан воды")
def drink(ctx):
    return _add_water(ctx, 1)


@plugin.command("я выпил {n:int} {w:w} воды", "я выпила {n:int} {w:w} воды", description="Отметить несколько стаканов")
def drink_many(ctx, n, w):
    return _add_water(ctx, max(1, min(n, 10)))


@plugin.command("сколько воды я выпил", "сколько стаканов воды сегодня", "water today",
                examples=["сколько я сегодня пил воды", "достаточно ли я пью воды", "сколько стаканов осталось до нормы"])
def water_today(ctx):
    n, goal = _water(ctx), ctx.plugin_config.get("goal", GOAL)
    return f"Сегодня {n} из {goal} {plural(goal, ('стакана', 'стаканов', 'стаканов'))} воды"


# ---------- напоминания ----------
@plugin.command("напоминай каждые {n:int} {unit:w} {text}", "remind me every {n:int} {unit:w} {text}",
                description="Повторяющееся напоминание: «напоминай каждые 30 минут пить воду»", atomic=True)
def every(ctx, n, unit, text):
    sec = _secs(n, unit)
    if not sec or sec < 30:
        return "Не поняла интервал. Например: «напоминай каждые 30 минут пить воду»"
    _start(ctx, sec, text)
    return f"Буду напоминать каждые {_human(sec)}: {text}"


@plugin.command("включи напоминания о перерывах", "напоминай о перерывах", "start break reminders",
                examples=["хочу чтобы ты напоминала мне отдыхать", "напоминай мне делать перерывы в работе", "следи за тем чтобы я отдыхал"])
def breaks(ctx):
    _start(ctx, 45 * 60, "Пора сделать перерыв: встань и потянись. " + random.choice(TIPS))
    return "Буду напоминать о перерыве каждые 45 минут"


@plugin.command("правило двадцать двадцать двадцать", "включи заботу о глазах", "eye care",
                description="Каждые 20 минут — посмотреть вдаль на 20 секунд")
def eyes(ctx):
    _start(ctx, 20 * 60, "Посмотри вдаль на 20 секунд — отдых для глаз")
    return "Каждые 20 минут буду напоминать отдохнуть глазам"


@plugin.command("какие напоминания", "покажи повторяющиеся напоминания", "list reminders",
                examples=["какие у меня повторяющиеся напоминания", "что ты мне регулярно напоминаешь"])
def list_reminders(ctx):
    if not REMINDERS:
        return "Повторяющихся напоминаний нет"
    return "\n".join(f"• каждые {_human(r['interval'])}: {r['text'][:60]}" for r in REMINDERS.values())


@plugin.command("отключи напоминания", "хватит напоминать", "stop reminders",
                examples=["перестань мне напоминать", "выключи все напоминания", "больше не напоминай"])
def stop(ctx):
    n = len(REMINDERS)
    for r in list(REMINDERS.values()):
        r["timer"].cancel()
    REMINDERS.clear()
    return f"Отключила напоминаний: {n}" if n else "Напоминаний и не было"


@plugin.command("дай совет для здоровья", "разминка", "health tip",
                examples=["посоветуй как размяться", "что сделать чтобы не болела спина", "хочу немного размяться"])
def tip(ctx):
    return random.choice(TIPS)
