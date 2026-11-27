"""Список дел, который хранится на диске (data/todo.json)."""
from __future__ import annotations

from zeta.api import Plugin, Reply
from zeta.winutil import plural

plugin = Plugin("todo", "Список дел голосом", icon="✅", category="Продуктивность", title="Список дел")


def _items(ctx) -> list[dict]:
    return ctx.store.get("items", [])


def _open(ctx) -> list[tuple[int, dict]]:
    return [(i, it) for i, it in enumerate(_items(ctx)) if not it["done"]]


@plugin.command("добавь в список дел {text}", "добавь задачу {text}", "новая задача {text}", "add task {text}",
                description="Добавить задачу: «добавь задачу купить хлеб»", atomic=True)
def add(ctx, text):
    items = _items(ctx)
    items.append({"text": text, "done": False})
    ctx.store.set("items", items)
    return f"Добавила: {text}. Всего задач: {len(_open(ctx))}"


@plugin.command("что в списке дел", "покажи список дел", "мои задачи", "что мне нужно сделать", "show my tasks",
                examples=["какие у меня задачи", "что у меня на сегодня", "покажи что нужно сделать", "прочитай мои дела",
                          "что я не доделал", "что там по делам"])
def show(ctx):
    todo = _open(ctx)
    if not todo:
        return "Список дел пуст"
    shown = "\n".join(f"{n}. {it['text']}" for n, (_, it) in enumerate(todo, 1))
    k = len(todo)
    spoken = (f"В списке {k} {plural(k, ('задача', 'задачи', 'задач'))}: " + "; ".join(it["text"] for _, it in todo[:5]) +
              (f" и ещё {k - 5}" if k > 5 else "") + ".")
    return Reply(shown, speech=spoken)


def _nth(ctx, n):
    todo = _open(ctx)
    return todo[n - 1][0] if 1 <= n <= len(todo) else None


@plugin.command("отметь выполненной задачу {n:int}", "я сделал задачу {n:int}", "задача {n:int} выполнена",
                "задача {n:int} готова", description="Отметить задачу по номеру из списка")
def done(ctx, n):
    idx = _nth(ctx, n)
    if idx is None:
        return f"Задачи с номером {n} нет"
    items = _items(ctx)
    items[idx]["done"] = True
    ctx.store.set("items", items)
    return f"Готово: {items[idx]['text']}"


@plugin.command("удали задачу {n:int}", "убери задачу {n:int}", "delete task {n:int}")
def delete(ctx, n):
    idx = _nth(ctx, n)
    if idx is None:
        return f"Задачи с номером {n} нет"
    items = _items(ctx)
    gone = items.pop(idx)
    ctx.store.set("items", items)
    return f"Удалила: {gone['text']}"


@plugin.command("очисти список дел", "удали все задачи", "clear tasks")
def clear(ctx):
    def yes():
        ctx.store.set("items", [])
        return "Список дел очищен"
    return ctx.confirm("Удалить все задачи?", yes)
