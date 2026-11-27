"""Таймеры, будильник, напоминания, помодоро."""
from __future__ import annotations

import datetime as dt
import itertools
import threading
import time
import winsound

from zeta.api import Plugin
from zeta.winutil import plural

plugin = Plugin("timers", "Таймеры, будильник, напоминания и помодоро", icon="⏱", category="Продуктивность", title="Таймеры и будильник")

_UNITS = (("сек", 1), ("мин", 60), ("час", 3600), ("sec", 1), ("min", 60), ("hour", 3600))
_ids = itertools.count(1)
ACTIVE: dict[int, dict] = {}


def _seconds(n: int, unit: str):
    u = unit.lower()
    for prefix, mult in _UNITS:
        if u.startswith(prefix):
            return n * mult
    return None


def _human(sec: int) -> str:
    sec = int(round(sec))
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    parts = []
    if h:
        parts.append(f"{h} {plural(h, ('час', 'часа', 'часов'))}")
    if m:
        parts.append(f"{m} {plural(m, ('минута', 'минуты', 'минут'))}")
    if s or not parts:
        parts.append(f"{s} {plural(s, ('секунда', 'секунды', 'секунд'))}")
    return " ".join(parts)


def _beep() -> None:
    for f in (880, 1175, 1568):
        winsound.Beep(f, 120)


def _start(ctx, seconds: float, label: str, then=None) -> int:
    tid = next(_ids)

    def fire():
        ACTIVE.pop(tid, None)
        ctx.notify(label, "Таймер")
        threading.Thread(target=_beep, daemon=True).start()
        if then:
            then()

    t = threading.Timer(seconds, fire)
    t.daemon = True
    ACTIVE[tid] = {"label": label, "end": time.time() + seconds, "timer": t}
    t.start()
    return tid


@plugin.command("таймер на {n:int} {unit:w}", "поставь таймер на {n:int} {unit:w}", "засеки {n:int} {unit:w}",
                "timer for {n:int} {unit:w}", description="Таймер: «таймер на 5 минут»")
def timer(ctx, n, unit):
    secs = _seconds(n, unit)
    if secs is None or secs <= 0:
        return "Не поняла единицу времени: скажи секунды, минуты или часы"
    _start(ctx, secs, f"Таймер на {_human(secs)} сработал!")
    return f"Таймер на {_human(secs)} запущен"


@plugin.command("таймер на {n:int} {unit:w} и {m:int} {unit2:w}", "поставь таймер на {n:int} {unit:w} и {m:int} {unit2:w}",
                description="Составное время: «таймер на 2 минуты и 30 секунд»")
def timer_combo(ctx, n, unit, m, unit2):
    a, b = _seconds(n, unit), _seconds(m, unit2)
    if a is None or b is None or a + b <= 0:
        return "Не поняла время. Например: «таймер на 2 минуты и 30 секунд»"
    _start(ctx, a + b, f"Таймер на {_human(a + b)} сработал!")
    return f"Таймер на {_human(a + b)} запущен"


@plugin.command("таймер на полчаса", "поставь таймер на полчаса")
def timer_half(ctx):
    _start(ctx, 1800, "Полчаса прошло!")
    return "Таймер на полчаса запущен"


@plugin.command("напомни через {n:int} {unit:w} {text}", "remind me in {n:int} {unit:w} {text}",
                description="Напоминание: «напомни через 10 минут позвонить маме»", atomic=True)
def remind(ctx, n, unit, text):
    secs = _seconds(n, unit)
    if secs is None or secs <= 0:
        return "Не поняла, через сколько напомнить"
    _start(ctx, secs, f"Напоминание: {text}")
    return f"Напомню через {_human(secs)}: {text}"


def _alarm(ctx, h, m):
    if not (0 <= h < 24 and 0 <= m < 60):
        return "Не поняла время будильника"
    now = dt.datetime.now()
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    _start(ctx, (target - now).total_seconds(), f"Будильник! Уже {h:02d}:{m:02d}")
    return f"Будильник на {h:02d}:{m:02d} ({'завтра' if target.date() != now.date() else 'сегодня'})"


@plugin.command("будильник на {h:int} часов {m:int} минут", "будильник на {h:int} {m:int}",
                "разбуди меня в {h:int} {m:int}", "set alarm for {h:int} {m:int}", description="Будильник: «будильник на 7 30»")
def alarm_hm(ctx, h, m):
    return _alarm(ctx, h, m)


@plugin.command("будильник на {h:int} часов", "будильник на {h:int} утра", "разбуди меня в {h:int} часов")
def alarm_h(ctx, h):
    return _alarm(ctx, h, 0)


@plugin.command("запусти помодоро", "включи помодоро", "start pomodoro", description="25 минут работы, затем 5 минут отдыха",
                examples=["давай поработаем по помодоро", "начинаем рабочую сессию", "засеки двадцать пять минут работы",
                          "включи рабочий таймер", "хочу сосредоточиться на работе"])
def pomodoro(ctx):
    def rest():
        _start(ctx, 300, "Перерыв закончился — пора работать!")

    _start(ctx, 1500, "Помодоро: 25 минут прошло, отдохни 5 минут!", then=rest)
    return "Помодоро запущено: 25 минут работы, потом 5 минут отдыха"


@plugin.command("какие таймеры", "покажи таймеры", "сколько осталось", "list timers",
                examples=["что там с таймерами", "сколько времени осталось на таймере", "какие у меня сейчас таймеры",
                          "покажи активные таймеры"])
def list_timers(ctx):
    if not ACTIVE:
        return "Активных таймеров нет"
    now = time.time()
    return "\n".join(f"• {t['label']} — через {_human(t['end'] - now)}" for t in sorted(ACTIVE.values(), key=lambda x: x["end"]))


@plugin.command("отмени таймеры", "сбрось все таймеры", "cancel timers",
                examples=["останови все таймеры", "убери таймеры", "отключи будильник"])
def cancel_timers(ctx):
    n = len(ACTIVE)
    for t in list(ACTIVE.values()):
        t["timer"].cancel()
    ACTIVE.clear()
    return f"Отменила таймеров: {n}" if n else "Таймеров и не было"
