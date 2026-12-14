"""Игры, проводник и терминал.

Игры берутся из библиотек Steam и Epic Games на этом компьютере. Терминал только открывается —
произвольные команды голосом не выполняются.
"""
from __future__ import annotations

import ctypes
import json
import os
import random
import re
import subprocess
from pathlib import Path

from zeta.api import Plugin, Skip
from zeta.parser import normalize, similarity, translit

plugin = Plugin("explorer", "Запуск игр из Steam и Epic, папки и системные окна, терминал", version="1.0", icon="🎮",
                category="Система", author="Zeta", title="Игры, проводник и терминал")
command = plugin.command

HOME = Path.home()
FOLDERS = {"загрузки": HOME / "Downloads", "документы": HOME / "Documents", "рабочий стол": HOME / "Desktop",
           "изображения": HOME / "Pictures", "музыка": HOME / "Music", "видео": HOME / "Videos"}
FOLDER_FORMS = {"загрузках": "загрузки", "документах": "документы", "на рабочем столе": "рабочий стол", "рабочем столе": "рабочий стол",
                "изображениях": "изображения", "картинках": "изображения", "музыке": "музыка"}
NOT_GAMES = ("steamworks", "redistributable", "proton", "steam linux", "steamvr", "directx")
DRIVES = {"ц": "c", "це": "c", "си": "c", "с": "c", "д": "d", "де": "d", "ди": "d", "е": "e", "и": "e", "эф": "f", "ф": "f"}


# ---------------------------------------------------------------- игры
def _steam_games() -> list[tuple[str, str]]:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            root = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except (ImportError, OSError):
        return []
    libs = {root}
    try:
        vdf = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore")
        libs |= {Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf)}
    except OSError:
        pass
    games = {}
    for lib in libs:
        for manifest in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            appid, name = re.search(r'"appid"\s+"(\d+)"', text), re.search(r'"name"\s+"([^"]+)"', text)
            if appid and name and not any(x in name.group(1).lower() for x in NOT_GAMES):
                games[name.group(1)] = f"steam://rungameid/{appid.group(1)}"
    return list(games.items())


def _epic_games() -> list[tuple[str, str]]:
    folder = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    games = []
    for item in folder.glob("*.item"):
        try:
            d = json.loads(item.read_text(encoding="utf-8"))
            if re.fullmatch(r"[\w\-]+", d["AppName"]):
                games.append((d["DisplayName"], f"com.epicgames.launcher://apps/{d['AppName']}?action=launch&silent=true"))
        except (OSError, ValueError, KeyError):
            continue
    return games


def games() -> list[tuple[str, str]]:
    return sorted(_steam_games() + _epic_games(), key=lambda g: g[0].lower())


def find_game(query: str) -> tuple[str, str] | None:
    """Ищет игру по названию, в том числе сказанному по-русски («дота» -> Dota 2)."""
    want = normalize(query)
    best, score = None, 0.0
    for name, url in games():
        for form in (normalize(name), normalize(translit(name))):
            words = form.split()
            s = max(similarity(want, form), similarity(want, " ".join(words[:len(want.split())])))
            if len(want) >= 3 and form.startswith(want):
                s = max(s, 0.9)
            if s > score:
                best, score = (name, url), s
    return best if score >= 0.74 else None


@command("запусти игру {name}", "открой игру {name}", "поиграем в {name}", "play game {name}",
         description="Запустить игру из Steam или Epic", atomic=True)
def play(ctx, name):
    game = find_game(name)
    if not game:
        raise Skip(f"Не нашла игру «{name}». Список — по фразе «мои игры»")
    os.startfile(game[1])
    return f"Запускаю {game[0]}"


@command("мои игры", "список игр", "какие у меня игры", examples=["что у меня установлено поиграть"])
def list_games(ctx):
    found = games()
    if not found:
        return "Игр из Steam и Epic не нашла"
    names = "\n".join(f"• {n}" for n, _ in found[:25])
    more = f"\n…и ещё {len(found) - 25}" if len(found) > 25 else ""
    return f"Игры ({len(found)}):\n{names}{more}"


@command("случайная игра", "во что поиграть", examples=["не знаю во что поиграть", "выбери мне игру"])
def random_game(ctx):
    found = games()
    if not found:
        return "Игр из Steam и Epic не нашла"
    name, url = random.choice(found)

    def yes():
        os.startfile(url)
        return f"Запускаю {name}"
    return ctx.confirm(f"Как насчёт {name}? Запустить?", yes)


@command("открой стим", "открой библиотеку игр", "open steam")
def steam(ctx):
    try:
        os.startfile("steam://open/games")
    except OSError:
        raise Skip("Steam не установлен") from None
    return "Открываю Steam"


# ---------------------------------------------------------------- проводник и системные окна
def _open(target: str, args: str = "") -> None:
    os.startfile(target, arguments=args) if args else os.startfile(target)


@command("открой проводник", "open explorer")
def explorer(ctx):
    _open("explorer.exe")
    return "Открываю проводник"


@command("открой этот компьютер", "открой мой компьютер", "покажи диски")
def this_pc(ctx):
    _open("explorer.exe", "shell:MyComputerFolder")
    return "Открываю «Этот компьютер»"


@command("открой корзину", "покажи корзину")
def recycle(ctx):
    _open("explorer.exe", "shell:RecycleBinFolder")
    return "Открываю корзину"


@command("открой диск {letter:w}", "open drive {letter:w}", description="«Открой диск D»")
def drive(ctx, letter):
    value = DRIVES.get(letter, letter)
    if not re.fullmatch(r"[a-z]", value) or not os.path.exists(value + ":\\"):
        raise Skip(f"Нет диска «{letter}»")
    _open(value + ":\\")
    return f"Открываю диск {value.upper()}"


@command("открой свою папку пользователя", "открой папку пользователя", "открой домашнюю папку")
def home(ctx):
    _open(str(HOME))
    return "Открываю папку пользователя"


@command("создай папку {name}", "новая папка {name}", description="Новая папка на рабочем столе", atomic=True)
def new_folder(ctx, name):
    if re.search(r'[\\/:*?"<>|]', name) or name.strip(". ") != name or not name:
        return "В названии папки есть недопустимые символы"
    path = FOLDERS["рабочий стол"] / name
    if path.exists():
        return f"Папка «{name}» уже есть на рабочем столе"
    path.mkdir(parents=True)
    return f"Создала папку «{name}» на рабочем столе"


@command("что в загрузках", "что нового в загрузках", "что я скачивал", examples=["покажи что лежит в скачанном"])
def downloads(ctx):
    try:
        items = sorted(FOLDERS["загрузки"].iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[:8]
    except OSError:
        return "Не смогла открыть загрузки"
    return "Последнее в загрузках:\n" + "\n".join(f"• {p.name}" for p in items) if items else "В загрузках пусто"


@command("открой диспетчер задач", "диспетчер задач", "open task manager")
def taskmgr(ctx):
    _open("taskmgr.exe")
    return "Открываю диспетчер задач"


@command("открой параметры windows", "открой настройки windows", "open windows settings")
def settings(ctx):
    _open("ms-settings:")
    return "Открываю параметры"


@command("открой панель управления", "open control panel")
def control_panel(ctx):
    _open("control.exe")
    return "Открываю панель управления"


@command("открой настройки звука", "открой параметры звука")
def sound_settings(ctx):
    _open("ms-settings:sound")
    return "Открываю настройки звука"


@command("открой настройки интернета", "открой настройки вайфай", "открой параметры сети")
def network_settings(ctx):
    _open("ms-settings:network")
    return "Открываю настройки сети"


@command("открой установленные программы", "удаление программ")
def programs(ctx):
    _open("ms-settings:appsfeatures")
    return "Открываю список программ"


# ---------------------------------------------------------------- терминал
def _terminal(folder: Path, shell: str = "powershell.exe") -> None:
    subprocess.Popen([shell], cwd=str(folder), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


@command("открой терминал", "открой powershell", "открой консоль", "open terminal")
def terminal(ctx):
    _terminal(HOME)
    return "Открываю терминал"


@command("открой терминал в {folder}", "открой консоль в {folder}", description="«Открой терминал в загрузках»")
def terminal_in(ctx, folder):
    key = FOLDER_FORMS.get(folder, folder)
    if key not in FOLDERS:
        raise Skip("Терминал можно открыть в: " + ", ".join(FOLDERS))
    _terminal(FOLDERS[key])
    return f"Открываю терминал: {key}"


@command("открой командную строку", "open cmd")
def cmd(ctx):
    _terminal(HOME, "cmd.exe")
    return "Открываю командную строку"


@command("открой терминал от администратора", "терминал от имени администратора", description="Windows спросит разрешение")
def terminal_admin(ctx):
    code = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", None, str(HOME), 1)
    return "Открываю терминал администратора" if code > 32 else "Запуск отменён"


def _host(text: str) -> str | None:
    """«google точка com», «google com», «8.8.8.8» -> адрес; всё прочее -> None."""
    host = ".".join(w for w in text.replace("точка", " ").split()).strip(".")
    return host if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-]*(\.[A-Za-z0-9\-]+)+", host) else None


@command("пинг {host}", "пропингуй {host}", "ping {host}", description="Проверить связь с сайтом", atomic=True)
def ping(ctx, host):
    target = _host(host)
    if not target:
        raise Skip("Назовите адрес, например «пинг google точка com»")
    try:
        r = subprocess.run(["ping", "-n", "3", target], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return f"{target} не отвечает"
    times = [int(x) for x in re.findall(rb"[=<](\d+)\s*(?:ms|\xac\xe1)", r.stdout)]
    if r.returncode or not times:
        return f"{target} не отвечает"
    return f"{target} отвечает, около {round(sum(times[:3]) / len(times[:3]))} мс"


@command("очисти кэш днс", "сбрось днс", "flush dns")
def flush_dns(ctx):
    r = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "Кэш DNS очищен" if r.returncode == 0 else "Не получилось очистить кэш DNS"
