"""Кастомные виджеты Zeta: кнопки, переключатели, чат-пузыри, волна, тосты, боковая панель."""
from __future__ import annotations

import math
import random
import tkinter as tk
from collections import deque
from tkinter import font as tkfont
from tkinter import ttk

from .theme import C, EMOJI, FONT, F, S, animate, ease_in_out, ease_out, ease_out_back, lerp, loop, rrect


def _c(name: str) -> str:
    return C.get(name, name)


# ============================ кнопки ============================
class HoverButton(tk.Canvas):
    STYLES = {  # фон, фон при наведении, текст, текст при наведении
        "primary": ("accent", "accent_h", "#ffffff", "#ffffff"),
        "ghost": ("card2", "card3", "text", "text"),
        "danger": ("rec", "#ff7088", "#ffffff", "#ffffff"),
        "chip": ("card", "card2", "muted", "text"),
        "chip_on": ("#2a2457", "#332c6b", "#cfc6ff", "#ffffff"),
    }

    def __init__(self, master, text, command, w=None, h=36, style="primary", size=10, weight="bold", r=None):
        font = tkfont.Font(family=FONT, size=size, weight=weight)
        self.W = S(w) if w else font.measure(text) + S(32)
        self.H = S(h)
        super().__init__(master, width=self.W, height=self.H, bg=master["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.command, self.text, self.style, self.font = command, text, style, (FONT, size, weight)
        self.R = S(r) if r is not None else self.H // 2 if style.startswith("chip") else S(10)
        self._t, self._down, self._alpha = 0.0, False, 1.0
        self._draw()
        self.bind("<Enter>", lambda e: self._hover(1))
        self.bind("<Leave>", lambda e: (self._hover(0), setattr(self, "_down", False)))
        self.bind("<ButtonPress-1>", lambda e: (setattr(self, "_down", True), self._draw()))
        self.bind("<ButtonRelease-1>", self._release)

    def _hover(self, target):
        start = self._t
        animate(self, 130, lambda t: self._set(start + (target - start) * t), key="hover")

    def _set(self, t):
        self._t = t
        self._draw()

    def _release(self, e):
        was = self._down
        self._down = False
        self._draw()
        if was and 0 <= e.x <= self.W and 0 <= e.y <= self.H and self.command:
            self.command()

    def _draw(self):
        base, hov, fg, fg_h = self.STYLES[self.style]
        col = lerp(_c(base), _c(hov), self._t)
        if self._down:
            col = lerp(col, "#000000", 0.2)
        tc = lerp(_c(fg), _c(fg_h), self._t)
        if self._alpha < 1:
            col, tc = lerp(self["bg"], col, self._alpha), lerp(self["bg"], tc, self._alpha)
        self.delete("all")
        rrect(self, 1, 1, self.W - 1, self.H - 1, self.R, fill=col, outline=col)
        self.create_text(self.W / 2, self.H / 2, text=self.text, fill=tc, font=self.font)

    def fade_in(self, ms=300):
        self._alpha = 0.0
        self._draw()
        animate(self, ms, lambda t: (setattr(self, "_alpha", t), self._draw()), key="fade")

    def set_style(self, style):
        self.style = style
        self._draw()

    def set_text(self, text):
        self.text = text
        self._draw()


class IconButton(tk.Canvas):
    """Круглая кнопка с иконкой (send)."""

    def __init__(self, master, command, size=44, kind="send"):
        self.D = S(size)
        super().__init__(master, width=self.D, height=self.D, bg=master["bg"], highlightthickness=0, cursor="hand2")
        self.command, self.kind, self._t = command, kind, 0.0
        self._draw()
        self.bind("<Enter>", lambda e: self._hover(1))
        self.bind("<Leave>", lambda e: self._hover(0))
        self.bind("<ButtonRelease-1>", lambda e: command())

    def _hover(self, target):
        start = self._t
        animate(self, 130, lambda t: (setattr(self, "_t", start + (target - start) * t), self._draw()), key="hover")

    def _draw(self):
        d = self.D
        col = lerp(C["accent"], C["accent_h"], self._t)
        self.delete("all")
        self.create_oval(1, 1, d - 1, d - 1, fill=col, outline=col)
        c, a = d / 2, d * 0.17
        self.create_line(c, c + a, c, c - a, fill="white", width=max(2, S(2)), capstyle="round")
        self.create_line(c - a * 0.85, c - a * 0.1, c, c - a, c + a * 0.85, c - a * 0.1, fill="white", width=max(2, S(2)),
                         capstyle="round", joinstyle="round")


class Switch(tk.Canvas):
    def __init__(self, master, value=False, command=None, disabled=False):
        self.W, self.H = S(46), S(26)
        super().__init__(master, width=self.W, height=self.H, bg=master["bg"], highlightthickness=0,
                         cursor="arrow" if disabled else "hand2")
        self.value, self.command, self.disabled, self._t = bool(value), command, disabled, 1.0 if value else 0.0
        self._draw()
        self.bind("<ButtonRelease-1>", self._click)

    def _draw(self):
        W, H, pad = self.W, self.H, S(3)
        track = lerp(C["card3"], C["accent"], self._t)
        if self.disabled:
            track = lerp(track, C["bg"], 0.5)
        d = H - 2 * pad
        x = pad + self._t * (W - 2 * pad - d)
        self.delete("all")
        rrect(self, 0, 0, W, H, H // 2, fill=track, outline=track)
        self.create_oval(x, pad, x + d, pad + d, fill="#ffffff" if not self.disabled else C["muted"], outline="")

    def _click(self, e):
        if self.disabled:
            return
        self.set(not self.value)
        if self.command:
            self.command(self.value)

    def set(self, value, animated=True):
        self.value = bool(value)
        start, end = self._t, 1.0 if self.value else 0.0
        if animated:
            animate(self, 180, lambda t: (setattr(self, "_t", start + (end - start) * t), self._draw()), key="sw")
        else:
            self._t = end
            self._draw()


class Segmented(tk.Canvas):
    def __init__(self, master, options, value, command=None, size=9):
        font = tkfont.Font(family=FONT, size=size, weight="bold")
        self.options, self.value, self.command = list(options), value, command
        self.widths = [font.measure(o) + S(26) for o in self.options]
        self.H, self.pad = S(32), S(3)
        super().__init__(master, width=sum(self.widths) + 2 * self.pad, height=self.H, bg=master["bg"], highlightthickness=0,
                         cursor="hand2")
        self.font = (FONT, size, "bold")
        self._sx, self._sw = self._seg(self.options.index(value))
        self._draw()
        self.bind("<ButtonRelease-1>", self._click)

    def _seg(self, i):
        return self.pad + sum(self.widths[:i]), self.widths[i]

    def _draw(self):
        self.delete("all")
        rrect(self, 0, 0, int(self["width"]), self.H, S(10), fill=C["card2"], outline=C["card2"])
        rrect(self, self._sx, self.pad, self._sx + self._sw, self.H - self.pad, S(8), fill=C["accent"], outline=C["accent"])
        for i, o in enumerate(self.options):
            x, w = self._seg(i)
            self.create_text(x + w / 2, self.H / 2, text=o, font=self.font, fill="#ffffff" if o == self.value else C["muted"])

    def _click(self, e):
        for i in range(len(self.options)):
            x, w = self._seg(i)
            if x <= e.x < x + w and self.options[i] != self.value:
                self.set(self.options[i])
                if self.command:
                    self.command(self.value)
                return

    def set(self, value):
        self.value = value
        x0, w0 = self._sx, self._sw
        x1, w1 = self._seg(self.options.index(value))
        animate(self, 220, lambda t: (setattr(self, "_sx", x0 + (x1 - x0) * t), setattr(self, "_sw", w0 + (w1 - w0) * t),
                                      self._draw()), ease=ease_out_back, key="seg")


class Slider(tk.Canvas):
    def __init__(self, master, lo, hi, value, command=None, on_change=None, w=220):
        self.W, self.H = S(w), S(28)
        super().__init__(master, width=self.W, height=self.H, bg=master["bg"], highlightthickness=0, cursor="hand2")
        self.lo, self.hi, self.value, self.command, self.on_change = lo, hi, value, command, on_change
        self._grow = 0.0
        self._draw()
        self.bind("<ButtonPress-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda e: (self._pop(0), self.command and self.command(self.value)))

    def _pop(self, target):
        start = self._grow
        animate(self, 120, lambda t: (setattr(self, "_grow", start + (target - start) * t), self._draw()), key="pop")

    def _draw(self):
        pad = S(10)
        frac = (self.value - self.lo) / (self.hi - self.lo)
        x = pad + frac * (self.W - 2 * pad)
        cy = self.H / 2
        self.delete("all")
        self.create_line(pad, cy, self.W - pad, cy, fill=C["card3"], width=S(4), capstyle="round")
        self.create_line(pad, cy, x, cy, fill=C["accent"], width=S(4), capstyle="round")
        r = S(8) + self._grow * S(2)
        self.create_oval(x - r - S(3) * self._grow, cy - r - S(3) * self._grow, x + r + S(3) * self._grow, cy + r + S(3) * self._grow,
                         outline="", fill=lerp(C["card"], C["accent"], 0.35 * self._grow)) if self._grow else None
        self.create_oval(x - r, cy - r, x + r, cy + r, fill="#ffffff", outline="")

    def _drag(self, e):
        if not self._grow:
            self._pop(1)
        pad = S(10)
        frac = min(1, max(0, (e.x - pad) / (self.W - 2 * pad)))
        self.value = round(self.lo + frac * (self.hi - self.lo), 3)
        self._draw()
        if self.on_change:
            self.on_change(self.value)


# ============================ микрофон и волна ============================
class MicButton(tk.Canvas):
    """Кнопка микрофона: градиент-подобное свечение, кольца-волны, реакция на громкость."""

    def __init__(self, master, command, size=56):
        self.D = S(size)
        pad = S(14)
        super().__init__(master, width=self.D + 2 * pad, height=self.D + 2 * pad, bg=master["bg"], highlightthickness=0,
                         cursor="hand2")
        self.pad, self.state, self.level, self._lvl, self.phase, self._running, self._hov = pad, "off", 0.0, 0.0, 0.0, False, 0.0
        self.bind("<ButtonRelease-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._hover(1))
        self.bind("<Leave>", lambda e: self._hover(0))
        self._draw()

    def _hover(self, target):
        start = self._hov
        animate(self, 140, lambda t: (setattr(self, "_hov", start + (target - start) * t), self._draw()), key="hover")

    def set_state(self, state):  # off | loading | on
        self.state = state
        if state != "off" and not self._running:
            self._running = True
            loop(self, 33, self._tick)
        self._draw()

    def _tick(self):
        if self.state == "off":
            self._running = False
            self._draw()
            return False
        self.phase += 0.045
        self._lvl += (self.level - self._lvl) * 0.35
        self._draw()
        return True

    def _draw(self):
        d, p = self.D, self.pad
        cx = cy = p + d / 2
        col = {"off": C["accent"], "loading": C["warn"], "on": C["rec"]}[self.state]
        col = lerp(col, "#ffffff", 0.12 * self._hov)
        self.delete("all")
        if self.state != "off":
            for k in range(3):
                ph = (self.phase + k / 3) % 1.0
                r = d / 2 + ph * (p - 1) + self._lvl * S(6) * (1 - ph)
                self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=lerp(col, C["bg"], min(1, ph * 1.1)), width=S(2))
        else:
            self.create_oval(cx - d / 2 - S(3) * self._hov, cy - d / 2 - S(3) * self._hov, cx + d / 2 + S(3) * self._hov,
                             cy + d / 2 + S(3) * self._hov, outline="", fill=lerp(C["bg"], C["accent"], 0.25 * self._hov))
        scale = 1 + self._lvl * 0.08 if self.state == "on" else 1
        r = d / 2 * scale
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline=col)
        self.create_oval(cx - r * 0.78, cy - r * 0.9, cx + r * 0.78, cy - r * 0.05, fill=lerp(col, "#ffffff", 0.14), outline="")
        # значок микрофона
        u = d / 56
        self.create_rectangle(cx - 5 * u, cy - 13 * u, cx + 5 * u, cy + 2 * u, fill="white", outline="white")
        self.create_oval(cx - 5 * u, cy - 16 * u, cx + 5 * u, cy - 8 * u, fill="white", outline="white")
        self.create_oval(cx - 5 * u, cy - 3 * u, cx + 5 * u, cy + 5 * u, fill="white", outline="white")
        self.create_arc(cx - 10 * u, cy - 9 * u, cx + 10 * u, cy + 9 * u, start=200, extent=140, style="arc", outline="white",
                        width=max(2, S(2)))
        self.create_line(cx, cy + 9 * u, cx, cy + 14 * u, fill="white", width=max(2, S(2)))
        self.create_line(cx - 5 * u, cy + 14 * u, cx + 5 * u, cy + 14 * u, fill="white", width=max(2, S(2)), capstyle="round")


class Waveform(tk.Canvas):
    """Бегущая волна громкости + распознанный текст (показывается вместо поля ввода во время прослушивания)."""

    BARS = 44

    def __init__(self, master, bg):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.levels = deque([0.0] * self.BARS, maxlen=self.BARS)
        self.target = self.cur = self.phase = 0.0
        self.mode, self.text, self._running = "idle", "", False
        self.bind("<Configure>", lambda e: self._draw())

    def start(self, mode="listen"):
        self.mode = mode
        if not self._running:
            self._running = True
            loop(self, 33, self._tick)

    def stop(self):
        self.mode = "idle"

    def push(self, level):
        self.target = level

    def set_text(self, text):
        self.text = text
        self._draw()

    def _tick(self):
        self.phase += 0.15
        if self.mode == "idle":
            self.target = 0
        self.cur += (self.target - self.cur) * 0.5
        self.target *= 0.85
        self.levels.append(self.cur if self.mode == "listen" else (0.35 + 0.3 * math.sin(self.phase)) if self.mode == "loading" else 0)
        self._draw()
        if self.mode == "idle" and max(self.levels) < 0.01:
            self._running = False
            return False
        return True

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        self.delete("all")
        bars_w = min(S(230), w * 0.45)
        x0 = w - bars_w - S(12)
        step = bars_w / self.BARS
        for i, v in enumerate(self.levels):
            hh = max(S(3), min(h * 0.8, v * h * 1.4))
            x = x0 + i * step
            col = lerp(C["accent"], C["accent2"], i / self.BARS)
            col = lerp(C["card2"], col, 0.35 + 0.65 * (i / self.BARS))
            self.create_line(x, h / 2 - hh / 2, x, h / 2 + hh / 2, fill=col, width=max(2, step * 0.55), capstyle="round")
        txt = self.text or ("Слушаю…" if self.mode == "listen" else "Загрузка модели…" if self.mode == "loading" else "")
        self.create_text(S(16), h / 2, anchor="w", text=txt, width=max(S(40), x0 - S(28)),
                         fill=C["text"] if self.text else C["muted"], font=F(11, italic=not self.text))


# ============================ прокрутка и чат ============================
class ScrollFrame(tk.Frame):
    def __init__(self, master, bg):
        super().__init__(master, bg=bg)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Zeta.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        for w in (self.canvas, self.inner):
            w.bind("<Enter>", self._bind_wheel)
            w.bind("<Leave>", self._unbind_wheel)

    def _on_scroll(self, lo, hi):
        self.sb.set(lo, hi)
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.sb.grid_remove()
        else:
            self.sb.grid(row=0, column=1, sticky="ns")

    def _bind_wheel(self, e=None):
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def _unbind_wheel(self, e=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, e):
        top, bot = self.canvas.yview()
        if top <= 0 and bot >= 1:
            return
        self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units")

    def scroll_end(self, animated=True):
        self.after(25, lambda: self._scroll_end(animated))

    def _scroll_end(self, animated):
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
            top, bot = self.canvas.yview()
            span = bot - top
            target = max(0.0, 1.0 - span)
            if not animated or abs(target - top) < 0.002:
                self.canvas.yview_moveto(target)
                return
            animate(self, 260, lambda t: self.canvas.yview_moveto(top + (target - top) * t), key="scroll")
        except tk.TclError:
            pass


def draw_logo(canvas, x, y, size, bg):
    """Логотип Zeta: скруглённый квадрат с бликом и буквой Z."""
    h = size / 2
    rrect(canvas, x - h, y - h, x + h, y + h, size * 0.28, fill=C["accent"], outline=C["accent"])
    rrect(canvas, x - h + size * 0.06, y - h + size * 0.06, x + h - size * 0.06, y, size * 0.22,
          fill=lerp(C["accent"], "#ffffff", 0.14), outline="")
    rrect(canvas, x - h, y - h * 0.15, x + h, y + h, size * 0.28, fill=C["accent"], outline=C["accent"])
    a = size * 0.22
    canvas.create_line(x - a, y - a, x + a, y - a, x - a, y + a, x + a, y + a, fill="white", width=max(2, size * 0.1),
                       capstyle="round", joinstyle="round")


class Avatar(tk.Canvas):
    def __init__(self, master, size=30):
        d = S(size)
        super().__init__(master, width=d, height=d, bg=master["bg"], highlightthickness=0)
        draw_logo(self, d / 2, d / 2, d * 0.92, master["bg"])


class Bubble(tk.Canvas):
    """Сообщение: user (акцент), zeta (карточка), note (приглушённая заметка), sys (по центру)."""

    def __init__(self, master, text, kind, maxw, on_copy=None):
        super().__init__(master, bg=master["bg"], highlightthickness=0, bd=0)
        self.text, self.kind, self.on_copy = text, kind, on_copy
        self.parent_bg = master["bg"]
        self.layout(maxw)
        self.bind("<Double-Button-1>", lambda e: on_copy and on_copy(self.text))
        if kind in ("user", "zeta"):
            self.configure(cursor="xterm")

    def _style(self):
        k = self.kind
        if k == "user":
            return dict(fill=C["accent"], outline=C["accent"], fg="#ffffff", font=F(11), px=16, py=10)
        if k == "zeta":
            return dict(fill=C["card"], outline=C["line"], fg=C["text"], font=F(11), px=16, py=10)
        if k == "note":
            return dict(fill=None, outline=None, fg=C["dim"], font=F(9, italic=True), px=4, py=0)
        return dict(fill=C["card"], outline=C["card"], fg=C["muted"], font=F(9), px=12, py=5)

    def layout(self, maxw):
        st = self._style()
        self.st = st
        self.delete("all")
        px, py = S(st["px"]), S(st["py"])
        txt = self.create_text(px, py, text=self.text, anchor="nw", width=max(S(60), maxw - 2 * px), fill=st["fg"], font=st["font"])
        x1, y1, x2, y2 = self.bbox(txt)
        w, h = x2 - x1 + 2 * px, y2 - y1 + 2 * py
        self.configure(width=w, height=h)
        self.rect = None
        if st["fill"]:
            self.rect = rrect(self, 1, 1, w - 1, h - 1, S(16) if self.kind != "sys" else h // 2, fill=st["fill"], outline=st["outline"])
            self.tag_lower(self.rect)
        self.txt = txt

    def fade_in(self, ms=260):
        st, bg = self.st, self.parent_bg

        def step(t):
            if self.rect:
                self.itemconfigure(self.rect, fill=lerp(bg, st["fill"], t), outline=lerp(bg, st["outline"], t))
            self.itemconfigure(self.txt, fill=lerp(bg, st["fg"], t))
        step(0)
        animate(self, ms, step, key="fade")


class TypingBubble(tk.Canvas):
    def __init__(self, master):
        self.W, self.H = S(64), S(38)
        super().__init__(master, width=self.W, height=self.H, bg=master["bg"], highlightthickness=0)
        self.phase = 0.0
        self._draw()
        loop(self, 33, self._tick)

    def _tick(self):
        self.phase += 0.22
        self._draw()

    def _draw(self):
        self.delete("all")
        rrect(self, 1, 1, self.W - 1, self.H - 1, S(16), fill=C["card"], outline=C["line"])
        for i in range(3):
            k = (math.sin(self.phase - i * 0.9) + 1) / 2
            x, y = self.W / 2 + (i - 1) * S(12), self.H / 2 - k * S(4)
            r = S(3.2) + k * S(0.8)
            self.create_oval(x - r, y - r, x + r, y + r, fill=lerp(C["dim"], C["text"], k), outline="")


class ChatView(ScrollFrame):
    def __init__(self, master, on_copy=None):
        super().__init__(master, C["bg"])
        self.on_copy = on_copy
        self.bubbles: list[Bubble] = []
        self.typing_row = None
        self.count = 0
        self.canvas.bind("<Configure>", self._relayout, add="+")

    def max_width(self):
        w = self.canvas.winfo_width()
        return max(S(260), min(S(640), int(w * 0.74)))

    def _relayout(self, e=None):
        mw = self.max_width()
        for b in self.bubbles:
            if b.winfo_exists() and abs(getattr(b, "_mw", 0) - mw) > 8:
                b._mw = mw
                b.layout(mw)

    def add(self, kind, text, animate_in=True):
        self.set_typing(False)
        row = tk.Frame(self.inner, bg=C["bg"])
        row.pack(fill="x", padx=S(10), pady=(S(5) if kind in ("user", "zeta") else S(2), S(2)))
        b = Bubble(row, text, kind, self.max_width(), self.on_copy)
        b._mw = self.max_width()
        if kind == "user":
            b.pack(side="right")
        elif kind == "zeta":
            Avatar(row).pack(side="left", anchor="n", padx=(0, S(10)))
            b.pack(side="left")
        elif kind == "note":
            tk.Frame(row, bg=C["bg"], width=S(40)).pack(side="left")
            b.pack(side="left")
        else:
            b.pack()
        self.bubbles.append(b)
        self.count += 1
        if animate_in:
            b.fade_in()
        self.scroll_end()
        return row

    def add_actions(self, buttons):
        """Ряд кнопок под сообщением Zeta: [(текст, callback, style)]."""
        row = tk.Frame(self.inner, bg=C["bg"])
        row.pack(fill="x", padx=S(10), pady=(0, S(4)))
        tk.Frame(row, bg=C["bg"], width=S(40)).pack(side="left")
        for text, cb, style in buttons:
            def go(cb=cb):
                row.destroy()
                cb()
            HoverButton(row, text, go, h=32, style=style, w=84).pack(side="left", padx=(0, S(8)))
        self.scroll_end()
        return row

    def set_typing(self, on):
        if on and self.typing_row is None:
            self.typing_row = tk.Frame(self.inner, bg=C["bg"])
            self.typing_row.pack(fill="x", padx=S(10), pady=S(5))
            Avatar(self.typing_row).pack(side="left", anchor="n", padx=(0, S(10)))
            TypingBubble(self.typing_row).pack(side="left")
            self.scroll_end()
        elif not on and self.typing_row is not None:
            self.typing_row.destroy()
            self.typing_row = None


# ============================ тосты ============================
class ToastHost:
    COLORS = {"info": "accent2", "ok": "ok", "warn": "warn", "err": "rec"}

    def __init__(self, parent):
        self.parent, self.active = parent, []

    def show(self, text, kind="info", ms=2800):
        accent = C[self.COLORS.get(kind, "accent2")]
        cv = tk.Canvas(self.parent, bg=self.parent["bg"], highlightthickness=0)
        t = cv.create_text(S(20), S(12), text=text, anchor="nw", width=S(270), fill=C["text"], font=F(10))
        x1, y1, x2, y2 = cv.bbox(t)
        w, h = x2 - x1 + S(36), y2 - y1 + S(24)
        cv.configure(width=w, height=h)
        card = rrect(cv, 1, 1, w - 1, h - 1, S(12), fill=C["card2"], outline=C["line"])
        cv.tag_lower(card)
        cv.create_line(S(9), S(10), S(9), h - S(10), fill=accent, width=S(3), capstyle="round")
        y = S(14) + sum(a.winfo_reqheight() + S(8) for a in self.active)
        cv.place(relx=1.0, x=w + S(20), y=y, anchor="ne")
        tk.Misc.lift(cv)
        self.active.append(cv)
        animate(cv, 380, lambda p: cv.place_configure(x=int((w + S(20)) * (1 - p) - S(18))), ease=ease_out_back, key="toast")

        def leave():
            if not cv.winfo_exists():
                return
            animate(cv, 240, lambda p: cv.place_configure(x=int(-S(18) + (w + S(30)) * p)), ease=ease_in_out, key="toast",
                    done=lambda: (self.active.remove(cv) if cv in self.active else None, cv.destroy()))
        cv.after(ms, leave)


# ============================ боковая панель ============================
def _icon(cv, kind, cx, cy, s):
    """Иконки рисуются векторно. -> [(id, атрибут цвета)]"""
    ids = []
    w = max(2, S(1.8))
    if kind == "chat":
        ids.append((rrect(cv, cx - s, cy - s * 0.8, cx + s, cy + s * 0.55, s * 0.45, fill="", outline="#fff", width=w), "outline"))
        ids.append((cv.create_line(cx - s * 0.45, cy + s * 0.5, cx - s * 0.6, cy + s * 0.95, cx, cy + s * 0.5, fill="#fff", width=w,
                                   capstyle="round", joinstyle="round"), "fill"))
    elif kind == "plugins":
        g, q = s * 0.12, s * 0.9
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            x, y = cx + dx * (q / 2 + g), cy + dy * (q / 2 + g)
            ids.append((rrect(cv, x - q / 2, y - q / 2, x + q / 2, y + q / 2, s * 0.22, fill="", outline="#fff", width=w), "outline"))
    elif kind == "settings":
        for i, k in enumerate((-0.7, 0, 0.7)):
            y = cy + k * s
            ids.append((cv.create_line(cx - s, y, cx + s, y, fill="#fff", width=w, capstyle="round"), "fill"))
            kx = cx + (-0.35, 0.4, -0.1)[i] * s
            ids.append((cv.create_oval(kx - s * 0.22, y - s * 0.22, kx + s * 0.22, y + s * 0.22, fill=C["side"], outline="#fff",
                                       width=w), "outline"))
    return ids


class Sidebar(tk.Canvas):
    W = 220
    ROW_H, ROW_GAP, TOP = 44, 6, 150

    def __init__(self, master, items, on_select):
        super().__init__(master, width=S(self.W), bg=C["side"], highlightthickness=0, bd=0)
        self.items, self.on_select, self.current = items, on_select, items[0][0]
        self.hover = {k: 0.0 for k, _, _ in items}
        self.sel_t = {k: 1.0 if i == 0 else 0.0 for i, (k, _, _) in enumerate(items)}
        self.rows, self.status_items = {}, {}
        W = S(self.W)
        draw_logo(self, S(46), S(52), S(40), C["side"])
        self.create_text(S(76), S(44), text="Zeta", anchor="w", fill=C["text"], font=F(17, "bold"))
        self.create_text(S(76), S(64), text="офлайн-ассистент", anchor="w", fill=C["muted"], font=F(9))
        self.sel_rect = rrect(self, S(12), self._row_y(0), W - S(12), self._row_y(0) + S(self.ROW_H), S(12),
                              fill=lerp(C["side"], C["accent"], 0.2), outline="")
        self.sel_bar = rrect(self, 0, self._row_y(0) + S(10), S(4), self._row_y(0) + S(self.ROW_H) - S(10), S(2),
                             fill=C["accent"], outline="")
        for i, (key, label, icon) in enumerate(items):
            y = self._row_y(i)
            hov = rrect(self, S(12), y, W - S(12), y + S(self.ROW_H), S(12), fill=C["side"], outline="")
            self.tag_lower(hov, self.sel_rect)
            cy = y + S(self.ROW_H) / 2
            ico = _icon(self, icon, S(36), cy, S(9))
            txt = self.create_text(S(60), cy, text=label, anchor="w", font=F(11, "bold" if i == 0 else "normal"), fill=C["text"])
            self.rows[key] = dict(hov=hov, ico=ico, txt=txt, y=y)
            self._paint(key)
        self.hint = self.create_text(S(20), 0, anchor="sw", fill=C["dim"], font=F(8), text="Ctrl+Alt+Z — включить микрофон\nиз любого окна", justify="left")
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._hover_row(None))
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<Configure>", lambda e: self._layout_bottom())
        self._hovering = None

    def _row_y(self, i):
        return S(self.TOP) + i * S(self.ROW_H + self.ROW_GAP)

    def _index_at(self, y):
        for i in range(len(self.items)):
            if self._row_y(i) <= y <= self._row_y(i) + S(self.ROW_H):
                return i
        return None

    def _motion(self, e):
        i = self._index_at(e.y)
        self._hover_row(self.items[i][0] if i is not None else None)
        self.configure(cursor="hand2" if i is not None else "arrow")

    def _hover_row(self, key):
        if key == getattr(self, "_hovering", None):
            return
        old, self._hovering = getattr(self, "_hovering", None), key
        for k, target in ((old, 0.0), (key, 1.0)):
            if k is None:
                continue
            start = self.hover[k]
            animate(self, 160, lambda t, k=k, s=start, g=target: (self.hover.__setitem__(k, s + (g - s) * t), self._paint(k)), key=f"h-{k}")

    def _paint(self, key):
        r = self.rows[key]
        self.itemconfigure(r["hov"], fill=lerp(C["side"], C["card"], self.hover[key]))
        col = lerp(C["muted"], C["text"], max(self.sel_t[key], self.hover[key] * 0.8))
        self.itemconfigure(r["txt"], fill=col)
        for item, attr in r["ico"]:
            if attr == "outline" and self.itemcget(item, "fill") == C["side"]:
                self.itemconfigure(item, outline=col)
            else:
                self.itemconfigure(item, **{attr: lerp(C["muted"], C["accent_h"], self.sel_t[key]) if self.sel_t[key] > 0.5 else col})

    def _click(self, e):
        i = self._index_at(e.y)
        if i is not None:
            self.on_select(self.items[i][0])

    def select(self, key):
        if key == self.current:
            return
        i_old = [k for k, _, _ in self.items].index(self.current)
        i_new = [k for k, _, _ in self.items].index(key)
        y0, y1 = self._row_y(i_old), self._row_y(i_new)
        old, self.current = self.current, key
        s_old, s_new = self.sel_t[old], self.sel_t[key]

        def step(t):
            y = y0 + (y1 - y0) * t
            W = S(self.W)
            self.coords(self.sel_rect, *[v for v in _flat(S(12), y, W - S(12), y + S(self.ROW_H), S(12))])
            self.coords(self.sel_bar, *[v for v in _flat(0, y + S(10), S(4), y + S(self.ROW_H) - S(10), S(2))])
            self.sel_t[old] = s_old * (1 - t)
            self.sel_t[key] = s_new + (1 - s_new) * t
            self._paint(old)
            self._paint(key)
        animate(self, 300, step, ease=ease_out_back, key="sel")

    def _layout_bottom(self):
        h = self.winfo_height()
        self.coords(self.hint, S(20), h - S(16))
        base = h - S(70)
        for i, (name, (dot, txt)) in enumerate(self.status_items.items()):
            y = base - (len(self.status_items) - i) * S(22) + S(22)
            self.coords(dot, S(24), y - S(5), S(32), y + S(3))
            self.coords(txt, S(42), y)

    def set_status(self, name, text, color):
        if name not in self.status_items:
            dot = self.create_oval(0, 0, 0, 0, fill=color, outline="")
            txt = self.create_text(0, 0, anchor="w", text=text, fill=C["muted"], font=F(9))
            self.status_items[name] = (dot, txt)
        dot, txt = self.status_items[name]
        self.itemconfigure(txt, text=text)
        self.itemconfigure(dot, fill=color)
        self._layout_bottom()


def _flat(x1, y1, x2, y2, r):
    from .theme import rrect_points
    return rrect_points(x1, y1, x2, y2, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
