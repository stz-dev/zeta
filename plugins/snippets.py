"""Сниппеты: заготовки текста (подпись, адрес, ответ на частый вопрос) и вставка голосом в активное окно."""
from __future__ import annotations

import time

from zeta.api import Plugin
from zeta.parser import normalize, similarity
from zeta.winutil import get_clipboard, set_clipboard, type_text

plugin = Plugin("snippets", "Текстовые заготовки: сохранить, вставить в любое окно, скопировать", version="1.0", icon="✂️",
                category="Ввод", author="Zeta", title="Сниппеты")


def _all(ctx) -> dict:
    return ctx.store.get("snippets", {})


def _find(ctx, name: str):
    name = normalize(name)
    best, score = None, 0.0
    for k in _all(ctx):
        s = max(similarity(k, name), 0.9 if name and (name in k or k in name) else 0)
        if s > score:
            best, score = k, s
    return best if score >= 0.75 else None


@plugin.command("запомни сниппет {name} это {text}", "сохрани сниппет {name} это {text}",
                description="Сохранить заготовку голосом: «запомни сниппет подпись это с уважением, Иван»", atomic=True)
def add_text(ctx, name, text):
    data = _all(ctx)
    data[normalize(name)] = text
    ctx.store.set("snippets", data)
    return f"Сниппет «{name}» сохранён"


@plugin.command("сохрани сниппет {name}", "сохрани буфер обмена как сниппет {name}",
                description="Сохранить то, что сейчас скопировано в буфере обмена")
def add_clip(ctx, name):
    text = get_clipboard().strip()
    if not text:
        return "Буфер обмена пуст"
    data = _all(ctx)
    data[normalize(name)] = text
    ctx.store.set("snippets", data)
    return f"Сниппет «{name}» сохранён из буфера ({len(text)} симв.)"


@plugin.command("вставь сниппет {name}", "напечатай сниппет {name}", "insert snippet {name}",
                description="Печатает сниппет в окно в фокусе (через 1 секунду)")
def insert(ctx, name):
    key = _find(ctx, name)
    if key is None:
        return f"Нет сниппета «{name}»"
    time.sleep(1.0)
    type_text(_all(ctx)[key])
    return None


@plugin.command("скопируй сниппет {name}", "copy snippet {name}")
def copy(ctx, name):
    key = _find(ctx, name)
    if key is None:
        return f"Нет сниппета «{name}»"
    set_clipboard(_all(ctx)[key])
    return f"Сниппет «{key}» скопирован в буфер"


@plugin.command("какие сниппеты", "покажи сниппеты", "list snippets",
                examples=["какие у меня есть заготовки", "покажи мои сниппеты", "какие тексты я сохранял"])
def list_all(ctx):
    data = _all(ctx)
    return "\n".join(f"• {k}: {v[:40]}{'…' if len(v) > 40 else ''}" for k, v in data.items()) if data else "Сниппетов пока нет"


@plugin.command("удали сниппет {name}", "delete snippet {name}")
def delete(ctx, name):
    key = _find(ctx, name)
    if key is None:
        return f"Нет сниппета «{name}»"

    def yes():
        data = _all(ctx)
        data.pop(key, None)
        ctx.store.set("snippets", data)
        return f"Сниппет «{key}» удалён"
    return ctx.confirm(f"Удалить сниппет «{key}»?", yes)
