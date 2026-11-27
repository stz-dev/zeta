"""Календарь: день недели, сколько дней до нового года, какая дата будет через N дней."""
from __future__ import annotations

import calendar
import datetime as dt

from zeta.api import Plugin
from zeta.winutil import plural

plugin = Plugin("calendar_helper", "Дни недели, обратный отсчёт и даты", version="1.0", icon="📅", category="Продуктивность",
                author="Zeta", title="Календарь")

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
DAYS = ("день", "дня", "дней")


def _human(d: dt.date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}, {WEEKDAYS[d.weekday()]}"


@plugin.command("какой сегодня день недели", "какой день недели", "what day of the week is it",
                examples=["какой сегодня день", "подскажи день недели", "что за день сегодня"])
def weekday(ctx):
    return f"Сегодня {_human(dt.date.today())}"


@plugin.command("сколько дней до нового года", "до нового года",
                examples=["когда новый год", "сколько осталось до нового года", "как скоро новый год"])
def new_year(ctx):
    today = dt.date.today()
    n = (dt.date(today.year + 1, 1, 1) - today).days
    return f"До Нового года {n} {plural(n, DAYS)}"


@plugin.command("сколько дней до выходных", "когда выходные",
                examples=["скоро выходные", "сколько ещё работать до выходных", "через сколько суббота"])
def weekend(ctx):
    wd = dt.date.today().weekday()
    if wd >= 5:
        return "Выходные уже идут!"
    n = 5 - wd
    return f"До выходных {n} {plural(n, DAYS)}"


@plugin.command("какая дата будет через {n:int} {unit:w}", "какое число будет через {n:int} {unit:w}", "date in {n:int} {unit:w}",
                description="Дата через N дней, недель или месяцев")
def date_in(ctx, n, unit):
    today, u = dt.date.today(), unit.lower()
    if u.startswith(("ден", "дн", "сут", "day")):
        target = today + dt.timedelta(days=n)
    elif u.startswith(("нед", "week")):
        target = today + dt.timedelta(weeks=n)
    elif u.startswith(("мес", "month")):
        m = today.month - 1 + n
        y, m = today.year + m // 12, m % 12 + 1
        target = dt.date(y, m, min(today.day, calendar.monthrange(y, m)[1]))
    else:
        return "Скажи, например: «через 10 дней», «через 2 недели», «через 3 месяца»"
    return _human(target) + f", {target.year}"


@plugin.command("какая сейчас неделя года", "номер недели", "week number",
                examples=["какая по счёту неделя", "какой номер недели в году"])
def week_no(ctx):
    return f"Идёт {dt.date.today().isocalendar()[1]}-я неделя года"


@plugin.command("сколько дней в этом месяце", "дней в месяце", examples=["сколько дней в текущем месяце"])
def days_in_month(ctx):
    t = dt.date.today()
    n = calendar.monthrange(t.year, t.month)[1]
    left = n - t.day
    return f"В этом месяце {n} {plural(n, DAYS)}, до конца осталось {left}"
