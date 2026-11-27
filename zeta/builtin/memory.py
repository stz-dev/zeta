"""Память ассистента: запоминает, что вы о себе скажете, и вспоминает по вопросу. Данные — в data/memory.json."""
from __future__ import annotations

from zeta.api import Plugin, Reply

plugin = Plugin("memory", "Помнит ваше имя, город, предпочтения и всё, что просите запомнить — даже после перезапуска", version="2.0",
                icon="🧠", category="Память", author="Zeta", title="Память ассистента")

OFF = "Память выключена. Включить её можно на вкладке «Память»."


def _gate(ctx):
    return None if ctx.memory_on else OFF


def _name(s: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in s.strip().split())


# ---------- запоминание ----------
@plugin.command("меня зовут {name}", "зови меня {name}", "мое имя {name}", "my name is {name}", "call me {name}",
                description="Запомнить, как к вам обращаться")
def my_name(ctx, name):
    if off := _gate(ctx):
        return off
    ctx.memory.set("name", _name(name))
    n = _name(name)
    return Reply(f"Приятно познакомиться, {n}! Запомнила.", speech=f"Приятно познакомиться, {n}! Я запомнила.")


@plugin.command("я живу в {city}", "мой город {city}", "i live in {city}", description="Запомнить город")
def my_city(ctx, city):
    if off := _gate(ctx):
        return off
    ctx.memory.set("city", _name(city))
    return f"Запомнила: ты живёшь в городе {_name(city)}"


@plugin.command("мой день рождения {text}", "день рождения у меня {text}", "я родился {text}", "я родилась {text}")
def birthday(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.set("birthday", text)
    return f"Запомнила твой день рождения: {text}"


@plugin.command("мне {n:int} {w:w}", description="Возраст: «мне тридцать лет»")
def age(ctx, n, w):
    if not w.startswith(("лет", "год")):
        return f"Не поняла, что значит «мне {n} {w}»"
    if off := _gate(ctx):
        return off
    ctx.memory.set("age", str(n))
    return f"Запомнила: тебе {n}"


@plugin.command("я люблю {text}", "мне нравится {text}", "я обожаю {text}", "i like {text}", description="Запомнить, что вам нравится", atomic=True)
def like(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add(text, "like")
    return f"Хорошо, запомню: тебе нравится {text}"


@plugin.command("я не люблю {text}", "мне не нравится {text}", "терпеть не могу {text}", "i dislike {text}", atomic=True)
def dislike(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add(text, "dislike")
    return f"Поняла, учту: тебе не нравится {text}"


@plugin.command("у меня есть {text}", description="Факты о вас: «у меня есть кот Барсик»", atomic=True)
def have(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add("у меня есть " + text)
    return Reply(f"Запомнила: у тебя есть {text}", speech=f"Хорошо, запомнила. У тебя есть {text}")


@plugin.command("я работаю {text}", description="«я работаю дизайнером»", atomic=True)
def works(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add("я работаю " + text)
    return f"Запомнила: ты работаешь {text}"


@plugin.command("я учусь {text}", description="«я учусь в университете»", atomic=True)
def studies(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add("я учусь " + text)
    return f"Запомнила: ты учишься {text}"


@plugin.command("запомни что {text}", "запомни {text}", "remember {text}", description="Запомнить любой факт: «запомни, что ключи в синей сумке»", atomic=True)
def remember(ctx, text):
    if off := _gate(ctx):
        return off
    ctx.memory.add(text)
    return Reply(f"Запомнила: {text}", speech=f"Хорошо, запомнила: {text}")


# ---------- вспоминание ----------
@plugin.command("как меня зовут", "кто я", "ты знаешь как меня зовут", "what is my name",
                examples=["ты помнишь моё имя", "скажи как меня зовут", "помнишь как меня зовут"])
def whats_my_name(ctx):
    if off := _gate(ctx):
        return off
    n = ctx.memory.get("name")
    return f"Тебя зовут {n}" if n else "Пока не знаю. Скажи «меня зовут …», и я запомню."


@plugin.command("где я живу", "какой мой город", "в каком я городе", examples=["ты знаешь где я живу", "в каком городе я живу"])
def my_city_q(ctx):
    if off := _gate(ctx):
        return off
    c = ctx.memory.get("city")
    return f"Ты живёшь в городе {c}" if c else "Пока не знаю. Скажи «я живу в …»."


@plugin.command("сколько мне лет", examples=["какой у меня возраст", "ты знаешь сколько мне лет"])
def my_age(ctx):
    if off := _gate(ctx):
        return off
    a = ctx.memory.get("age")
    return f"Тебе {a}" if a else "Пока не знаю. Скажи, например, «мне тридцать лет»."


@plugin.command("когда мой день рождения", "когда у меня день рождения", examples=["ты помнишь мой день рождения", "какого числа я родился"])
def my_birthday(ctx):
    if off := _gate(ctx):
        return off
    b = ctx.memory.get("birthday")
    return f"Твой день рождения: {b}" if b else "Пока не знаю. Скажи «мой день рождения пятого мая»."


@plugin.command("что я люблю", "что мне нравится", "что я не люблю", examples=["что ты знаешь о моих предпочтениях", "что мне по вкусу"])
def prefs(ctx):
    if off := _gate(ctx):
        return off
    likes, dislikes = ctx.memory.by_kind("like"), ctx.memory.by_kind("dislike")
    if not likes and not dislikes:
        return "Пока ничего не знаю о твоих предпочтениях. Скажи, например, «я люблю чай»."
    out = []
    if likes:
        out.append("Тебе нравится: " + ", ".join(f["text"] for f in likes))
    if dislikes:
        out.append("Не нравится: " + ", ".join(f["text"] for f in dislikes))
    return Reply("\n".join(out), speech=" ".join(out))


@plugin.command("что ты обо мне знаешь", "расскажи обо мне", "что ты помнишь обо мне", "what do you know about me",
                examples=["что ты знаешь про меня", "расскажи что ты обо мне помнишь", "я хочу узнать что ты про меня знаешь"])
def about_user(ctx):
    if off := _gate(ctx):
        return off
    m = ctx.memory
    if not m.profile and not m.facts:
        return "Пока почти ничего. Расскажи о себе: «меня зовут …», «я живу в …», «я люблю …»."
    parts = []
    if m.get("name"):
        parts.append(f"Тебя зовут {m.get('name')}")
    if m.get("city"):
        parts.append(f"живёшь в городе {m.get('city')}")
    if m.get("age"):
        parts.append(f"тебе {m.get('age')}")
    speech = ", ".join(parts) + "." if parts else ""
    if m.facts:
        speech += f" Ещё я помню {len(m.facts)} {'факт' if len(m.facts) == 1 else 'фактов'}: " + "; ".join(f["text"] for f in m.recent(3)) + "."
    return Reply(m.summary(), speech=speech.strip())


@plugin.command("что ты помнишь про {topic}", "вспомни {topic}", "что я говорил про {topic}", "напомни про {topic}",
                description="Найти запомненное по теме: «вспомни про ключи»", atomic=True)
def recall(ctx, topic):
    if off := _gate(ctx):
        return off
    hits = ctx.memory.search(topic)
    if not hits:
        return f"Ничего не помню про «{topic}»"
    return Reply("\n".join(f"• {f['text']}" for f in hits), speech=". ".join(f["text"] for f in hits))


@plugin.command("что ты помнишь", "что ты запомнила", "что у тебя в памяти",
                examples=["покажи что ты запомнила", "что я просил запомнить", "перечисли что ты помнишь"])
def list_facts(ctx):
    if off := _gate(ctx):
        return off
    facts = ctx.memory.recent(6)
    if not facts:
        return "Память пуста"
    return Reply("\n".join(f"• {f['text']}" for f in facts), speech=f"Я помню {len(ctx.memory.facts)}: " + "; ".join(f["text"] for f in facts[:3]))


# ---------- забывание (всегда с подтверждением) ----------
@plugin.command("забудь про {topic}", "забудь {topic}", "forget {topic}", description="Удалить запомненное по теме (с подтверждением)", atomic=True)
def forget(ctx, topic):
    if off := _gate(ctx):
        return off
    hits = ctx.memory.search(topic)
    if not hits:
        return f"Ничего не нашла про «{topic}»"

    def yes():
        ctx.memory.delete_many([f["id"] for f in hits])
        return f"Забыла: {len(hits)}"
    return ctx.confirm("Забыть: " + "; ".join(f["text"] for f in hits) + "?", yes)


@plugin.command("забудь мое имя", "забудь как меня зовут")
def forget_name(ctx):
    def yes():
        ctx.memory.set("name", "")
        return "Хорошо, больше не буду называть по имени"
    return ctx.confirm("Забыть твоё имя?", yes)


@plugin.command("забудь все обо мне", "очисти память", "стереть память", "clear memory",
                examples=["сотри всё что ты обо мне помнишь", "обнули память", "забудь всё что знаешь про меня"])
def forget_all(ctx):
    def yes():
        ctx.memory.clear()
        return "Память очищена"
    return ctx.confirm("Стереть всё, что я о тебе помню?", yes)
