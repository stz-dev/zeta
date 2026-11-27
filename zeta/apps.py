"""Приложения и сайты пользователя: «открой фотошоп» → путь к программе или адрес сайта.

Хранятся в config.json → "apps": {"фотошоп": {"target": "C:\\...\\Photoshop.exe", "args": ""}, "почта": {"target": "https://mail.google.com"}}.
Старый формат «имя: путь строкой» тоже понимается.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import urllib.parse
from pathlib import Path

URL_SCHEMES = ("http", "https", "mailto", "ms-settings", "steam", "spotify", "tg", "discord", "zoommtg")


def entry(value) -> dict:
    """Приводит запись к виду {"target": ..., "args": ...}."""
    if isinstance(value, dict):
        return {"target": str(value.get("target", "")).strip(), "args": str(value.get("args", "")).strip()}
    return {"target": str(value).strip(), "args": ""}


def is_url(target: str) -> bool:
    scheme = urllib.parse.urlparse(target).scheme.lower()
    return scheme in URL_SCHEMES and ":" in target and not (len(scheme) == 1)


def proc_name(target: str) -> str | None:
    """Имя процесса для «закрой …» (только для .exe)."""
    if not target or is_url(target):
        return None
    name = Path(target.strip('"')).name
    return name if name.lower().endswith(".exe") else None


def validate(alias: str, target: str) -> str | None:
    """Текст ошибки или None."""
    if not alias.strip() or len(alias) > 60:
        return "Назови приложение: от 1 до 60 символов"
    target = target.strip().strip('"')
    if not target:
        return "Укажи, что запускать: путь к программе или адрес сайта"
    if is_url(target):
        return None
    if os.path.exists(target) or shutil.which(target):
        return None
    return f"Не нашла файл: {target}"


def launch(target: str, args: str = "") -> None:
    """Запускает программу/файл/ссылку. FileNotFoundError, если пути нет."""
    target = target.strip().strip('"')
    if is_url(target):
        import webbrowser
        webbrowser.open(target)
        return
    path = target if os.path.exists(target) else (shutil.which(target) or target)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if args:
        subprocess.Popen([path, *shlex.split(args, posix=False)], cwd=str(Path(path).parent))
    else:
        os.startfile(path)


def start_menu_index() -> dict[str, str]:
    """Ярлыки из меню «Пуск»: {имя: путь}."""
    roots = [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs"]
    out: dict[str, str] = {}
    for r in roots:
        if r.is_dir():
            for p in r.rglob("*.lnk"):
                out.setdefault(p.stem, str(p))
    return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))


def pick_file() -> str | None:
    """Системное окно «Открыть файл» (tkinter). Блокирует поток до выбора."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        path = filedialog.askopenfilename(parent=root, title="Выберите программу или файл",
                                          filetypes=[("Программы и ярлыки", "*.exe *.lnk *.bat *.cmd"), ("Все файлы", "*.*")])
    finally:
        root.destroy()
    return path.replace("/", "\\") if path else None
