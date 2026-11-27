"""Базовые команды: приложения, сайты, поиск, время, громкость, калькулятор."""
from __future__ import annotations

import ast
import ctypes
import datetime as dt
import operator
import os
import shutil
import subprocess
import urllib.parse
import webbrowser
from pathlib import Path

from zeta import apps as appmod
from zeta.api import Plugin, Reply, Skip
from zeta.mathwords import MathError, calculate
from zeta.phonetic import best_app
from zeta.parser import similarity, normalize

plugin = Plugin("system", "Приложения, сайты, поиск, время, громкость, медиа, калькулятор", icon="🖥", category="Система", title="Система и приложения")

# алиас -> (что запускать, имя процесса для закрытия)
APPS = {
    "блокнот": ("notepad.exe", "notepad.exe"), "notepad": ("notepad.exe", "notepad.exe"),
    "калькулятор": ("calc.exe", "CalculatorApp.exe"), "calculator": ("calc.exe", "CalculatorApp.exe"),
    "проводник": ("explorer.exe", None), "explorer": ("explorer.exe", None),
    "диспетчер задач": ("taskmgr.exe", "Taskmgr.exe"), "task manager": ("taskmgr.exe", "Taskmgr.exe"),
    "командная строка": ("cmd.exe", "cmd.exe"), "терминал": ("wt.exe", "WindowsTerminal.exe"),
    "paint": ("mspaint.exe", "mspaint.exe"), "пейнт": ("mspaint.exe", "mspaint.exe"),
    "настройки": ("ms-settings:", None), "settings": ("ms-settings:", None),
    "браузер": ("https://", None), "browser": ("https://", None),
}
SITES = {
    "ютуб": "https://youtube.com", "youtube": "https://youtube.com",
    "гитхаб": "https://github.com", "github": "https://github.com",
    "почта": "https://mail.google.com", "карты": "https://maps.google.com",
}


def _start_menu_index() -> dict[str, Path]:
    roots = [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs"]
    idx: dict[str, Path] = {}
    for r in roots:
        if r.is_dir():
            for p in r.rglob("*.lnk"):
                idx[normalize(p.stem)] = p
    return idx


_idx_cache: dict[str, Path] | None = None


def _alias_match(alias: str, said: str) -> bool:
    """Алиас совпал с сказанным: нечётко или с поправкой на падеж («почта» ~ «почту», «фотошоп» ~ «фотошопе»)."""
    if similarity(alias, said) >= 0.82:
        return True
    common = len(os.path.commonprefix([alias, said]))
    shortest = min(len(alias), len(said))
    return shortest >= 4 and common >= max(4, shortest - 2) and abs(len(alias) - len(said)) <= 3


def _find_app(name: str, user_apps: dict):
    """-> (target, process, args) | None. Свои приложения -> встроенные алиасы -> PATH -> меню «Пуск»."""
    global _idx_cache
    name = normalize(name)
    for alias, raw in user_apps.items():
        a = normalize(alias)
        if _alias_match(a, name):
            e = appmod.entry(raw)
            return e["target"], appmod.proc_name(e["target"]), e["args"]
    for site, url in SITES.items():
        if similarity(site, name) >= 0.82:
            return url, None, ""
    for alias, val in APPS.items():
        if similarity(normalize(alias), name) >= 0.82:
            return val[0], val[1], ""
    exe = shutil.which(name)
    if exe:
        return exe, Path(exe).name, ""
    if _idx_cache is None:
        _idx_cache = _start_menu_index()
    best = max(_idx_cache.items(), key=lambda kv: similarity(kv[0], name), default=None)
    if best and similarity(best[0], name) >= 0.82:
        return str(best[1]), None, ""
    heard = best_app(name, _idx_cache)          # «дискорд» → Discord, «хром» → Google Chrome
    if heard:
        return str(_idx_cache[heard[0]]), None, ""
    if best and similarity(best[0], name) >= 0.75:
        return str(best[1]), None, ""
    return None


@plugin.command("открой {app}", "запусти {app}", "open {app}", "launch {app}", "start {app}",
                description="Открыть приложение или сайт: свои — на вкладке «Приложения»")
def open_app(ctx, app):
    """Открыть приложение или сайт"""
    user = ctx.config.get("apps", {})
    found = _find_app(app, user)
    if found is None:
        # «это не моё»: пусть решают другие плагины («открой последний скачанный файл», «открой загрузки» …)
        raise Skip(f"Не нашла приложение «{app}». Добавь его на вкладке «Приложения».")
    target, _, args = found
    if target == "https://":
        webbrowser.open("https://www.google.com")
    else:
        try:
            appmod.launch(target, args)
        except FileNotFoundError:
            return f"Не нашла файл {target}. Проверь путь на вкладке «Приложения»."
    return f"Открываю {app}"


@plugin.command("закрой {app}", "close {app}", description="Закрыть приложение")
def close_app(ctx, app):
    """Закрыть приложение (только известные)"""
    found = _find_app(app, ctx.config.get("apps", {}))
    if not found or not found[1]:
        raise Skip(f"Не знаю, как закрыть «{app}»")
    subprocess.run(["taskkill", "/IM", found[1], "/F"], capture_output=True)
    return f"Закрываю {app}"


@plugin.command("найди {query}", "поищи {query}", "поиск {query}", "search for {query}", "google {query}", atomic=True)
def web_search(ctx, query):
    """Поиск в интернете"""
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
    return f"Ищу: {query}"


@plugin.command("который час", "сколько времени", "время", "what time is it", "time",
                examples=["подскажи время", "сколько сейчас времени", "который сейчас час", "скажи время", "what's the time now"])
def tell_time(ctx):
    return dt.datetime.now().strftime("Сейчас %H:%M")


@plugin.command("какое сегодня число", "какая сегодня дата", "дата", "what is the date",
                examples=["какое число сегодня", "какой сегодня день", "скажи дату", "what day is it today"])
def tell_date(ctx):
    return dt.date.today().strftime("Сегодня %d.%m.%Y")


# ---------- громкость (виртуальные клавиши) ----------
_VK_MUTE, _VK_DOWN, _VK_UP = 0xAD, 0xAE, 0xAF


def _press(vk: int, times: int = 1) -> None:
    u = ctypes.windll.user32
    for _ in range(times):
        u.keybd_event(vk, 0, 0, 0)
        u.keybd_event(vk, 0, 2, 0)


@plugin.command("громче", "прибавь громкость", "volume up",
                examples=["сделай погромче", "звук слишком тихий", "добавь звука", "ничего не слышно", "turn it up", "louder please"])
def vol_up(ctx):
    _press(_VK_UP, 5)
    return "Громче"


@plugin.command("тише", "убавь громкость", "volume down",
                examples=["сделай потише", "слишком громко", "убавь звук", "орёт слишком сильно", "turn it down", "quieter please"])
def vol_down(ctx):
    _press(_VK_DOWN, 5)
    return "Тише"


@plugin.command("громкость {n:int}", "установи громкость {n:int}", "set volume {n:int}")
def vol_set(ctx, n):
    """Установить громкость 0-100 (шаг клавиш = 2%)"""
    n = max(0, min(100, n))
    _press(_VK_DOWN, 50)
    _press(_VK_UP, n // 2)
    return f"Громкость {n}"


@plugin.command("выключи звук", "включи звук", "mute", "unmute",
                examples=["вырубай звук", "отключи звук совсем", "заглуши", "без звука", "mute the sound"])
def mute(ctx):
    _press(_VK_MUTE)
    return "Переключаю звук"


@plugin.command("заблокируй компьютер", "заблокируй экран", "lock screen", "lock computer")
def lock(ctx):
    ctypes.windll.user32.LockWorkStation()
    return "Блокирую"


# ---------- медиа-клавиши ----------
_VK_NEXT, _VK_PREV, _VK_PLAY = 0xB0, 0xB1, 0xB3


@plugin.command("включи музыку", "пауза", "поставь на паузу", "play", "pause",
                description="Пуск/пауза в текущем плеере",
                examples=["врубай музыку", "включи плеер", "запусти музыку", "останови музыку", "поставь на паузу",
                          "продолжи воспроизведение", "play some music", "pause the music"])
def play_pause(ctx):
    _press(_VK_PLAY)
    return "Пуск / пауза"


@plugin.command("следующий трек", "next track", "дальше",
                examples=["переключи песню", "следующая песня", "включи другую песню", "пропусти этот трек", "skip this song"])
def next_track(ctx):
    _press(_VK_NEXT)
    return "Следующий трек"


@plugin.command("предыдущий трек", "previous track", "назад",
                examples=["верни прошлую песню", "включи предыдущую песню", "поставь прошлый трек", "go back one song"])
def prev_track(ctx):
    _press(_VK_PREV)
    return "Предыдущий трек"


# ---------- калькулятор ----------
@plugin.command("посчитай {expr}", "сколько будет {expr}", "calculate {expr}", "what is {expr}", "чему равно {expr}", "вычисли {expr}",
                "реши {expr}", description="Калькулятор на словах: «двенадцать умножить на пять», «корень из шестнадцати»")
def calc(ctx, expr):
    """Безопасный калькулятор (без eval), понимает числа и операции словами"""
    try:
        _, shown, spoken = calculate(expr)
    except MathError as e:
        return str(e) if "ноль" in str(e) else f"Не смогла посчитать «{expr}»"
    return Reply(shown, speech=spoken)


# ---------- мета ----------
@plugin.command("замолчи", "хватит говорить", "тихо", "stop talking", meta=True, description="Остановить озвучку",
                examples=["помолчи пожалуйста", "перестань говорить", "не надо читать это вслух", "хватит болтать"])
def be_quiet(ctx):
    ctx.assistant.stop_speaking()
    return None


@plugin.command("что ты умеешь", "помощь", "список команд", "help", "what can you do",
                examples=["что ты можешь", "расскажи что ты умеешь", "какие у тебя есть команды", "чем ты можешь помочь"])
def help_cmd(ctx):
    import re
    lines = []
    for p in ctx.assistant.plugins:
        sample = ", ".join(re.sub(r"\{[^}]*\}", "…", c.patterns[0].raw) for c in p.commands[:3])
        lines.append(f"{p.icon} {p.title}: {sample}…")
    total = len(ctx.assistant.router.commands)
    lines.append("")
    lines.append(f"Всего команд: {total}. Полный список фраз — на вкладке «Плагины».")
    names = ", ".join(p.title for p in ctx.assistant.plugins[:8])
    return Reply("\n".join(lines), speech=f"Я умею много всего: {names} и другое. "
                                          f"Всего {total} команд, полный список на вкладке «Плагины».")


@plugin.command("перезагрузи плагины", "reload plugins")
def reload_plugins(ctx):
    ctx.assistant.load_plugins()
    return f"Плагины перезагружены ({len(ctx.assistant.plugins)})"
