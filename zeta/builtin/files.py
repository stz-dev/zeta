"""Папки и файлы: быстро открыть, найти, очистить корзину."""
from __future__ import annotations

import ctypes
import os
import subprocess
import urllib.parse
from pathlib import Path

from zeta.api import Plugin, Skip
from zeta.parser import similarity

plugin = Plugin("files", "Папки, поиск файлов, корзина", icon="📁", category="Файлы", title="Файлы и папки")

HOME = Path.home()
FOLDERS = {
    "загрузки": HOME / "Downloads", "документы": HOME / "Documents", "рабочий стол": HOME / "Desktop",
    "изображения": HOME / "Pictures", "картинки": HOME / "Pictures", "музыка": HOME / "Music", "видео": HOME / "Videos",
}


def _open_folder(name: str):
    path = FOLDERS[name]
    path.mkdir(exist_ok=True)
    os.startfile(path)
    return f"Открываю: {name}"


@plugin.command("открой загрузки", "open downloads", examples=["покажи папку загрузок", "где мои загрузки"])
def downloads(ctx):
    return _open_folder("загрузки")


@plugin.command("открой документы", "open documents", examples=["покажи папку с документами", "где мои документы"])
def documents(ctx):
    return _open_folder("документы")


@plugin.command("открой рабочий стол", "open desktop")
def desktop(ctx):
    return _open_folder("рабочий стол")


@plugin.command("открой изображения", "открой картинки", "open pictures", examples=["покажи мои фотографии", "открой папку с картинками"])
def pictures(ctx):
    return _open_folder("изображения")


@plugin.command("открой папку {name}", "open folder {name}", description="Стандартные папки: музыка, видео, документы…")
def open_folder(ctx, name):
    key = max(FOLDERS, key=lambda k: similarity(k, name))
    if similarity(key, name) < 0.75:
        raise Skip(f"Не знаю папку «{name}». Известны: " + ", ".join(FOLDERS))
    return _open_folder(key)


RISKY = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".scr", ".com", ".lnk", ".jar",
         ".reg", ".hta", ".cpl", ".msc", ".dll", ".pif", ".appx", ".msix", ".iso", ".dmg"}


def newest_download():
    d = FOLDERS["загрузки"]
    files = [p for p in d.glob("*") if p.is_file() and p.suffix.lower() not in (".crdownload", ".part", ".tmp", ".download")]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


@plugin.command("открой последний скачанный файл", "открой последнюю загрузку", "открой последний загруженный файл",
                "запусти последний скачанный файл", "open latest download",
                description="Открывает самый новый файл из «Загрузок»; программы и скрипты не запускает — показывает в проводнике",
                examples=["открой то что я только что скачал", "открой недавно скачанный файл", "открой файл который скачался последним",
                          "открой последнее скачанное"])
def open_last_download(ctx):
    newest = newest_download()
    if newest is None:
        return "В загрузках пусто"
    if newest.suffix.lower() in RISKY:           # запуск скачанного .exe/.bat одной фразой — плохая идея
        subprocess.Popen(["explorer", "/select,", str(newest)])
        return f"«{newest.name}» — исполняемый файл, сама его не запускаю. Показала в проводнике — запусти, если уверен."
    os.startfile(newest)
    return f"Открываю {newest.name}"


@plugin.command("покажи последний скачанный файл", "последняя загрузка", "latest download",
                examples=["что я скачал последним", "покажи что только что скачалось", "найди недавно скачанный файл"])
def last_download(ctx):
    d = FOLDERS["загрузки"]
    files = [p for p in d.glob("*") if p.is_file() and p.suffix not in (".crdownload", ".part", ".tmp")]
    if not files:
        return "В загрузках пусто"
    newest = max(files, key=lambda p: p.stat().st_mtime)
    subprocess.Popen(["explorer", "/select,", str(newest)])
    return f"Последний файл: {newest.name}"


@plugin.command("найди файл {name}", "поищи файл {name}", "find file {name}", description="Поиск файла через проводник", atomic=True)
def find_file(ctx, name):
    os.startfile("search-ms:query=" + urllib.parse.quote(name))
    return f"Ищу файл: {name}"


@plugin.command("очисти корзину", "empty recycle bin", description="Очистка корзины, с подтверждением")
def empty_bin(ctx):
    def yes():
        # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
        res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)
        return "Корзина очищена" if res in (0, 0x8000000F) else "Корзина уже пуста или не очистилась"
    return ctx.confirm("Очистить корзину безвозвратно?", yes)
