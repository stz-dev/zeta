"""Расходы: «потратил 250 на кофе» → «сколько я потратил за месяц» → «на что трачу больше всего»."""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from zeta.api import Plugin
from zeta.parser import normalize

plugin = Plugin("expenses", "Учёт расходов голосом: записывает траты и считает итоги", version="1.0", icon="💸",
                category="Продуктивность", author="Zeta", title="Расходы")


def _items(ctx) -> list[dict]:
    return ctx.store.get("items", [])


def _cur(ctx) -> str:
    return ctx.plugin_config.get("currency", "₽")


def _sum(items) -> int:
    return sum(i["amount"] for i in items)


def _period(ctx, days: int | None = None, month: bool = False):
    today = dt.date.today()
    out = []
    for i in _items(ctx):
        d = dt.date.fromisoformat(i["date"])
        if (days is not None and (today - d).days < days) or (month and (d.year, d.month) == (today.year, today.month)):
            out.append(i)
    return out


@plugin.command("потратил {n:int} на {cat}", "купил {cat} за {n:int}", "расход {n:int} на {cat}", "spent {n:int} on {cat}",
                description="Записать трату: «потратил 250 на кофе»", atomic=True)
def spend(ctx, n, cat):
    items = _items(ctx)
    items.append({"date": dt.date.today().isoformat(), "amount": n, "cat": normalize(cat)})
    ctx.store.set("items", items)
    return f"Записала: {cat} — {n} {_cur(ctx)}. Сегодня всего {_sum(_period(ctx, 1))} {_cur(ctx)}"


@plugin.command("сколько я потратил сегодня", "расходы за сегодня",
                examples=["сколько денег я сегодня потратил", "какие у меня расходы за день", "сколько ушло денег сегодня"])
def today(ctx):
    items = _period(ctx, 1)
    return f"Сегодня потрачено {_sum(items)} {_cur(ctx)} ({len(items)} покупок)" if items else "Сегодня трат нет"


@plugin.command("сколько я потратил за неделю", "расходы за неделю",
                examples=["сколько денег ушло за неделю", "какие расходы за последние семь дней"])
def week(ctx):
    items = _period(ctx, 7)
    return f"За 7 дней потрачено {_sum(items)} {_cur(ctx)}" if items else "За неделю трат нет"


@plugin.command("сколько я потратил за месяц", "расходы за месяц",
                examples=["сколько денег ушло в этом месяце", "какие расходы за месяц", "сколько я истратил за этот месяц"])
def month(ctx):
    items = _period(ctx, month=True)
    return f"В этом месяце потрачено {_sum(items)} {_cur(ctx)}" if items else "В этом месяце трат нет"


@plugin.command("на что я трачу больше всего", "самые большие расходы",
                examples=["куда уходит больше всего денег", "на что я трачу деньги", "какие у меня главные траты"])
def top(ctx):
    items = _period(ctx, month=True)
    if not items:
        return "В этом месяце трат нет"
    by = defaultdict(int)
    for i in items:
        by[i["cat"]] += i["amount"]
    best = sorted(by.items(), key=lambda kv: -kv[1])[:3]
    return "Больше всего за месяц:\n" + "\n".join(f"• {c} — {a} {_cur(ctx)}" for c, a in best)


@plugin.command("удали последний расход", "отмени последнюю трату", "undo expense")
def undo(ctx):
    items = _items(ctx)
    if not items:
        return "Расходов нет"
    gone = items.pop()
    ctx.store.set("items", items)
    return f"Удалила: {gone['cat']} — {gone['amount']} {_cur(ctx)}"
