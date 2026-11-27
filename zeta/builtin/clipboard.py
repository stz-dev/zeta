"""Буфер обмена и голосовой ввод текста в активное окно."""
from __future__ import annotations

import time

from zeta.api import Plugin
from zeta.winutil import get_clipboard, set_clipboard, type_text

plugin = Plugin("clipboard", "Буфер обмена и диктовка текста", icon="📋", category="Ввод", title="Буфер обмена и диктовка")


@plugin.command("прочитай буфер обмена", "что в буфере обмена", "read clipboard",
                examples=["что я скопировал", "зачитай что в буфере", "что у меня скопировано"])
def read(ctx):
    text = get_clipboard().strip()
    if not text:
        return "Буфер обмена пуст"
    return text if len(text) <= 300 else text[:300] + "… (обрезано)"


@plugin.command("скопируй {text}", "copy {text}", description="Положить сказанный текст в буфер обмена", atomic=True)
def copy(ctx, text):
    return f"Скопировала: {text}" if set_clipboard(text) else "Не удалось открыть буфер обмена"


@plugin.command("очисти буфер обмена", "clear clipboard", examples=["сотри буфер обмена", "убери скопированное"])
def clear(ctx):
    set_clipboard("")
    return "Буфер обмена очищен"


@plugin.command("напечатай {text}", "набери {text}", "диктуй {text}", "type {text}",
                description="Печатает текст в окно, которое в фокусе (через 1 секунду после команды)", atomic=True)
def dictate(ctx, text):
    time.sleep(1.0)  # время переключиться на нужное окно, если команда дана голосом
    type_text(text)
    return None
