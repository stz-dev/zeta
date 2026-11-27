"""Пример пользовательского плагина: голосовые заметки + таймер.

Скопируй этот файл, поменяй фразы и функции — это всё, что нужно для своего плагина.
"""
import datetime as dt
from pathlib import Path

from zeta.api import Plugin

plugin = Plugin("notes", "Голосовые заметки в notes.txt (пример пользовательского плагина)", version="0.2", icon="📝",
                category="Продуктивность", author="Вы", title="Заметки")

NOTES = Path(__file__).resolve().parent.parent / "notes.txt"


@plugin.command("запиши {text}", "заметка {text}", "note {text}", atomic=True)
def add_note(ctx, text):
    """Сохранить заметку в notes.txt"""
    with NOTES.open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}  {text}\n")
    return "Записала"


@plugin.command("прочитай заметки", "что я записывал", "read notes",
                examples=["покажи мои заметки", "что у меня в заметках", "зачитай записи", "что я сохранял раньше", "show my notes"])
def read_notes(ctx):
    if not NOTES.exists():
        return "Заметок пока нет"
    lines = NOTES.read_text(encoding="utf-8").strip().splitlines()[-3:]
    return "Последние заметки: " + " | ".join(l[17:].strip() for l in lines)
