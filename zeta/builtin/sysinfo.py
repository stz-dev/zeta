"""Состояние компьютера: батарея, диск, память, процессор, аптайм, IP."""
from __future__ import annotations

import ctypes
import shutil
import socket
import time
from ctypes import wintypes

from zeta.api import Plugin
from zeta.winutil import kernel32, plural

plugin = Plugin("sysinfo", "Батарея, диск, память, процессор, IP", icon="📊", category="Система", title="Состояние ПК")


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", wintypes.DWORD),
                ("BatteryFullLifeTime", wintypes.DWORD)]


class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class _FileTime(ctypes.Structure):
    _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]


def _ft(f: _FileTime) -> int:
    return (f.hi << 32) | f.lo


def battery_text() -> str:
    s = _PowerStatus()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    if s.BatteryFlag == 128 or s.BatteryLifePercent == 255:
        return "Батареи нет — это стационарный компьютер или она не определяется"
    text = f"Заряд {s.BatteryLifePercent}%"
    text += ", подключено к питанию" if s.ACLineStatus == 1 else ", работает от батареи"
    if s.ACLineStatus != 1 and s.BatteryLifeTime != 0xFFFFFFFF:
        h, m = divmod(s.BatteryLifeTime // 60, 60)
        text += f", хватит примерно на {h} ч {m} мин"
    return text


def memory_text() -> str:
    m = _MemStatus()
    m.dwLength = ctypes.sizeof(m)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    gb = 1024 ** 3
    return f"Память: занято {m.dwMemoryLoad}%, свободно {m.ullAvailPhys / gb:.1f} из {m.ullTotalPhys / gb:.1f} ГБ"


def disk_text() -> str:
    u = shutil.disk_usage("C:\\")
    gb = 1024 ** 3
    return f"Диск C: свободно {u.free / gb:.0f} из {u.total / gb:.0f} ГБ"


def cpu_text() -> str:
    def sample():
        i, k, u = _FileTime(), _FileTime(), _FileTime()
        kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
        return _ft(i), _ft(k) + _ft(u)  # (простой, всего: kernel включает idle)

    i1, t1 = sample()
    time.sleep(0.4)
    i2, t2 = sample()
    total = max(t2 - t1, 1)
    return f"Процессор загружен на {round(100 * (1 - (i2 - i1) / total))}%"


def uptime_text() -> str:
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    sec = kernel32.GetTickCount64() // 1000
    d, rest = divmod(sec, 86400)
    h, rest = divmod(rest, 3600)
    m = rest // 60
    parts = []
    if d:
        parts.append(f"{d} {plural(d, ('день', 'дня', 'дней'))}")
    parts.append(f"{h} {plural(h, ('час', 'часа', 'часов'))}")
    parts.append(f"{m} {plural(m, ('минуту', 'минуты', 'минут'))}")
    return "Компьютер работает " + " ".join(parts)


def ip_text() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # UDP: пакеты не отправляются, только выбирается маршрут
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = socket.gethostbyname(socket.gethostname())
    return f"Локальный IP-адрес: {ip}"


@plugin.command("заряд батареи", "сколько заряда", "battery",
                examples=["сколько процентов батарея", "скоро сядет аккумулятор", "какой уровень заряда", "надо ли ставить на зарядку"])
def battery(ctx):
    return battery_text()


@plugin.command("сколько свободно на диске", "свободное место на диске", "disk space",
                examples=["много ли места на диске", "сколько осталось места", "хватает ли памяти на диске"])
def disk(ctx):
    return disk_text()


@plugin.command("сколько свободно оперативной памяти", "загрузка памяти", "memory usage",
                examples=["сколько оперативки свободно", "много ли памяти занято", "не тормозит ли из-за памяти"])
def memory(ctx):
    return memory_text()


@plugin.command("загрузка процессора", "насколько загружен процессор", "cpu usage",
                examples=["как нагружен процессор", "почему всё тормозит", "сколько процентов процессор"])
def cpu(ctx):
    return cpu_text()


@plugin.command("сколько работает компьютер", "аптайм", "uptime",
                examples=["как давно включён компьютер", "когда я его включал", "сколько времени он включён"])
def uptime(ctx):
    return uptime_text()


@plugin.command("какой у меня айпи", "мой ip", "my ip", examples=["какой у меня адрес в сети", "подскажи мой локальный адрес"])
def ip(ctx):
    return ip_text()


@plugin.command("состояние компьютера", "системная информация", "system info",
                examples=["как там компьютер", "дай сводку по системе", "как себя чувствует система"])
def summary(ctx):
    return "\n".join([battery_text(), memory_text(), disk_text(), cpu_text(), uptime_text()])
