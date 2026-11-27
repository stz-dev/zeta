"""Главное окно Zeta.

Потоки: UI — главный поток; команды выполняются в рабочем потоке, голос слушается в своём.
Всё общение с UI идёт через очередь `ui_q` (события: user, zeta, sys, toast, level, partial, mic, dl, ...).
"""
from __future__ import annotations

import ctypes
import math
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, ttk

from .. import __version__, models
from ..core import RES, ROOT, Assistant, load_config, save_config
from ..parser import normalize, strip_wake_word
from . import theme
from .theme import C, EMOJI, F, S, animate, ease_in_out, ease_out, lerp, loop
from .widgets import (ChatView, HoverButton, IconButton, MicButton, ScrollFrame, Segmented, Sidebar, Slider, Switch,
                      ToastHost, Waveform, draw_logo)

HOTKEY = "ctrl+alt+z"
SUGGESTIONS = ["который час", "таймер на 5 минут", "сделай скриншот", "заряд батареи", "включи музыку", "добавь задачу купить хлеб"]
TEMPLATE = '''from zeta.api import Plugin

plugin = Plugin("{name}", "Описание плагина", icon="🧩", category="Прочее", author="Я")


@plugin.command("скажи привет {{name}}", "say hello to {{name}}", description="Пример команды со слотом")
def hello(ctx, name):
    return f"Привет, {{name}}!"


# examples — перефразировки для смыслового поиска (только для команд без слотов):
@plugin.command("подбодри меня", examples=["поддержи меня", "скажи что-нибудь хорошее", "мне грустно"])
def cheer(ctx):
    n = ctx.store.get("count", 0) + 1        # ctx.store — файл-хранилище плагина
    ctx.store.set("count", n)
    return f"У тебя всё получится! (это уже {{n}}-й раз)"


# Для опасных действий спрашивай подтверждение:
@plugin.command("сделай что-то опасное")
def danger(ctx):
    return ctx.confirm("Точно сделать?", lambda: "Сделано")
'''


def _beep(freq):
    def run():
        try:
            import winsound
            winsound.Beep(freq, 70)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True).start()


# ============================ карточка плагина ============================
class PluginCard(tk.Frame):
    def __init__(self, master, plugin, enabled, locked, on_toggle):
        super().__init__(master, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        self.plugin, self.open, self.body_h = plugin, False, 0
        head = tk.Frame(self, bg=C["card"], cursor="hand2")
        head.pack(fill="x", padx=S(16), pady=S(14))
        head.columnconfigure(1, weight=1)
        ico = tk.Canvas(head, width=S(46), height=S(46), bg=C["card"], highlightthickness=0)
        theme.rrect(ico, 0, 0, S(46), S(46), S(14), fill=lerp(C["card"], C["accent"], 0.22), outline="")
        ico.create_text(S(23), S(24), text=plugin.icon, font=(EMOJI, 17), fill="#ffffff")
        ico.grid(row=0, column=0, rowspan=2, padx=(0, S(14)))
        n = len(plugin.commands)
        tk.Label(head, text=plugin.title, bg=C["card"], fg=C["text"], font=F(12, "bold"), anchor="w").grid(row=0, column=1, sticky="sw")
        tk.Label(head, text=f"{plugin.description}", bg=C["card"], fg=C["muted"], font=F(9), anchor="w", justify="left",
                 wraplength=S(520)).grid(row=1, column=1, sticky="nw")
        meta = f"{plugin.category}  ·  {n} команд  ·  v{plugin.version}  ·  {plugin.author}"
        tk.Label(head, text=meta, bg=C["card"], fg=C["dim"], font=F(8), anchor="w").grid(row=2, column=1, sticky="w", pady=(4, 0))
        right = tk.Frame(head, bg=C["card"])
        right.grid(row=0, column=2, rowspan=3, padx=(S(10), 0))
        self.chev = tk.Label(right, text="⌄", bg=C["card"], fg=C["muted"], font=F(14))
        self.chev.pack(side="right", padx=(S(12), 0))
        if locked:
            tk.Label(right, text="базовый", bg=C["card"], fg=C["dim"], font=F(9)).pack(side="right")
        else:
            self.switch = Switch(right, enabled, lambda v: on_toggle(plugin.name, v))
            self.switch.pack(side="right")
        self.wrap = tk.Frame(self, bg=C["card"], height=0)
        self.wrap.pack(fill="x")
        self.wrap.pack_propagate(False)
        self.body = tk.Frame(self.wrap, bg=C["card"])
        self._fill_body()
        for w in (self, head, ico, *head.winfo_children()):
            if not isinstance(w, tk.Canvas) or w is ico:
                w.bind("<ButtonRelease-1>", lambda e: self.toggle(), add="+")
        for w in (self, head):
            w.bind("<Enter>", lambda e: self._hl(1))
            w.bind("<Leave>", lambda e: self._hl(0))
        if enabled is False:
            self.dim()

    def dim(self):
        pass

    def _hl(self, target):
        cur = getattr(self, "_h", 0.0)
        animate(self, 160, lambda t: (setattr(self, "_h", cur + (target - cur) * t),
                                      self.configure(highlightbackground=lerp(C["line"], C["accent"], 0.7 * self._h))), key="hl")

    def _fill_body(self):
        tk.Frame(self.body, bg=C["line"], height=1).pack(fill="x", padx=S(16))
        for c in self.plugin.commands:
            row = tk.Frame(self.body, bg=C["card"])
            row.pack(fill="x", padx=S(16), pady=(S(8), 0))
            first = c.patterns[0].raw
            tk.Label(row, text=first, bg=C["card"], fg=C["text"], font=F(10, "bold"), anchor="w", justify="left",
                     wraplength=S(640)).pack(anchor="w")
            others = "  ·  ".join(p.raw for p in c.patterns[1:3])
            sub = others + (f"   ≈ {len(c.examples)} примеров для смыслового поиска" if c.examples else "")
            if c.description:
                sub = c.description + ("\n" + sub if sub else "")
            if sub:
                tk.Label(row, text=sub, bg=C["card"], fg=C["muted"], font=F(9), anchor="w", justify="left",
                         wraplength=S(640)).pack(anchor="w")
        tk.Frame(self.body, bg=C["card"], height=S(12)).pack()

    def toggle(self):
        self.open = not self.open
        self.update_idletasks()
        self.body.place(x=0, y=0, relwidth=1)
        self.update_idletasks()
        full = self.body.winfo_reqheight()
        start = self.wrap.winfo_height()
        end = full if self.open else 0
        self.chev.configure(text="⌃" if self.open else "⌄")
        animate(self.wrap, 260, lambda t: self.wrap.configure(height=max(0, int(start + (end - start) * t))), ease=ease_out, key="exp")


# ============================ приложение ============================
class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        theme.set_scale(self)
        self.title(f"Zeta {__version__}")
        self.geometry(f"{S(1060)}x{S(720)}")
        self.minsize(S(900), S(600))
        self.configure(bg=C["bg"])
        self._icon_and_titlebar()

        self.cfg = load_config()
        self.ui_q: queue.Queue = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.speaker = None
        self._ensure_speaker()
        self.zeta = Assistant(self.cfg, speaker=self.speaker, out=lambda t: self.ui_q.put(("zeta", t)))
        self.zeta.on_notify = lambda text, title: self.ui_q.put(("toast", text, "warn"))
        self.stop_evt, self.dl_cancel = threading.Event(), threading.Event()
        self.downloading, self.mic_on, self.busy = False, False, 0
        self.history: list[str] = []
        self.hist_i = 0
        self.current = "chat"
        self.cards: list[tuple[PluginCard, object]] = []
        self.category = "Все"
        self._pending_row = None
        self.hero = None

        self._style()
        self._build()
        self.toasts = ToastHost(self.stage)
        self._update_badges()
        self.after(40, self._pump)
        self._hotkey()
        if not os.environ.get("ZETA_SELFTEST"):
            self.after(900, self._startup_models)
        for e in self.zeta.errors:
            self.ui_q.put(("sys", f"Плагин не загружен: {e}"))

    # ---------- окно ----------
    def _icon_and_titlebar(self):
        try:
            ico = RES / "assets" / "zeta.ico"
            if ico.exists():
                self.iconbitmap(default=str(ico))
        except tk.TclError:
            pass
        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dwm = ctypes.windll.dwmapi
            for attr, val in ((20, 1), (35, 0x00140D0B), (36, 0x00F6EEEC)):  # тёмная рамка, цвет заголовка и текста (Win 11)
                v = ctypes.c_int(val)
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
        except Exception:  # noqa: BLE001
            pass

    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.layout("Zeta.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        st.configure("Zeta.Vertical.TScrollbar", background=C["card3"], troughcolor=C["bg"], bordercolor=C["bg"],
                     lightcolor=C["card3"], darkcolor=C["card3"], width=S(9), relief="flat")
        st.map("Zeta.Vertical.TScrollbar", background=[("active", C["dim"])])
        st.configure("Zeta.Horizontal.TProgressbar", background=C["accent"], troughcolor=C["card2"], bordercolor=C["side"],
                     lightcolor=C["accent"], darkcolor=C["accent"], thickness=S(6))

    def _ensure_speaker(self):
        if self.speaker is None and self.cfg.get("tts"):
            try:
                from ..speech import Speaker
                self.speaker = Speaker()
                if hasattr(self, "zeta"):
                    self.zeta.speaker = self.speaker
            except Exception as e:  # noqa: BLE001
                self.cfg["tts"] = False
                self.ui_q.put(("sys", f"Озвучка недоступна: {e}"))

    def _hotkey(self):
        try:
            import keyboard
            keyboard.add_hotkey(HOTKEY, lambda: self.after(0, self.toggle_mic))  # окно не трогаем: микрофон из любого приложения
        except Exception:  # noqa: BLE001
            pass

    # ---------- каркас ----------
    def _build(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.side = Sidebar(self, [("chat", "Чат", "chat"), ("plugins", "Плагины", "plugins"), ("settings", "Настройки", "settings")],
                            self._show)
        self.side.grid(row=0, column=0, sticky="ns", rowspan=2)
        self.stage = tk.Frame(self, bg=C["bg"])
        self.stage.grid(row=0, column=1, sticky="nsew")
        bar = tk.Frame(self, bg=C["side"])
        bar.grid(row=1, column=1, sticky="ew")
        self.status = tk.Label(bar, text="Готова", bg=C["side"], fg=C["muted"], font=F(9), anchor="w", padx=S(18), pady=S(5))
        self.status.pack(side="left", fill="x", expand=True)
        self.cancel_lbl = tk.Label(bar, text="Отмена", bg=C["side"], fg=C["rec"], font=F(9, "bold"), cursor="hand2", padx=S(10))
        self.cancel_lbl.bind("<Button-1>", lambda e: self.dl_cancel.set())
        self.pbar = ttk.Progressbar(bar, style="Zeta.Horizontal.TProgressbar", length=S(220), mode="determinate", maximum=100)
        self.pages = {}
        for key, builder in (("chat", self._page_chat), ("plugins", self._page_plugins), ("settings", self._page_settings)):
            f = tk.Frame(self.stage, bg=C["bg"])
            builder(f)
            self.pages[key] = f
        self.pages["chat"].place(x=0, y=0, relwidth=1, relheight=1)
        self.after(100, self._build_hero)

    def _show(self, key):
        if key == self.current:
            return
        old, new = self.pages[self.current], self.pages[key]
        self.current = key
        self.side.select(key)
        if key == "plugins":
            self._refresh_plugins()
        new.place(x=S(40), y=0, relwidth=1, relheight=1)
        new.lift()
        for t in self.toasts.active:
            tk.Misc.lift(t)
        animate(new, 260, lambda t: (new.place_configure(x=int(S(40) * (1 - t))), old.place_configure(x=-int(S(24) * t))),
                key="page", done=lambda: (old.place_forget(), old.place_configure(x=0)))

    def toast(self, text, kind="info"):
        self.toasts.show(text, kind)

    # ============================ ЧАТ ============================
    def _page_chat(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        head = tk.Frame(f, bg=C["bg"])
        head.grid(row=0, column=0, sticky="ew", padx=S(30), pady=(S(24), S(6)))
        tk.Label(head, text="Чат", bg=C["bg"], fg=C["text"], font=F(20, "bold")).pack(side="left")
        self.sem_badge = tk.Label(head, text="", bg=C["card"], fg=C["muted"], font=F(9), padx=S(12), pady=S(5))
        self.sem_badge.pack(side="right")
        self.chat = ChatView(f, on_copy=self._copy)
        self.chat.grid(row=1, column=0, sticky="nsew", padx=(S(22), S(14)))

        bar = tk.Frame(f, bg=C["bg"])
        bar.grid(row=2, column=0, sticky="ew", padx=S(26), pady=(S(8), S(20)))
        bar.columnconfigure(0, weight=1)
        self.box = tk.Frame(bar, bg=C["card"], highlightthickness=1, highlightbackground=C["line"], height=S(54))
        self.box.grid(row=0, column=0, sticky="ew")
        self.box.pack_propagate(False)
        self.box.grid_propagate(False)
        self.entry = tk.Entry(self.box, bg=C["card"], fg=C["muted"], insertbackground=C["text"], bd=0, font=F(12), highlightthickness=0)
        self.entry.place(x=S(18), rely=0.5, anchor="w", relwidth=1, width=-S(36))
        self.placeholder = "Напиши команду или нажми на микрофон…"
        self._ph_on = False
        self._set_placeholder()
        self.entry.bind("<FocusIn>", lambda e: (self._clear_placeholder(), self._border(C["accent"])))
        self.entry.bind("<FocusOut>", lambda e: (self._set_placeholder(), self._border(C["rec"] if self.mic_on else C["line"])))
        self.entry.bind("<Return>", lambda e: self._on_enter())
        self.entry.bind("<Up>", lambda e: self._hist(-1))
        self.entry.bind("<Down>", lambda e: self._hist(1))
        self.wave = Waveform(self.box, C["card"])
        IconButton(bar, self._on_enter).grid(row=0, column=1, padx=(S(12), 0))
        self.mic = MicButton(bar, self.toggle_mic)
        self.mic.grid(row=0, column=2, padx=(S(2), 0))
        self._border_col = C["line"]

    def _border(self, col):
        start = self._border_col
        self._border_col = col
        animate(self.box, 200, lambda t: self.box.configure(highlightbackground=lerp(start, col, t)), key="border")

    def _set_placeholder(self):
        if not self.entry.get():
            self._ph_on = True
            self.entry.configure(fg=C["dim"])
            self.entry.insert(0, self.placeholder)

    def _clear_placeholder(self):
        if self._ph_on:
            self._ph_on = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=C["text"])

    def _build_hero(self):
        if self.chat.count or self.hero is not None:
            return
        f = self.pages["chat"]
        self.hero = hero = tk.Frame(f, bg=C["bg"])
        hero.place(relx=0.5, rely=0.42, anchor="center")
        size = S(96)
        logo = tk.Canvas(hero, width=size + S(60), height=size + S(60), bg=C["bg"], highlightthickness=0)
        logo.pack()
        cx = cy = (size + S(60)) / 2

        def draw(scale, phase):
            logo.delete("all")
            for k in range(3):  # «дыхание»: расходящиеся кольца
                ph = (phase + k / 3) % 1.0
                r = size * 0.5 + ph * S(30)
                logo.create_oval(cx - r, cy - r, cx + r, cy + r, outline=lerp(C["accent"], C["bg"], min(1, ph * 1.15)), width=S(2))
            draw_logo(logo, cx, cy, size * scale, C["bg"])
        draw(0.01, 0)
        self._hero_phase = 0.0
        animate(logo, 650, lambda t: draw(max(0.01, t), 0), ease=theme.ease_out_back, key="logo")

        def breathe():
            if self.hero is None or not logo.winfo_exists():
                return False
            self._hero_phase += 0.012
            draw(1, self._hero_phase)
        self.after(700, lambda: loop(logo, 40, breathe))
        title = tk.Label(hero, text="Привет, я Zeta", bg=C["bg"], fg=C["bg"], font=F(24, "bold"))
        title.pack(pady=(S(6), 0))
        sub = tk.Label(hero, text="Офлайн-ассистент для твоего компьютера.\nНапиши команду или скажи её вслух.", bg=C["bg"],
                       fg=C["bg"], font=F(11), justify="center")
        sub.pack(pady=(S(6), S(18)))
        animate(title, 500, lambda t: title.configure(fg=lerp(C["bg"], C["text"], t)), key="f1")
        self.after(150, lambda: animate(sub, 500, lambda t: sub.configure(fg=lerp(C["bg"], C["muted"], t)), key="f2"))
        chips = tk.Frame(hero, bg=C["bg"])
        chips.pack()
        for col in range(3):
            chips.columnconfigure(col, uniform="chip")
        for i, text in enumerate(SUGGESTIONS):
            b = HoverButton(chips, text, lambda s=text: self.submit(s), h=34, style="chip", size=9, weight="normal")
            b.grid(row=i // 3, column=i % 3, padx=S(4), pady=S(4), sticky="ew")
            b._alpha = 0.0
            b._draw()
            self.after(350 + i * 70, b.fade_in)

    def _hide_hero(self):
        hero, self.hero = self.hero, None
        if hero is None:
            return
        animate(hero, 200, lambda t: hero.place_configure(rely=0.42 - 0.06 * t), done=hero.destroy, key="hero")

    def _copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.toast("Скопировано в буфер обмена", "ok")

    def _on_enter(self):
        if self._ph_on:
            return
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            self.history.append(text)
            self.hist_i = len(self.history)
            self.submit(text)

    def _hist(self, d):
        if not self.history or self._ph_on:
            return
        self.hist_i = max(0, min(len(self.history), self.hist_i + d))
        self.entry.delete(0, "end")
        if self.hist_i < len(self.history):
            self.entry.insert(0, self.history[self.hist_i])

    # ---------- выполнение ----------
    def submit(self, text):
        self.ui_q.put(("user", text))
        self.pool.submit(self._run, text)

    def _run(self, text):
        try:
            self.zeta.handle(text)
            self.ui_q.put(("lat", self.zeta.last_latency_ms))
        except Exception as e:  # noqa: BLE001
            self.ui_q.put(("sys", f"Ошибка: {e}"))
        finally:
            self.ui_q.put(("done",))

    def _maybe_typing(self):
        if self.busy > 0:
            self.chat.set_typing(True)

    def _on_zeta(self, text):
        if self._pending_row is not None:
            try:
                self._pending_row.destroy()
            except tk.TclError:
                pass
            self._pending_row = None
        if text.startswith("≈"):
            self.chat.add("note", text)
            return
        self.chat.add("zeta", text)
        if self.zeta.pending:
            self._pending_row = self.chat.add_actions([("Да", lambda: self.submit("да"), "primary"),
                                                      ("Нет", lambda: self.submit("нет"), "ghost")])

    def _pump(self):
        try:
            while True:
                kind, *a = self.ui_q.get_nowait()
                if kind == "zeta":
                    self._on_zeta(a[0])
                elif kind == "user":
                    self._hide_hero()
                    self.chat.add("user", a[0])
                    self.busy += 1
                    self.after(220, self._maybe_typing)
                elif kind == "done":
                    self.busy = max(0, self.busy - 1)
                    if self.busy == 0:
                        self.chat.set_typing(False)
                elif kind == "sys":
                    self._hide_hero()
                    self.chat.add("sys", a[0])
                elif kind == "toast":
                    self.toast(*a)
                elif kind == "partial":
                    self.wave.set_text(a[0])
                elif kind == "level":
                    self.mic.level = a[0]
                    self.wave.push(a[0])
                elif kind == "mic":
                    self._on_mic_state(a[0])
                elif kind == "dl":
                    self._on_progress(*a)
                elif kind == "dl_done":
                    self._download_finished(*a)
                elif kind == "lat":
                    self.status.configure(text=f"Команда выполнена за {a[0]:.1f} мс")
                elif kind == "badges":
                    self._update_badges()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.after(30, self._pump)

    def _on_mic_state(self, state):
        was = self.mic_on
        self.mic_on = state != "off"
        self.mic.set_state(state)
        if state == "off":
            self.mic.level = 0
            self.wave.stop()
            self.wave.set_text("")
            self.wave.place_forget()
            self._border(C["line"])
            if was:
                _beep(440)
        else:
            self.wave.place(x=0, y=0, relwidth=1, relheight=1)
            tk.Misc.lift(self.wave)
            self.wave.start("loading" if state == "loading" else "listen")
            self._border(C["rec"])
            if state == "on":
                _beep(880)
        self.status.configure(text={"off": "Микрофон выключен", "loading": "Загрузка модели распознавания…", "on": "Слушаю…"}[state])
        self.side.set_status("mic", {"off": "Микрофон выключен", "loading": "Микрофон: загрузка…", "on": "Микрофон слушает"}[state],
                             {"off": C["dim"], "loading": C["warn"], "on": C["rec"]}[state])

    def _update_badges(self):
        on = self.zeta.semantic is not None and self.cfg.get("semantic", True)
        self.sem_badge.configure(text="●  Смысловой поиск включён" if on else "○  Смысловой поиск выключен",
                                 fg=C["ok"] if on else C["muted"])
        self.side.set_status("sem", "Смысловой поиск: да" if on else "Смысловой поиск: нет", C["ok"] if on else C["dim"])
        if not self.mic_on:
            self.side.set_status("mic", "Микрофон выключен", C["dim"])

    # ---------- голос ----------
    def toggle_mic(self):
        if self.mic_on:
            self.stop_evt.set()
            return
        missing = self._speech_model_missing()
        if missing:
            self._ask_download([missing], then=self.toggle_mic)
            return
        self.stop_evt = threading.Event()
        self.mic_on = True
        self.ui_q.put(("mic", "loading"))
        threading.Thread(target=self._voice_worker, args=(self.stop_evt,), daemon=True).start()

    def _voice_worker(self, stop):
        q = self.ui_q
        try:
            from ..speech import make_listener
            listener = make_listener(self.cfg)
            q.put(("mic", "on"))
            for kind, text in listener.listen(stop):
                if self.speaker and self.speaker.speaking.is_set():
                    continue  # не слушаем собственный голос
                if kind == "level":
                    q.put(("level", text))
                    continue
                if kind == "partial":
                    q.put(("partial", text))
                    continue
                q.put(("partial", ""))
                if self.cfg.get("wake_required") and not strip_wake_word(normalize(text))[1]:
                    q.put(("toast", f"Нет слова «зета»: {text}", "info"))
                    continue
                q.put(("user", "🎤 " + text))
                self._run(text)
        except Exception as e:  # noqa: BLE001
            q.put(("sys", f"Голос недоступен: {e}"))
        finally:
            q.put(("partial", ""))
            q.put(("mic", "off"))

    # ---------- модели ----------
    def _speech_model_missing(self):
        if self.cfg.get("speech_backend", "gigaam") == "gigaam":
            return next((m for m in models.ASR_MODELS if not models.installed(m)), None)
        if self.cfg.get("speech_backend") == "whisper":
            mid = f"whisper-{self.cfg.get('whisper_model', 'base')}"
            return None if models.installed(mid) else mid
        path = ROOT / self.cfg["vosk_model"]
        if path.exists() or path.resolve() != models.path("vosk-ru").resolve():
            return None
        return "vosk-ru"

    def _startup_models(self):
        need = []
        if self.cfg.get("semantic", True) and not models.installed("e5-small"):
            need.append("e5-small")
        sp = self._speech_model_missing()
        if sp:
            need.append(sp)
        ask = [m for m in need if m not in set(self.cfg.get("skip_download", []))]
        if ask:
            self._ask_download(ask, remember_no=True)
        self._load_semantic()

    def _ask_download(self, ids, then=None, remember_no=False):
        if self.downloading:
            self.toast("Загрузка уже идёт, дождись окончания", "warn")
            return
        total = sum(models.MODELS[i].size_mb for i in ids)
        lines = "\n".join(f"  •  {models.MODELS[i].title} — {models.fmt_size(models.MODELS[i].size_mb)}" for i in ids)
        ok = messagebox.askyesno(
            "Zeta — нужны модели",
            f"Для работы не хватает моделей:\n\n{lines}\n\nВсего около {total} МБ. Скачать сейчас?\n\n"
            "Скачивание идёт из интернета (alphacephei.com / huggingface.co), дальше всё работает офлайн.", parent=self)
        if not ok:
            if remember_no:
                self.cfg["skip_download"] = sorted(set(self.cfg.get("skip_download", [])) | set(ids))
                save_config(self.cfg)
            self.toast("Модели не скачаны. Позже: Настройки → Модели", "info")
            return
        self.downloading = True
        self.dl_cancel = threading.Event()
        threading.Thread(target=self._download_worker, args=(ids, then), daemon=True).start()

    def _download_worker(self, ids, then):
        err = None
        for i in ids:
            try:
                models.download(i, lambda d, t, i=i: self.ui_q.put(("dl", models.MODELS[i].title, d, t)), self.dl_cancel)
            except models.Cancelled:
                err = "загрузка отменена"
                break
            except Exception as e:  # noqa: BLE001
                err = f"{models.MODELS[i].title}: {e}"
                break
        self.ui_q.put(("dl_done", ids, err, then))

    def _on_progress(self, title, done, total):
        if not self.pbar.winfo_ismapped():
            self.cancel_lbl.pack(side="right")
            self.pbar.pack(side="right", padx=S(10), pady=S(4))
        if total:
            self.pbar.stop()
            self.pbar.configure(mode="determinate", value=done * 100 / total)
            self.status.configure(text=f"Скачиваю: {title} — {done / 1e6:.0f} из {total / 1e6:.0f} МБ")
        else:
            self.pbar.configure(mode="indeterminate")
            self.pbar.start(15)
            self.status.configure(text=f"Скачиваю: {title}…")

    def _download_finished(self, ids, err, then):
        self.downloading = False
        self.pbar.stop()
        self.pbar.pack_forget()
        self.cancel_lbl.pack_forget()
        self.status.configure(text="Готова")
        if err:
            self.toast(f"Ошибка загрузки: {err}", "err")
        else:
            self.toast("Модели скачаны", "ok")
            self.cfg["skip_download"] = [m for m in self.cfg.get("skip_download", []) if m not in ids]
            save_config(self.cfg)
        self._refresh_models()
        if "e5-small" in ids and models.installed("e5-small"):
            self._load_semantic()
        if then and not err:
            self.after(100, then)

    def _load_semantic(self):
        if not self.cfg.get("semantic", True) or self.zeta.semantic is not None or not models.installed("e5-small"):
            return

        def work():
            try:
                from ..semantic import try_enable
                self.ui_q.put(("toast", "Загружаю модель смыслового поиска…", "info"))
                if try_enable(self.zeta):
                    self.ui_q.put(("toast", "Смысловой поиск включён: понимаю перефразировки", "ok"))
                    self.ui_q.put(("badges",))
            except Exception as e:  # noqa: BLE001
                self.ui_q.put(("toast", f"Смысловой поиск недоступен: {e}", "err"))
        threading.Thread(target=work, daemon=True).start()

    # ============================ ПЛАГИНЫ ============================
    def _page_plugins(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        head = tk.Frame(f, bg=C["bg"])
        head.grid(row=0, column=0, sticky="ew", padx=S(30), pady=(S(24), S(2)))
        tk.Label(head, text="Плагины", bg=C["bg"], fg=C["text"], font=F(20, "bold")).pack(side="left")
        for text, cmd, style in (("Перезагрузить", self._reload, "ghost"), ("Папка", self._open_plugins_dir, "ghost"),
                                 ("＋  Новый плагин", self._new_plugin, "primary")):
            HoverButton(head, text, cmd, h=34, style=style, size=9).pack(side="right", padx=(S(8), 0))
        self.plug_sub = tk.Label(f, text="", bg=C["bg"], fg=C["muted"], font=F(10), anchor="w")
        self.plug_sub.grid(row=1, column=0, sticky="w", padx=S(30), pady=(0, S(8)))

        body = tk.Frame(f, bg=C["bg"])
        body.grid(row=2, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        flt = tk.Frame(body, bg=C["bg"])
        flt.grid(row=0, column=0, sticky="ew", padx=S(30), pady=(0, S(10)))
        sbox = tk.Frame(flt, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        sbox.pack(side="left")
        self.q_var = tk.StringVar()
        tk.Label(sbox, text="🔎", bg=C["card"], fg=C["muted"], font=(EMOJI, 10)).pack(side="left", padx=(S(10), 0))
        ent = tk.Entry(sbox, textvariable=self.q_var, bg=C["card"], fg=C["text"], insertbackground=C["text"], bd=0, width=22,
                       font=F(10), highlightthickness=0)
        ent.pack(side="left", padx=S(8), ipady=S(7))
        ent.bind("<FocusIn>", lambda e: sbox.configure(highlightbackground=C["accent"]))
        ent.bind("<FocusOut>", lambda e: sbox.configure(highlightbackground=C["line"]))
        self.q_var.trace_add("write", lambda *_: self._apply_filter())
        self.chip_frame = tk.Frame(body, bg=C["bg"])
        self.chip_frame.grid(row=1, column=0, sticky="w", padx=S(30), pady=(0, S(10)))
        self.chips: dict[str, HoverButton] = {}
        self.plug_scroll = ScrollFrame(body, C["bg"])
        self.plug_scroll.grid(row=2, column=0, sticky="nsew", padx=(S(24), S(10)))
        self._refresh_plugins()

    def _refresh_plugins(self):
        for w in self.plug_scroll.inner.winfo_children():
            w.destroy()
        self.cards.clear()
        disabled = set(self.cfg.get("disabled_plugins", []))
        plugins = sorted(self.zeta.all_plugins, key=lambda p: (p.name != "system", p.category, p.name))
        cats = ["Все"] + sorted({p.category for p in plugins})
        for w in self.chip_frame.winfo_children():
            w.destroy()
        self.chips.clear()
        for c in cats:
            b = HoverButton(self.chip_frame, c, lambda c=c: self._set_category(c), h=30, style="chip_on" if c == self.category else "chip",
                            size=9, weight="normal")
            b.pack(side="left", padx=(0, S(6)))
            self.chips[c] = b
        for p in plugins:
            card = PluginCard(self.plug_scroll.inner, p, p.name not in disabled, p.name == "system", self._toggle_plugin)
            self.cards.append((card, p))
        total = sum(len(p.commands) for p in plugins if p.name not in disabled)
        self.plug_sub.configure(text=f"Установлено плагинов: {len(plugins)}  ·  активных команд: {total}  ·  папка пользователя: plugins/")
        self._apply_filter()

    def _set_category(self, cat):
        self.category = cat
        for c, b in self.chips.items():
            b.set_style("chip_on" if c == cat else "chip")
        self._apply_filter()

    def _apply_filter(self):
        q = normalize(self.q_var.get()) if hasattr(self, "q_var") else ""
        shown = 0
        for card, p in self.cards:
            card.pack_forget()
            hay = normalize(" ".join([p.name, p.description, p.category] + [x.raw for c in p.commands for x in c.patterns]))
            if (self.category == "Все" or p.category == self.category) and (not q or q in hay):
                card.pack(fill="x", padx=(S(6), S(10)), pady=(0, S(10)))
                shown += 1
        if not shown and hasattr(self, "plug_scroll"):
            pass

    def _toggle_plugin(self, name, enabled):
        dis = set(self.cfg.get("disabled_plugins", []))
        (dis.discard if enabled else dis.add)(name)
        self.cfg["disabled_plugins"] = sorted(dis)
        save_config(self.cfg)
        self.zeta.load_plugins()
        total = sum(len(p.commands) for p in self.zeta.plugins)
        self.plug_sub.configure(text=f"Установлено плагинов: {len(self.zeta.all_plugins)}  ·  активных команд: {total}  ·  папка пользователя: plugins/")
        self.toast(f"Плагин «{next((p.title for p in self.zeta.all_plugins if p.name == name), name)}» {'включён' if enabled else 'выключен'}", "ok" if enabled else "info")

    def _reload(self):
        self.zeta.load_plugins()
        self._refresh_plugins()
        self.toast(f"Плагины перезагружены: {len(self.zeta.all_plugins)}", "ok")
        for e in self.zeta.errors:
            self.ui_q.put(("sys", f"Плагин не загружен: {e}"))

    def _plugins_dir(self):
        d = ROOT / self.cfg["plugins_dir"]
        d.mkdir(exist_ok=True)
        return d

    def _open_plugins_dir(self):
        os.startfile(self._plugins_dir())

    def _new_plugin(self):
        d = self._plugins_dir()
        n = 1
        while (d / f"my_plugin_{n}.py").exists():
            n += 1
        path = d / f"my_plugin_{n}.py"
        path.write_text(TEMPLATE.format(name=f"my_plugin_{n}"), encoding="utf-8")
        subprocess.Popen(["notepad.exe", str(path)])
        self.toast(f"Создан {path.name}. Отредактируй и нажми «Перезагрузить»", "ok")

    # ============================ НАСТРОЙКИ ============================
    def _page_settings(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        tk.Label(f, text="Настройки", bg=C["bg"], fg=C["text"], font=F(20, "bold")).grid(row=0, column=0, sticky="w", padx=S(30),
                                                                                       pady=(S(24), S(8)))
        sc = ScrollFrame(f, C["bg"])
        sc.grid(row=1, column=0, sticky="nsew", padx=(S(24), S(10)))
        self.set_inner = sc.inner

        def section(title):
            tk.Label(sc.inner, text=title, bg=C["bg"], fg=C["muted"], font=F(9, "bold"), anchor="w").pack(fill="x", padx=S(8), pady=(S(14), S(6)))
            card = tk.Frame(sc.inner, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
            card.pack(fill="x", padx=(S(6), S(10)))
            return card

        def row(card, title, sub, factory, first=False):
            if not first:
                tk.Frame(card, bg=C["line"], height=1).pack(fill="x", padx=S(18))
            r = tk.Frame(card, bg=C["card"])
            r.pack(fill="x", padx=S(18), pady=S(12))
            left = tk.Frame(r, bg=C["card"])
            left.pack(side="left")
            tk.Label(left, text=title, bg=C["card"], fg=C["text"], font=F(11, "bold"), anchor="w").pack(anchor="w")
            if sub:
                tk.Label(left, text=sub, bg=C["card"], fg=C["muted"], font=F(9), anchor="w", justify="left").pack(anchor="w")
            w = factory(r)
            w.pack(side="right")
            return w

        c = section("ГОЛОС")
        row(c, "Движок распознавания", "GigaAM — точный и быстрый; Vosk и Whisper — запасные",
            lambda p: Segmented(p, ["gigaam", "vosk", "whisper"], self.cfg.get("speech_backend", "gigaam"), lambda v: self._set("speech_backend", v)), True)
        row(c, "Размер модели Whisper", "Больше — точнее и медленнее",
            lambda p: Segmented(p, ["tiny", "base", "small"], self.cfg.get("whisper_model", "base"), lambda v: self._set("whisper_model", v)))
        row(c, "Папка модели Vosk", "Путь относительно папки приложения", self._vosk_path_widget)
        row(c, "Озвучивать ответы", "Голос Windows (SAPI5)",
            lambda p: Switch(p, self.cfg.get("tts", True), lambda v: self._set("tts", v)))
        row(c, "Реагировать только на «зета…»", "В голосовом режиме игнорировать фразы без слова-обращения",
            lambda p: Switch(p, self.cfg.get("wake_required", False), lambda v: self._set("wake_required", v)))

        c = section("ПОНИМАНИЕ")
        row(c, "Смысловой поиск", "Если шаблон не подошёл — искать команду по смыслу (e5-small)",
            lambda p: Switch(p, self.cfg.get("semantic", True), self._set_semantic), True)

        def sens(p):
            fr = tk.Frame(p, bg=C["card"])
            tk.Label(fr, text="мягче", bg=C["card"], fg=C["dim"], font=F(8)).pack(side="left")
            Slider(fr, 0.84, 0.94, self.cfg.get("semantic_threshold", 0.88), command=lambda v: self._set("semantic_threshold", v)).pack(side="left", padx=S(6))
            tk.Label(fr, text="строже", bg=C["card"], fg=C["dim"], font=F(8)).pack(side="left")
            return fr
        row(c, "Строгость смыслового поиска", "Строже — меньше случайных срабатываний, но меньше перефразировок", sens)

        c = section("МОДЕЛИ")
        self.model_rows = {}
        for i, (mid, spec) in enumerate(models.MODELS.items()):
            def make(p, mid=mid):
                fr = tk.Frame(p, bg=C["card"])
                st = tk.Label(fr, text="", bg=C["card"], font=F(9))
                st.pack(side="left", padx=(0, S(12)))
                btn = HoverButton(fr, "Скачать", lambda m=mid: self._ask_download([m]), h=30, style="ghost", size=9)
                btn.pack(side="left")
                self.model_rows[mid] = (st, btn)
                return fr
            row(c, spec.title, f"{spec.size_mb} МБ", make, i == 0)
        self._refresh_models()

        c = section("О ПРОГРАММЕ")

        def about(p):
            fr = tk.Frame(p, bg=C["card"])
            HoverButton(fr, "Папка плагинов", self._open_plugins_dir, h=30, style="ghost", size=9).pack(side="left", padx=(0, S(8)))
            HoverButton(fr, "Папка данных", lambda: os.startfile(ROOT), h=30, style="ghost", size=9).pack(side="left")
            return fr
        row(c, f"Zeta {__version__}", f"Горячая клавиша {HOTKEY.title()} — включить/выключить микрофон из любого окна", about, True)
        tk.Frame(sc.inner, bg=C["bg"], height=S(20)).pack()

    def _vosk_path_widget(self, p):
        fr = tk.Frame(p, bg=C["card"])
        self.v_vosk = tk.StringVar(value=self.cfg.get("vosk_model", ""))
        e = tk.Entry(fr, textvariable=self.v_vosk, bg=C["card2"], fg=C["text"], insertbackground=C["text"], bd=0, width=30, font=F(10),
                     highlightthickness=0)
        e.pack(side="left", ipady=S(6), padx=(0, S(8)))
        e.bind("<FocusOut>", lambda ev: self._set("vosk_model", self.v_vosk.get(), quiet=True))
        HoverButton(fr, "Обзор", self._browse_model, h=30, style="ghost", size=9).pack(side="left")
        return fr

    def _browse_model(self):
        d = filedialog.askdirectory(title="Папка модели Vosk", initialdir=str(ROOT))
        if d:
            try:
                d = os.path.relpath(d, ROOT) if os.path.splitdrive(d)[0] == os.path.splitdrive(str(ROOT))[0] else d
            except ValueError:
                pass
            self.v_vosk.set(d)
            self._set("vosk_model", d)

    def _set(self, key, value, quiet=False):
        self.cfg[key] = value
        save_config(self.cfg)
        if key == "tts":
            self._ensure_speaker()
        if not quiet:
            self.toast("Сохранено", "ok")
        if self.mic_on and key in ("speech_backend", "whisper_model", "vosk_model"):
            self.toast("Перезапусти микрофон, чтобы применить", "info")

    def _set_semantic(self, v):
        self._set("semantic", v)
        if v:
            self._load_semantic()
        self._update_badges()

    def _refresh_models(self):
        for mid, (st, btn) in self.model_rows.items():
            if models.installed(mid):
                st.configure(text="✓ установлена", fg=C["ok"])
                btn.pack_forget()
            else:
                st.configure(text="не скачана", fg=C["muted"])
                btn.pack(side="left")


# ============================ самопроверка (разработка) ============================
def _selftest(app: App, out_dir: str) -> None:
    """ZETA_SELFTEST=<папка>: прогоняет сценарий и сохраняет скриншоты всех экранов."""
    from PIL import ImageGrab

    def shot(name):
        app.update()
        x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(out_dir, name))

    def after(ms, fn):
        app.after(ms, fn)

    def s1():
        shot("1_hero.png")
        for t in ("который час", "посчитай 12 умножить на 3", "заряд батареи", "абракадабра", "очисти список дел"):
            app.submit(t)
        after(1600, s2)

    def s2():
        app.toast("Таймер на 5 минут сработал!", "warn")
        app.mic.set_state("on")
        app._on_mic_state("on")
        app.wave.set_text("открой блокнот и запиши")
        n = [0]

        def feed():
            n[0] += 1
            lv = abs(math.sin(n[0] * 0.5)) * (0.4 + 0.5 * abs(math.sin(n[0] * 0.13)))
            app.mic.level = lv
            app.wave.push(lv)
            return n[0] < 80
        loop(app, 40, feed)
        after(1900, lambda: (shot("2_chat.png"), s3()))

    def s3():
        app._on_mic_state("off")
        app._show("plugins")
        after(700, lambda: (app.cards[1][0].toggle(), after(500, lambda: (shot("3_plugins.png"), s4()))))

    def s4():
        app._show("settings")
        after(700, lambda: (app.toast("Сохранено", "ok"), after(500, lambda: (shot("4_settings.png"), app.destroy()))))

    after(2200, s1)


def run_gui() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    app = App()
    out = os.environ.get("ZETA_SELFTEST")
    if out:
        os.makedirs(out, exist_ok=True)
        app.cfg["tts"] = False
        app.cfg["semantic"] = False
        _selftest(app, out)
    app.mainloop()
