"""Загрузчик плагинов: встроенные + папка plugins/ пользователя.

Плагин = файл `name.py` или папка `name/plugin.py`, в котором есть
переменная `plugin = Plugin(...)`. Плагины изолированы по ошибкам: упавший
при загрузке плагин не ломает ассистента.
"""
from __future__ import annotations

import importlib.util
import sys
import traceback
from pathlib import Path

from .api import Plugin


def _load_file(path: Path, modname: str) -> Plugin:
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    plugin = getattr(mod, "plugin", None)
    if not isinstance(plugin, Plugin):
        raise ValueError(f"{path}: нет переменной `plugin = Plugin(...)`")
    plugin.path = path.parent
    plugin.source_file = path
    return plugin


def discover(directory: Path, prefix: str) -> tuple[list[Plugin], list[str]]:
    plugins, errors = [], []
    if not directory.is_dir():
        return plugins, errors
    for item in sorted(directory.iterdir()):
        if item.name.startswith(("_", ".")):
            continue
        if item.is_file() and item.suffix == ".json":
            try:
                from .declarative import load_file
                plugins.append(load_file(item))
            except Exception as e:  # noqa: BLE001
                errors.append(f"{item.name}: {e}")
            continue
        target = None
        if item.is_file() and item.suffix == ".py":
            target = item
        elif item.is_dir() and (item / "plugin.py").exists():
            target = item / "plugin.py"
        if target is None:
            continue
        try:
            plugins.append(_load_file(target, f"{prefix}_{item.stem}"))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{item.name}: {e}")
            traceback.print_exc()
    return plugins, errors
