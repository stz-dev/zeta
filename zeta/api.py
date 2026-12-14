"""Публичный API для авторов плагинов.

Минимальный плагин (plugins/hello.py):

    from zeta.api import Plugin
    plugin = Plugin("hello", "Приветствия", icon="👋", category="Прочее")

    @plugin.command("скажи привет {name}", "say hello to {name}")
    def hello(ctx, name):
        return f"Привет, {name}!"

Функция команды получает `ctx` и слоты шаблона как именованные аргументы.
Возвращённая строка будет показана и озвучена.

Слоты:  {text}     — одно или несколько слов
        {unit:w}   — ровно одно слово (так же {unit:word})
        {n:int}    — число (цифрами или словами) -> int

Что умеет ctx:
    ctx.say(text, speech=None)            сказать (speech — отдельный текст для озвучки)
    Reply(text, speech="…")               вернуть ответ с отдельным текстом для озвучки
    ctx.notify(text)                      уведомление из фонового потока (тост + голос)
    ctx.store                             файл-хранилище плагина: store.get(k, default) / store.set(k, v)
    ctx.confirm(вопрос, on_yes, on_no)    спросить «да/нет» перед опасным действием; `return ctx.confirm(...)`
    ctx.name                              текущее имя ассистента
    ctx.history / ctx.last                контекст диалога: прошлые команды (Turn: text, cmd, args, reply)
    ctx.session                           словарь на время работы программы
    ctx.memory / ctx.memory_on            ДОЛГОВРЕМЕННАЯ память (профиль пользователя, факты) — переживает перезапуск
    ctx.config / ctx.plugin_config        настройки из config.json
    ctx.setting(key)                      настройка плагина, заданная в интерфейсе (Plugin(settings=[…]))

Настройки плагина (карточка плагина → «Настройки»):
    Plugin("x", settings=[{"key": "token", "title": "Ключ", "type": "secret"}, …])   # type: text | secret | bool

Запасной обработчик — вызывается, когда ни одна команда не подошла:
    @plugin.fallback
    def anything(ctx, text): …            # вернуть ответ, "" если всё уже выведено, или None — «не моё»
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .parser import Command, Pattern


class Skip(Exception):
    """«Это не моя команда» — бросьте в начале функции, если слот не подошёл (например, такого приложения нет).

    Ассистент не покажет ошибку, а попробует следующую по близости команду из других плагинов и смысловой поиск.
    Если больше никто не взялся, пользователь увидит message.
    """

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or "")
        self.message = message


class Reply(str):
    """Ответ команды с отдельным текстом для озвучки.

        return Reply("Сейчас 01:18", speech="Сейчас восемнадцать минут второго")

    В чате показывается текст, а голосом звучит speech (если задан; иначе — сам текст, «очеловеченный»).
    """
    speech: str | None

    def __new__(cls, text: str, speech: str | None = None):
        obj = super().__new__(cls, text)
        obj.speech = speech
        return obj


class Store:
    """Крошечное JSON-хранилище для данных плагина (data/<плагин>.json)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        try:
            self._data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            self._data = {}

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        with self._lock:
            self._data[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")


_stores: dict[str, Store] = {}


@dataclass
class Context:
    """Что получает команда: вывод, настройки, хранилище, подтверждения."""
    assistant: object
    config: dict
    plugin_dir: Path | None = None
    plugin_config: dict = field(default_factory=dict)
    plugin_name: str = "plugin"
    plugin: object = None

    def setting(self, key: str):
        """Значение из настроек плагина или значение по умолчанию из его объявления."""
        saved = self.store.get("settings", {})
        if key in saved:
            return saved[key]
        return next((s.get("default", "") for s in getattr(self.plugin, "settings", []) if s["key"] == key), None)

    def say(self, text: str, speech: str | None = None) -> None:
        self.assistant.say(text, speech=speech)

    @property
    def name(self) -> str:
        return self.assistant.name

    @property
    def history(self) -> list:
        return self.assistant.history

    @property
    def memory(self):
        """Долговременная память: ctx.memory.get("name"), ctx.memory.add("…"), ctx.memory.search("ключи"). Проверяй ctx.memory_on."""
        return self.assistant.memory

    @property
    def memory_on(self) -> bool:
        return self.assistant.memory_on

    @property
    def last(self):
        return self.assistant.last_turn()

    @property
    def session(self) -> dict:
        return self.assistant.session

    def notify(self, text: str, title: str = "Zeta") -> None:
        self.assistant.notify(text, title)

    @property
    def store(self) -> Store:
        if self.plugin_name not in _stores:
            from .core import DATA_DIR
            _stores[self.plugin_name] = Store(DATA_DIR / f"{self.plugin_name}.json")
        return _stores[self.plugin_name]

    def confirm(self, question: str, on_yes: Callable, on_no: Callable | None = None) -> str:
        return self.assistant.ask_confirm(question, on_yes, on_no)


class Plugin:
    def __init__(self, name: str, description: str = "", version: str = "1.0", icon: str = "🧩",
                 category: str = "Прочее", author: str = "Zeta", title: str = "", settings: list | None = None) -> None:
        self.settings = list(settings or [])
        self.fallback_func: Callable | None = None
        self.name = name
        self.title = title or name
        self.description = description
        self.version = version
        self.icon = icon
        self.category = category
        self.author = author
        self.kind = "py"                 # py | json (из конструктора)
        self.source_file = None          # файл плагина (для редактирования и удаления)
        self.builtin = False             # встроенные нельзя удалять и менять
        self._commands: list[Command] = []

    def command(self, *phrases: str, description: str = "", examples: tuple | list = (), meta: bool = False, atomic: bool = False):
        """Декоратор: регистрирует функцию на одну или несколько фраз.

        examples — 5-10 перефразировок («врубай музыку», «включи плеер»): если шаблоны не
        сработали, Zeta найдёт команду по смыслу через модель эмбеддингов. Только для команд без {слотов}.
        Не давайте examples опасным командам — по смыслу они не должны срабатывать.
        """
        def deco(func: Callable) -> Callable:
            pats = [Pattern.compile(p) for p in phrases]
            self._commands.append(Command(pats, func, self.name, description or (func.__doc__ or "").strip(),
                                          list(examples), atomic=atomic, meta=meta))
            return func
        return deco

    def fallback(self, func: Callable) -> Callable:
        self.fallback_func = func
        return func

    @property
    def commands(self) -> list[Command]:
        return self._commands
