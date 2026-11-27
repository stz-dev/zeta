"""Контекст диалога: повтор, уточнения «а для …», «закрой его», история."""
from __future__ import annotations

from zeta.api import Plugin

plugin = Plugin("context", "Помнит ход разговора: «повтори», «а на 10 минут?», «закрой его»", icon="🧠",
                category="Система", title="Контекст диалога")


def _off(ctx):
    return None if ctx.assistant.context_on else "Контекст диалога выключен в настройках"


@plugin.command("повтори", "ещё раз", "снова", "повтори команду", "do it again", meta=True,
                description="Выполнить последнюю команду ещё раз",
                examples=["сделай это ещё раз", "давай по новой", "повтори последнее", "а теперь так же ещё раз"])
def repeat(ctx):
    if off := _off(ctx):
        return off
    last = ctx.last
    if not last:
        return "Пока нечего повторять"
    ctx.assistant.rerun(last)
    return None


@plugin.command("что ты сказала", "повтори ответ", "повтори что ты сказала", "what did you say", meta=True,
                description="Повторить последний ответ голосом",
                examples=["не расслышал, повтори", "ещё раз скажи что ты ответила", "что ты только что сказала"])
def say_again(ctx):
    return ctx.assistant.last_reply or "Я пока ничего не говорила"


@plugin.command("а {text}", "а теперь {text}", "то же самое для {text}", "а для {text}", meta=True,
                description="Уточнение к прошлой команде: после «таймер на 5 минут» → «а на 10»", atomic=True)
def follow(ctx, text):
    if off := _off(ctx):
        return off
    ctx.assistant.follow_up(text)
    return None


@plugin.command("что я просил", "история команд", "что я говорил", "what did i ask", meta=True,
                examples=["что я делал до этого", "покажи последние команды", "напомни что я просил"])
def history(ctx):
    items = [t for t in ctx.history if t.cmd][-6:]
    if not items:
        return "Контекст пуст"
    return "\n".join(f"{i}. {t.text}" for i, t in enumerate(reversed(items), 1))


@plugin.command("забудь контекст", "начнём сначала", "forget context", meta=True,
                examples=["очисти контекст", "забудь что я просил", "давай с чистого листа"])
def forget(ctx):
    ctx.assistant.clear_context()
    return "Контекст очищен"
