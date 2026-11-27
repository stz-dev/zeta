"""Управление окнами, рабочими столами и скриншотами."""
from __future__ import annotations

from zeta.api import Plugin
from zeta.winutil import hotkey

plugin = Plugin("windows", "Окна, рабочие столы, скриншоты", icon="🪟", category="Система", title="Окна и скриншоты")


@plugin.command("покажи рабочий стол", "сверни все окна", "show desktop",
                examples=["убери все окна", "сверни всё", "хочу увидеть рабочий стол", "спрячь все программы"])
def show_desktop(ctx):
    hotkey("win", "d")
    return "Показываю рабочий стол"


@plugin.command("переключи окно", "следующее окно", "switch window",
                examples=["перейди в другое окно", "переключись на предыдущую программу", "смени окно"])
def switch_window(ctx):
    hotkey("alt", "tab")
    return None


@plugin.command("разверни окно", "maximize window", examples=["сделай окно на весь экран", "растяни окно"])
def maximize(ctx):
    hotkey("win", "up")
    return None


@plugin.command("сверни окно", "minimize window", examples=["убери это окно", "спрячь окно"])
def minimize(ctx):
    hotkey("win", "down")
    return None


@plugin.command("сделай скриншот", "сними экран", "screenshot",
                examples=["сфотографируй экран", "сделай снимок экрана", "сохрани картинку экрана", "заскринь"],
                description="Скриншот экрана в Изображения → Снимки экрана")
def screenshot(ctx):
    hotkey("win", "printscreen")
    return "Скриншот сохранён в Изображения → Снимки экрана"


@plugin.command("скриншот области", "вырежи область экрана", "snip",
                examples=["сделай скриншот части экрана", "хочу снять кусочек экрана"])
def snip(ctx):
    hotkey("win", "shift", "s")
    return "Выдели область на экране"


@plugin.command("следующий рабочий стол", "next desktop")
def next_desktop(ctx):
    hotkey("win", "ctrl", "right")
    return None


@plugin.command("предыдущий рабочий стол", "previous desktop")
def prev_desktop(ctx):
    hotkey("win", "ctrl", "left")
    return None


@plugin.command("новый рабочий стол", "new desktop")
def new_desktop(ctx):
    hotkey("win", "ctrl", "d")
    return "Создала новый рабочий стол"
