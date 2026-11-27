"""Мелкие обёртки над Windows API для плагинов (без внешних зависимостей)."""
from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
CREATE_NO_WINDOW = 0x08000000

KEYS: dict[str, int] = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "capslock": 0x14,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "printscreen": 0x2C,
    "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1, "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD,
}
KEYS.update({chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)})        # a-z → VK 0x41-0x5A
KEYS.update({str(d): 0x30 + d for d in range(10)})                           # 0-9
KEYS.update({f"f{n}": 0x6F + n for n in range(1, 13)})                       # f1-f12
VK = KEYS                                                                    # старое имя
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}


def hotkey(*keys: str) -> None:
    """Нажать сочетание клавиш: hotkey('win', 'd'), hotkey('ctrl', 'alt', 'f5')."""
    codes = [KEYS[k.lower()] for k in keys]
    for c in codes:
        user32.keybd_event(c, 0, 1 if c in _EXTENDED else 0, 0)
    for c in reversed(codes):
        user32.keybd_event(c, 0, (1 if c in _EXTENDED else 0) | 2, 0)


def run_hidden(args: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW,
                          encoding="utf-8", errors="replace")


def powershell(script: str, timeout: int = 20) -> subprocess.CompletedProcess:
    return run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout)


# ---------- буфер обмена (CF_UNICODETEXT) ----------
CF_UNICODETEXT = 13
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]


def get_clipboard() -> str:
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str) -> bool:
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
        return True
    finally:
        user32.CloseClipboard()


# ---------- ввод текста в активное окно (SendInput, Unicode) ----------
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):  # нужен для правильного размера union
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def type_text(text: str) -> None:
    """Печатает текст в окно, которое сейчас в фокусе."""
    items = []
    for ch in text:
        for flag in (0x0004, 0x0004 | 0x0002):  # KEYEVENTF_UNICODE, затем ещё и KEYUP
            i = _INPUT(type=1)
            i.ki = _KEYBDINPUT(0, ord(ch), flag, 0, 0)
            items.append(i)
    arr = (_INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(_INPUT))


def plural(n: int, forms: tuple[str, str, str]) -> str:
    """plural(5, ('минута','минуты','минут')) -> 'минут'."""
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]
