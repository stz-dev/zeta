"""Сценарии: набор команд под одним именем. Можно собрать из последних команд контекста:
«открой блокнот» → «таймер на 25 минут» → «сохрани последние 2 команды как сценарий работа» → «запусти сценарий работа».
"""
from __future__ import annotations

import time

from zeta.api import Plugin, Skip
from zeta.parser import normalize, similarity

plugin = Plugin("macros", "Сценарии: несколько команд одной фразой, в том числе из истории диалога", version="1.0", icon="🎬",
                category="Продуктивность", author="Zeta", title="Сценарии")

SEED = {"утро": ["который час", "какой сегодня день недели", "заряд батареи"]}
MAX_STEPS = 12


def _macros(ctx) -> dict:
    m = ctx.store.get("macros")
    if m is None:
        m = dict(SEED)
        ctx.store.set("macros", m)
    return m


def _find(ctx, name: str):
    name = normalize(name)
    best, score = None, 0.0
    for k in _macros(ctx):
        s = max(similarity(normalize(k), name), 0.9 if name in normalize(k) or normalize(k) in name else 0)
        if s > score:
            best, score = k, s
    return best if score >= 0.75 else None


@plugin.command("запусти сценарий {name}", "сценарий {name}", "режим {name}", "run scenario {name}",
                description="Выполнить сценарий по имени: «запусти сценарий утро»")
def run(ctx, name):
    key = _find(ctx, name)
    if key is None:
        raise Skip(f"Нет сценария «{name}». Скажи «какие сценарии»")
    a = ctx.assistant
    if a.session.get("macro_running"):
        return "Сценарий внутри сценария не запускаю"
    a.session["macro_running"] = True
    n0, skipped = len(a.history), 0
    try:
        for phrase in _macros(ctx)[key][:MAX_STEPS]:
            a.handle(phrase)
            if a.pending:               # шаги с подтверждением в сценариях не выполняем
                a.pending = None
                skipped += 1
            time.sleep(0.35)
    finally:
        a.session.pop("macro_running", None)
        del a.history[n0:]              # в контексте остаётся сам сценарий, а не его шаги
    return f"Сценарий «{key}» выполнен" + (f" (пропущено шагов с подтверждением: {skipped})" if skipped else "")


def _save(ctx, name: str, steps: list[str]):
    if not steps:
        return "Нечего сохранять: сначала выполни пару команд"
    macros = _macros(ctx)
    macros[normalize(name)] = steps
    ctx.store.set("macros", macros)
    return f"Сценарий «{name}» сохранён ({len(steps)} шаг.): " + "; ".join(steps)


@plugin.command("сохрани последние {n:int} {k:w} как сценарий {name}", "создай сценарий {name} из последних {n:int} {k:w}",
                description="Собрать сценарий из последних команд контекста")
def save_last(ctx, n, k, name):
    steps = [t.text for t in ctx.history if t.cmd][-n:]
    return _save(ctx, name, steps)


@plugin.command("сохрани последнюю команду как сценарий {name}", "сохрани это как сценарий {name}")
def save_one(ctx, name):
    last = ctx.last
    return _save(ctx, name, [last.text] if last else [])


@plugin.command("какие сценарии", "покажи сценарии", "list scenarios",
                examples=["какие у меня есть сценарии", "что я могу запустить сценарием", "покажи мои сценарии"])
def list_macros(ctx):
    macros = _macros(ctx)
    return "\n".join(f"• {k}: {len(v)} шаг." for k, v in macros.items()) if macros else "Сценариев нет"


@plugin.command("что в сценарии {name}", "покажи сценарий {name}")
def show(ctx, name):
    key = _find(ctx, name)
    return f"«{key}»:\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(_macros(ctx)[key], 1)) if key else f"Нет сценария «{name}»"


@plugin.command("удали сценарий {name}", "delete scenario {name}")
def delete(ctx, name):
    key = _find(ctx, name)
    if key is None:
        return f"Нет сценария «{name}»"

    def yes():
        macros = _macros(ctx)
        macros.pop(key, None)
        ctx.store.set("macros", macros)
        return f"Сценарий «{key}» удалён"
    return ctx.confirm(f"Удалить сценарий «{key}»?", yes)
