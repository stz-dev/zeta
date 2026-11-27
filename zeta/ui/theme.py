"""Цвета, масштаб под DPI и движок анимаций."""
from __future__ import annotations

import time

FONT = "Segoe UI"
EMOJI = "Segoe UI Emoji"

C = dict(
    bg="#0b0d14", side="#0f121b", card="#161a27", card2="#1e2335", card3="#262c44", line="#272d44",
    text="#eceef6", muted="#8b93ad", dim="#5b6280",
    accent="#7c5cff", accent_h="#947bff", accent2="#38bdf8",
    ok="#34d399", warn="#fbbf24", rec="#ff4d6a",
)

_scale = 1.0


def set_scale(root) -> None:
    global _scale
    _scale = max(1.0, root.winfo_fpixels("1i") / 96.0)


def S(px: float) -> int:
    """Пиксели с учётом DPI (шрифты в пунктах масштабируются Tk сами)."""
    return int(round(px * _scale))


def F(size: float, weight: str = "normal", italic: bool = False):
    return (FONT, size, weight + (" italic" if italic else ""))


# ---------- цвет ----------
def _rgb(h: str):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def lerp(a: str, b: str, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


# ---------- анимации ----------
def ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    return 3 * t * t - 2 * t ** 3


def ease_out_back(t: float) -> float:
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def animate(widget, ms: int, fn, ease=ease_out, key: str = "default", done=None) -> None:
    """Плавно вызывает fn(t) для t: 0→1. Новая анимация с тем же key отменяет предыдущую."""
    tokens = widget.__dict__.setdefault("_anim_tokens", {})
    token = object()
    tokens[key] = token
    start = time.perf_counter()

    def step():
        if tokens.get(key) is not token:
            return
        try:
            if not widget.winfo_exists():
                return
            t = min(1.0, (time.perf_counter() - start) * 1000 / ms)
            fn(ease(t))
            if t < 1:
                widget.after(15, step)
            elif done:
                done()
        except Exception:  # noqa: BLE001  виджет уничтожен посреди анимации
            return

    step()


def loop(widget, interval_ms: int, fn) -> None:
    """Повторяет fn(), пока он возвращает не False и виджет жив."""
    def step():
        try:
            if not widget.winfo_exists():
                return
            if fn() is False:
                return
            widget.after(interval_ms, step)
        except Exception:  # noqa: BLE001
            return
    widget.after(interval_ms, step)


def rrect_points(x1, y1, x2, y2, r):
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
            x1, y2 - r, x1, y1 + r, x1, y1]


def rrect(canvas, x1, y1, x2, y2, r, **kw):
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    return canvas.create_polygon(rrect_points(x1, y1, x2, y2, r), smooth=True, **kw)
