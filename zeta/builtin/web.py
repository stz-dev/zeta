"""Быстрый поиск и переходы в интернете (открывает браузер; сама Zeta остаётся офлайн)."""
from __future__ import annotations

import re
import urllib.parse
import webbrowser

from zeta.api import Plugin

plugin = Plugin("web", "Поиск на YouTube, в Википедии, картах и переводчике", icon="🌐", category="Интернет", title="Интернет-поиск")


def _q(s: str) -> str:
    return urllib.parse.quote(s)


@plugin.command("найди в ютубе {query}", "поищи в ютубе {query}", "включи на ютубе {query}", "search youtube for {query}", atomic=True)
def youtube(ctx, query):
    webbrowser.open("https://www.youtube.com/results?search_query=" + _q(query))
    return f"Ищу на YouTube: {query}"


@plugin.command("найди в википедии {query}", "что такое {query}", "кто такой {query}", "wikipedia {query}", atomic=True)
def wiki(ctx, query):
    webbrowser.open("https://ru.wikipedia.org/w/index.php?search=" + _q(query))
    return f"Ищу в Википедии: {query}"


@plugin.command("найди на карте {query}", "проложи маршрут до {query}", "show on map {query}", atomic=True)
def maps(ctx, query):
    webbrowser.open("https://www.google.com/maps/search/" + _q(query))
    return f"Показываю на карте: {query}"


@plugin.command("переведи {text}", "translate {text}", description="Открывает переводчик (русский ⇄ английский)", atomic=True)
def translate(ctx, text):
    target = "en" if re.search("[а-яё]", text.lower()) else "ru"
    webbrowser.open(f"https://translate.google.com/?sl=auto&tl={target}&text={_q(text)}&op=translate")
    return f"Перевожу: {text}"


@plugin.command("открой сайт {site}", "перейди на сайт {site}", "go to site {site}",
                description="Например: «открой сайт github точка com»")
def open_site(ctx, site):
    s = site.replace(" точка ", ".").replace(" dot ", ".").replace(" ", "")
    if "." not in s:
        s += ".com"
    webbrowser.open("https://" + s)
    return f"Открываю {s}"
