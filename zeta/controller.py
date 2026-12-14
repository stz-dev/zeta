"""Controller — вся логика приложения без привязки к конкретному интерфейсу.

Интерфейс (веб-окно) вызывает методы и получает события через `emit(kind, **data)`.
События: user, zeta, note, sys, toast, typing, level, partial, mic, speaking, tts_level, dl, dl_done, ask_download,
settings, context, badges, name.
"""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from . import __version__, apps as appmod, declarative, models
from .asr import MIN_HOLD, clean_transcript
from .core import ROOT, Assistant, load_config, save_config
from .parser import CommandRouter, normalize, strip_wake_word
from .speechtext import set_pronunciations
from .tts import VOICES, make_speaker, natural_available

HOTKEY = "ctrl+alt+z"
PTT_KEYS = {  # значение настройки -> имена клавиш, как их сообщает библиотека keyboard
    "right ctrl": ("right ctrl",), "right alt": ("right alt", "alt gr"), "right shift": ("right shift",),
    "f8": ("f8",), "f9": ("f9",), "scroll lock": ("scroll lock",), "off": (),
}
PTT_MAX_SECONDS = 30.0
PTT_TAIL = 0.15          # сколько дописываем после отпускания: клавишу часто отпускают чуть раньше конца слова
ACCENTS = ("violet", "ocean", "sunset", "emerald", "custom")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _colors(v) -> list[str]:
    cols = [str(x).strip() for x in (v if isinstance(v, list) else [])][:3]
    if len(cols) != 3 or not all(HEX.match(c) for c in cols):
        raise ValueError("нужны три цвета в формате #rrggbb")
    return [c.lower() for c in cols]


def _pron(v) -> dict[str, str]:
    if isinstance(v, str):
        pairs = [ln.split("=", 1) for ln in v.splitlines() if "=" in ln]
    elif isinstance(v, dict):
        pairs = list(v.items())
    else:
        raise ValueError("нужен словарь или строки «слово = как произносить»")
    out = {}
    for k, val in pairs:
        k, val = str(k).strip()[:40], str(val).strip()[:80]
        if k and val:
            out[k] = val
    return dict(list(out.items())[:100])


def _choice(*opts):
    return lambda v: v if v in opts else opts[0]
SETTINGS = {  # ключ -> валидатор/приведение типа
    "tts": bool, "wake_required": bool, "semantic": bool, "context": bool, "autostart": bool, "memory": bool, "multi": bool,
    "pronunciations": _pron,
    "tts_mode": _choice("replies", "off", "voice", "all"),
    "tts_engine": _choice("natural", "system"),
    "tts_voice": lambda v: v if v in VOICES else "irina",
    "tts_speed": lambda v: round(min(1.4, max(0.7, float(v))), 2),
    "theme": _choice("dark", "light", "auto"),
    "effects": _choice("full", "lite"),
    "accent_colors": _colors,
    "semantic_threshold": lambda v: min(0.96, max(0.8, float(v))),
    "speech_backend": lambda v: v if v in ("gigaam", "vosk", "whisper") else "gigaam",
    "ptt_key": lambda v: v if v in PTT_KEYS else "right ctrl",
    "mic_warm": bool,
    "mic_device": lambda v: str(v)[:200],
    "mic_filter": _choice("none", "highpass", "normalize"),
    "whisper_model": lambda v: v if v in ("tiny", "base", "small") else "base",
    "vosk_model": lambda v: str(v)[:260],
    "assistant_name": lambda v: (str(v).strip()[:24] or "Zeta"),
    "assistant_aliases": lambda v: [str(x).strip()[:24] for x in (v if isinstance(v, list) else str(v).split(",")) if str(x).strip()][:8],
    "accent": lambda v: v if v in ACCENTS else "violet",
}
TEMPLATE = '''from zeta.api import Plugin

plugin = Plugin("{name}", "Описание плагина", icon="🧩", category="Прочее", author="Я", title="Мой плагин")


@plugin.command("скажи привет {{name}}", "say hello to {{name}}", description="Пример команды со слотом")
def hello(ctx, name):
    return f"Привет, {{name}}! Меня зовут {{ctx.name}}."


# examples — перефразировки для смыслового поиска (только для команд без слотов):
@plugin.command("подбодри меня", examples=["поддержи меня", "скажи что-нибудь хорошее", "мне грустно"])
def cheer(ctx):
    n = ctx.store.get("count", 0) + 1        # ctx.store — файл-хранилище плагина
    ctx.store.set("count", n)
    return f"У тебя всё получится! (это уже {{n}}-й раз)"


# Контекст диалога: ctx.last — прошлая команда, ctx.history — все; «повтори» и «а для …» работают автоматически.
# Для опасных действий спрашивай подтверждение:
@plugin.command("сделай что-то опасное")
def danger(ctx):
    return ctx.confirm("Точно сделать?", lambda: "Сделано")
'''


class Controller:
    def __init__(self, emit: Callable[..., None] | None = None, *, tts: bool = True, hotkey: bool = True) -> None:
        self._emit = emit or (lambda kind, **d: None)
        self.cfg = load_config()
        self._saved_tts = self.cfg.get("tts", True)   # флаг запуска --no-tts не должен попадать в config.json
        self._no_tts = not tts
        if self._no_tts:
            self.cfg["tts"] = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.speaker = None
        self.chat: list[dict] = []          # журнал чата — чтобы окно восстанавливалось после перезагрузки страницы
        self.mic = "off"
        self.busy = 0
        self.downloading = False
        self.dl_cancel = threading.Event()
        self.stop_evt = threading.Event()
        self._startup_done = False
        self._plugins_sig: tuple = ()
        self.engine = None                   # модели распознавания (asr.Engine), грузятся в фоне
        self.microphone = None
        self._engine_loading = False
        self._ptt = None                     # текущая фраза «пока держат клавишу»
        self._ptt_lock = threading.RLock()
        self._ptt_held = False
        self.zeta_ready = False
        self.speaking = False
        self._last_level = 0.0
        set_pronunciations(self.cfg.get("pronunciations", {}))
        self.zeta = Assistant(self.cfg, speaker=None, out=self._on_say)
        self.zeta.memory.on_change = lambda: self.emit("memory", **self.memory_info())
        self._ensure_speaker()
        self.zeta.on_notify = lambda text, title: self.emit("toast", text=text, level="warn", title=title, notify=True)
        self.zeta.on_turn = lambda turn: self.emit("context", **self.context_info())
        self.zeta_ready = True
        for e in self.zeta.errors:
            self.emit("sys", text=f"Плагин не загружен: {e}")
        if hotkey:
            self._hotkey()

    def _save(self) -> None:
        save_config({**self.cfg, "tts": self._saved_tts} if self._no_tts else self.cfg)

    # ---------- события ----------
    def emit(self, kind: str, **data) -> None:
        if kind in ("user", "zeta", "note", "sys"):
            data.setdefault("ts", time.time())
            self.chat.append({"kind": kind, **data})
            del self.chat[:-300]
        self._emit(kind, **data)
        # режим «озвучивать всё»: системные сообщения и всплывашки тоже произносим (ответы и заметки — в Assistant.say)
        if kind in ("sys", "toast") and self.zeta_ready and self.zeta.tts_mode == "all" and not data.get("notify"):
            text = data.get("text", "")
            if text and text not in ("Сохранено", "Скопировано") and self.speaker:
                self.speaker.say(text)

    def _on_say(self, text: str) -> None:
        kind = "note" if text.startswith("≈") else "zeta"
        extra = {"speech": self.zeta.last_speech} if self.zeta.last_speech and kind == "zeta" else {}
        self.emit(kind, text=text, pending=bool(self.zeta.pending) and kind == "zeta", **extra)

    # ---------- состояние ----------
    def state(self) -> dict:
        c = self.cfg
        return {
            "version": __version__, "hotkey": HOTKEY, "name": self.zeta.name, "mic": self.mic,
            "semantic": self.zeta.semantic is not None and bool(c.get("semantic", True)),
            "downloading": self.downloading, "accents": list(ACCENTS),
            "settings": {k: c.get(k) for k in SETTINGS},
            "plugins": self.plugins_info(), "models": self.models_info(),
            "chat": self.chat, "context": self.context_info(), "tts": self.tts_info(),
            "autostart": self.autostart_enabled(), "memory": self.memory_info(), "apps": self.apps_info(),
            "voice": {"ready": self.engine is not None, "ptt_keys": list(PTT_KEYS), "mics": self.mics_info()},
            "plugin_errors": list(self.zeta.errors), "actions": declarative.ACTION_LABELS,
        }

    def memory_info(self) -> dict:
        return {"enabled": self.zeta.memory_on, **self.zeta.memory.info()}

    # ---------- память ----------
    def memory_set_profile(self, key: str, value: str) -> None:
        self.zeta.memory.set(key, value)

    def memory_add(self, text: str, kind: str = "fact") -> None:
        self.zeta.memory.add(text, kind)

    def memory_delete(self, fact_id: str) -> None:
        self.zeta.memory.delete(fact_id)

    def memory_clear(self) -> None:
        self.zeta.memory.clear()
        self.emit("toast", text="Память очищена", level="ok")

    def tts_info(self) -> dict:
        try:
            import sherpa_onnx  # noqa: F401
            have_pkg = True
        except ImportError:
            have_pkg = False
        return {"engine": getattr(self.speaker, "kind", "none"), "speaking": self.speaking, "package": have_pkg,
                "voices": [{"id": v, "title": t, "installed": natural_available(v)} for v, t in VOICES.items()]}

    def plugins_info(self) -> list[dict]:
        disabled = set(self.cfg.get("disabled_plugins", []))
        out = []
        for p in sorted(self.zeta.all_plugins, key=lambda p: (p.name != "system", p.category, p.title)):
            out.append({
                "name": p.name, "title": p.title, "description": p.description, "icon": p.icon, "category": p.category,
                "author": p.author, "version": p.version, "enabled": p.name not in disabled, "locked": p.name == "system",
                "kind": p.kind, "builtin": p.builtin, "file": p.source_file.name if p.source_file else "",
                "settings": self._plugin_fields(p),
                "commands": [{"phrases": [x.raw for x in c.patterns], "description": c.description, "examples": len(c.examples),
                              "meta": c.meta} for c in p.commands],
            })
        return out

    def _plugin_fields(self, p) -> list[dict]:
        """Поля настроек плагина для интерфейса. Секреты (ключи API) в браузер не отдаются — только признак «задан»."""
        if not p.settings:
            return []
        ctx = self.zeta.plugin_context(p.name)
        out = []
        for s in p.settings:
            value = ctx.setting(s["key"])
            secret = s.get("type") == "secret"
            out.append({"key": s["key"], "title": s.get("title", s["key"]), "help": s.get("help", ""), "type": s.get("type", "text"),
                        "value": "" if secret else value, "filled": bool(value)})
        return out

    def plugin_settings(self, name: str, values: dict) -> None:
        """Сохранить настройки плагина в data/<плагин>.json. Пустой секрет — «не менять», null — удалить."""
        p = self._find_plugin(name)
        if p is None or not p.settings:
            raise ValueError("у плагина нет настроек")
        store = self.zeta.plugin_context(name).store
        saved = dict(store.get("settings", {}))
        for s in p.settings:
            key = s["key"]
            if key not in values:
                continue
            value = values[key]
            if value is None:
                saved.pop(key, None)
            elif s.get("type") == "bool":
                saved[key] = bool(value)
            else:
                value = str(value).strip()[:500]
                if value or s.get("type") != "secret":
                    saved[key] = value
        store.set("settings", saved)
        self.emit("toast", text=f"Настройки «{p.title}» сохранены", level="ok")
        self.emit("plugins", plugins=self.plugins_info())

    def models_info(self) -> list[dict]:
        return [{"id": i, "title": m.title, "size_mb": m.size_mb, "installed": models.installed(i)} for i, m in models.MODELS.items()]

    def context_info(self) -> dict:
        items = [t for t in self.zeta.history if t.cmd][-5:]
        return {"enabled": self.zeta.context_on, "items": [t.text for t in reversed(items)],
                "can_repeat": bool(items), "slots": bool(items and items[-1].cmd.has_slots)}

    # ---------- чат ----------
    def submit(self, text: str, *, voice: bool = False, asr_ms: int | None = None) -> None:
        text = text.strip()[:500]
        if not text:
            return
        self.busy += 1
        self.stop_speaking()                      # новая команда перебивает старую озвучку
        self.emit("user", text=("🎤 " if voice else "") + text, **({"asr_ms": asr_ms} if asr_ms is not None else {}))
        self.pool.submit(self._run, text, voice)

    def _run(self, text: str, voice: bool = False) -> None:
        threading.Timer(0.22, lambda: self.busy > 0 and self.emit("typing", on=True)).start()
        try:
            self.zeta.voice_turn = voice
            self.zeta.handle(text)
            self.emit("lat", ms=round(self.zeta.last_latency_ms, 1))
        except Exception as e:  # noqa: BLE001
            self.emit("sys", text=f"Ошибка: {e}")
        finally:
            self.busy = max(0, self.busy - 1)
            self.emit("done", busy=self.busy)

    def clear_chat(self) -> None:
        self.chat.clear()
        self.emit("cleared")

    def clear_context(self) -> None:
        self.zeta.clear_context()
        self.emit("toast", text="Контекст очищен", level="ok")

    # ---------- настройки ----------
    def set_setting(self, key: str, value) -> dict:
        if key not in SETTINGS:
            raise ValueError(f"неизвестная настройка: {key}")
        v = SETTINGS[key](value)
        self.cfg[key] = v
        if key == "tts_mode":
            self.cfg["tts"] = v != "off"
            self._no_tts, self._saved_tts = False, self.cfg["tts"]   # явный выбор важнее флага --no-tts
        if key == "tts":
            self._no_tts, self._saved_tts = False, v
        if key == "accent_colors":
            self.cfg["accent"] = "custom"
        self._save()
        if key in ("tts", "tts_mode"):
            self._ensure_speaker()
        elif key == "tts_speed" and self.speaker:
            self.speaker.set_speed(v)
        elif key in ("tts_engine", "tts_voice"):
            self._rebuild_speaker(ask=True)
        elif key == "autostart":
            self.set_autostart(v)
        elif key == "pronunciations":
            set_pronunciations(v)
        elif key == "memory":
            self.emit("memory", **self.memory_info())
        elif key in ("assistant_name", "assistant_aliases"):
            self.zeta.apply_name()
            self.emit("name", name=self.zeta.name)
        elif key == "semantic" and v:
            self.load_semantic()
        elif key == "context" and not v:
            self.zeta.clear_context()
        elif key == "mic_device":
            if self.microphone is not None and self.mic == "off":
                self.microphone.stop()
                self.microphone = None                    # откроется заново уже с новым устройством
            elif self.mic != "off":
                self.emit("toast", text="Перезапусти микрофон, чтобы применить", level="info")
        elif key == "mic_filter":
            self._apply_mic_filter()
        self.emit("settings", key=key, value=v)
        self.emit("badges", semantic=self.zeta.semantic is not None and bool(self.cfg.get("semantic", True)))
        if key in ("speech_backend", "mic_warm", "ptt_key", "mic_device"):
            self.prepare_voice()
        if self.mic != "off" and key in ("speech_backend", "whisper_model", "vosk_model"):
            self.emit("toast", text="Перезапусти микрофон, чтобы применить", level="info")
        return {"key": key, "value": v}

    # ---------- озвучка ----------
    def _on_speaking(self, on: bool) -> None:
        self.speaking = on
        self.emit("speaking", on=on)

    def _on_tts_level(self, v: float) -> None:
        if abs(v - self._last_level) > 0.02 or v == 0:
            self._last_level = v
            self.emit("tts_level", v=round(v, 2))

    def _ensure_speaker(self) -> None:
        """Создаёт озвучку, если она нужна (режим не «выкл»). Тяжёлая загрузка голоса идёт в фоне."""
        if self.speaker is None and self.zeta.tts_mode != "off" and self.cfg.get("tts", True):
            try:
                self.speaker = make_speaker(self.cfg, self._on_speaking, self._on_tts_level)
            except Exception as e:  # noqa: BLE001
                self.cfg["tts"] = False
                self.emit("toast", text=f"Озвучка недоступна: {e}", level="err")
        self.zeta.speaker = self.speaker
        if self.zeta.tts_mode == "off" and self.speaker:
            self.speaker.stop()

    def _rebuild_speaker(self, ask: bool = False) -> None:
        old, self.speaker = self.speaker, None
        if old:
            old.close()
        self._ensure_speaker()
        want_natural = self.cfg.get("tts_engine", "natural") == "natural"
        voice = self.cfg.get("tts_voice", "irina")
        if ask and want_natural and self.zeta.tts_mode != "off" and not natural_available(voice):
            tid = f"tts-{voice}"
            if tid in models.MODELS and not models.installed(tid):
                self.ask_download([tid], then="tts")

    def stop_speaking(self) -> None:
        if self.speaker:
            self.speaker.stop()

    def say_text(self, text: str) -> None:
        """Прочитать вслух любой текст (кнопка 🔊 у сообщения, проба голоса) — независимо от режима озвучки."""
        if not self.speaker:
            self.speaker = make_speaker(self.cfg, self._on_speaking, self._on_tts_level)
            self.zeta.speaker = self.speaker
        self.speaker.stop()
        self.speaker.say(text)

    def preview_voice(self) -> None:
        self.say_text(f"Привет! Я {self.zeta.name}. Вот так звучит мой голос. Сейчас {time.strftime('%H:%M')}.")

    # ---------- автозапуск ----------
    def autostart_enabled(self) -> bool:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, "Zeta")
                return True
        except (OSError, ImportError):
            return False

    @staticmethod
    def autostart_command() -> str:
        import sys
        from .core import FROZEN
        if FROZEN:
            return f'"{sys.executable}"'
        return f'"{sys.executable.replace("python.exe", "pythonw.exe")}" "{ROOT / "zeta_app.py"}"'

    def set_autostart(self, on: bool) -> None:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, "Zeta", 0, winreg.REG_SZ, self.autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, "Zeta")
                except FileNotFoundError:
                    pass

    # ---------- плагины ----------
    def toggle_plugin(self, name: str, enabled: bool) -> None:
        if name == "system":
            return
        dis = set(self.cfg.get("disabled_plugins", []))
        (dis.discard if enabled else dis.add)(name)
        self.cfg["disabled_plugins"] = sorted(dis)
        self._save()
        self.zeta.load_plugins()
        title = next((p.title for p in self.zeta.all_plugins if p.name == name), name)
        self.emit("toast", text=f"«{title}» {'включён' if enabled else 'выключен'}", level="ok" if enabled else "info")
        self.emit("plugins", plugins=self.plugins_info())

    def reload_plugins(self, quiet: bool = False) -> None:
        self.zeta.load_plugins()
        self._plugins_sig = self._scan_plugins()
        self.emit("plugins", plugins=self.plugins_info(), errors=list(self.zeta.errors))
        if not quiet:
            self.emit("toast", text=f"Плагины перезагружены: {len(self.zeta.all_plugins)}", level="ok")
        for e in self.zeta.errors:
            self.emit("toast", text=f"Не загрузился: {e}", level="err")

    def plugins_dir(self):
        d = ROOT / self.cfg["plugins_dir"]
        d.mkdir(exist_ok=True)
        return d

    # --- слежение за папкой plugins/: правка файла в редакторе сразу видна в окне ---
    def _scan_plugins(self) -> tuple:
        d = self.plugins_dir()
        sig = []
        for p in d.iterdir():
            if p.name.startswith((".", "_")):
                continue
            if p.is_file() and p.suffix in (".py", ".json"):
                sig.append((p.name, p.stat().st_mtime_ns))
            elif p.is_dir() and (p / "plugin.py").exists():
                sig.append((p.name, (p / "plugin.py").stat().st_mtime_ns))
        return tuple(sorted(sig))

    def start_watcher(self, interval: float = 1.5) -> None:
        self._plugins_sig = self._scan_plugins()

        def loop():
            while True:
                time.sleep(interval)
                try:
                    sig = self._scan_plugins()
                    if sig != self._plugins_sig:
                        self.reload_plugins(quiet=True)
                        self.emit("toast", text="Плагины обновлены: найдены изменения в папке plugins", level="info")
                except Exception:  # noqa: BLE001
                    pass
        threading.Thread(target=loop, daemon=True).start()

    def new_plugin(self) -> str:
        """Заготовка на Python («глубже — через код»): файл создаётся, плагины перечитываются, карточка появляется во вкладке."""
        d = self.plugins_dir()
        n = 1
        while (d / f"my_plugin_{n}.py").exists() or (d / f"my_plugin_{n}.json").exists():
            n += 1
        path = d / f"my_plugin_{n}.py"
        path.write_text(TEMPLATE.format(name=f"my_plugin_{n}"), encoding="utf-8")
        self.reload_plugins(quiet=True)
        subprocess.Popen(["notepad.exe", str(path)])
        self.emit("toast", text=f"Создан плагин my_plugin_{n}. Он уже во вкладке, правь код — изменения подхватятся сами", level="ok")
        self.emit("focus_plugin", name=f"my_plugin_{n}")
        return path.name

    def _find_plugin(self, name: str):
        return next((p for p in self.zeta.all_plugins if p.name == name), None)

    def plugin_spec(self, name: str) -> dict:
        pl = self._find_plugin(name)
        if pl is None or pl.kind != "json" or not pl.source_file:
            raise ValueError("Этот плагин написан на Python — его можно править только в коде")
        return json.loads(pl.source_file.read_text(encoding="utf-8"))

    def plugin_save(self, spec: dict, original: str | None = None) -> dict:
        """Сохраняет плагин из конструктора. -> {"ok": True, "name": ...} или {"ok": False, "errors": [...]}."""
        clean, errors = declarative.validate(spec)
        name = clean.get("name", "")
        if not errors:
            existing = self._find_plugin(name)
            if existing is not None and name != original:
                errors.append(f"Плагин с именем «{name}» уже есть — выбери другое системное имя")
            elif (self.plugins_dir() / f"{name}.py").exists() and name != original:
                errors.append(f"В папке plugins уже есть файл {name}.py")
            elif existing is not None and (existing.builtin or existing.kind != "json"):
                errors.append("Встроенные плагины и плагины на Python отсюда менять нельзя")
        if errors:
            return {"ok": False, "errors": errors}
        path = self.plugins_dir() / f"{name}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        if original and original != name:
            self._trash(self.plugins_dir() / f"{original}.json")
        self.reload_plugins(quiet=True)
        mine = [e for e in self.zeta.errors if e.startswith(path.name)]
        if mine:
            return {"ok": False, "errors": mine}
        self.emit("toast", text=f"Плагин «{clean['title']}» {'обновлён' if original else 'создан'} и уже во вкладке «Плагины»", level="ok")
        self.emit("focus_plugin", name=name)
        return {"ok": True, "name": name}

    def _trash(self, path) -> None:
        """Удаление — в папку plugins/.deleted (можно вернуть руками)."""
        if path.exists():
            trash = self.plugins_dir() / ".deleted"
            trash.mkdir(exist_ok=True)
            path.replace(trash / f"{path.stem}_{int(time.time())}{path.suffix}")

    def plugin_delete(self, name: str) -> None:
        pl = self._find_plugin(name)
        if pl is None or pl.builtin or not pl.source_file:
            raise ValueError("Встроенные плагины удалить нельзя")
        f = pl.source_file
        if f.name == "plugin.py":                       # плагин-папка
            import shutil
            trash = self.plugins_dir() / ".deleted"
            trash.mkdir(exist_ok=True)
            shutil.move(str(f.parent), str(trash / f"{f.parent.name}_{int(time.time())}"))
        else:
            self._trash(f)
        self.reload_plugins(quiet=True)
        self.emit("toast", text=f"Плагин «{pl.title}» удалён (копия в plugins/.deleted)", level="info")

    def plugin_to_python(self, name: str) -> str:
        """Из конструктора в код: JSON → .py (обычный плагин), JSON уходит в .deleted."""
        spec = self.plugin_spec(name)
        code = declarative.to_python(spec)
        path = self.plugins_dir() / f"{name}.py"
        if path.exists():
            raise ValueError(f"Файл {path.name} уже существует")
        path.write_text(code, encoding="utf-8")
        self._trash(self.plugins_dir() / f"{name}.json")
        self.reload_plugins(quiet=True)
        subprocess.Popen(["notepad.exe", str(path)])
        self.emit("toast", text=f"Плагин переведён в код: {path.name}. Теперь правь его как обычный Python", level="ok")
        return path.name

    def plugin_open_code(self, name: str) -> None:
        pl = self._find_plugin(name)
        if pl is None or pl.kind != "py" or not pl.source_file or pl.builtin:
            raise ValueError("Открыть можно только свои плагины на Python")
        subprocess.Popen(["notepad.exe", str(pl.source_file)])

    def plugin_test(self, spec: dict, phrase: str) -> dict:
        """Проверка фразы «вживую»: какой плагин её поймает и какие слоты вытащит — до сохранения."""
        clean, errors = declarative.validate(spec)
        if errors:
            return {"ok": False, "errors": errors}
        temp = declarative.build_plugin(clean)
        router = CommandRouter()
        for p in self.zeta.plugins:
            if p.name != clean["name"]:
                for c in p.commands:
                    router.add(c)
        for c in temp.commands:
            router.add(c)
        found = router.parse_all(phrase)
        if not found:
            return {"ok": True, "matched": False}
        cmd, m = found[0]
        mine = cmd.plugin == clean["name"]
        return {"ok": True, "matched": True, "mine": mine, "plugin": next((p.title for p in self.zeta.plugins if p.name == cmd.plugin), clean["title"]),
                "phrase": cmd.patterns[0].raw, "slots": m.args, "score": round(m.score, 2)}

    # ---------- приложения и сайты ----------
    def apps_info(self) -> list[dict]:
        out = []
        for alias, raw in sorted(self.cfg.get("apps", {}).items(), key=lambda kv: kv[0].lower()):
            e = appmod.entry(raw)
            out.append({"alias": alias, "target": e["target"], "args": e["args"], "url": appmod.is_url(e["target"]),
                        "exists": appmod.is_url(e["target"]) or os.path.exists(e["target"])})
        return out

    def apps_set(self, aliases: str, target: str, args: str = "", old: str | None = None) -> dict:
        """«фотошоп, photoshop» → два псевдонима на одну программу."""
        names = [a.strip() for a in re.split(r"[,;\n]", aliases) if a.strip()]
        if not names:
            return {"ok": False, "error": "Назови приложение: что нужно сказать, чтобы его открыть"}
        for n in names:
            err = appmod.validate(n, target)
            if err:
                return {"ok": False, "error": err}
        apps = dict(self.cfg.get("apps", {}))
        if old and old in apps and old not in names:
            apps.pop(old)
        for n in names:
            apps[n] = {"target": target.strip().strip('"'), "args": args.strip()} if args.strip() else {"target": target.strip().strip('"')}
        self.cfg["apps"] = apps
        self._save()
        self.emit("apps", apps=self.apps_info())
        self.emit("toast", text=f"Добавлено: «{names[0]}». Скажи «открой {names[0]}»", level="ok")
        return {"ok": True, "names": names}

    def apps_delete(self, alias: str) -> None:
        apps = dict(self.cfg.get("apps", {}))
        if apps.pop(alias, None) is not None:
            self.cfg["apps"] = apps
            self._save()
            self.emit("apps", apps=self.apps_info())

    def apps_pick(self) -> dict:
        path = appmod.pick_file()
        return {"path": path or ""}

    def apps_scan(self) -> list[dict]:
        return [{"name": n, "path": p} for n, p in appmod.start_menu_index().items()][:600]

    def apps_test(self, alias: str) -> dict:
        raw = self.cfg.get("apps", {}).get(alias)
        if raw is None:
            return {"ok": False, "error": "Нет такого приложения"}
        e = appmod.entry(raw)
        try:
            appmod.launch(e["target"], e["args"])
        except FileNotFoundError:
            return {"ok": False, "error": f"Не нашла файл: {e['target']}"}
        return {"ok": True}

    def open_path(self, what: str) -> None:
        target = {"plugins": self.plugins_dir(), "root": ROOT, "data": ROOT / "data"}.get(what)
        if target:
            target.mkdir(exist_ok=True)
            os.startfile(target)

    # ---------- голос ----------
    def _hotkey(self) -> None:
        try:
            import keyboard
            keyboard.add_hotkey(HOTKEY, self.toggle_mic)
            keyboard.hook(self._on_key)
        except Exception:  # noqa: BLE001
            pass

    def _on_key(self, event) -> None:
        """Удержание клавиши: нажали — слушаем, отпустили — распознаём. Любая другая клавиша во время удержания
        означает обычное сочетание (Ctrl+C и т. п.) — запись отменяется."""
        names = PTT_KEYS.get(self.cfg.get("ptt_key", "right ctrl"), ())
        name = (event.name or "").lower()
        if name in names:
            if event.event_type == "down" and not self._ptt_held:
                self._ptt_held = True
                threading.Thread(target=self.ptt_down, daemon=True).start()
            elif event.event_type == "up" and self._ptt_held:
                self._ptt_held = False
                threading.Thread(target=self.ptt_up, daemon=True).start()
        elif self._ptt_held and event.event_type == "down" and names:
            threading.Thread(target=self.ptt_up, kwargs={"cancel": True}, daemon=True).start()

    # --- подготовка: модели и «тёплый» микрофон ---
    def speech_models_missing(self) -> list[str]:
        backend = self.cfg.get("speech_backend", "gigaam")
        if backend == "gigaam":
            return [m for m in models.ASR_MODELS if not models.installed(m)]
        if backend == "whisper":
            mid = f"whisper-{self.cfg.get('whisper_model', 'base')}"
            return [] if models.installed(mid) else [mid]
        path = ROOT / self.cfg["vosk_model"]
        if path.exists() or path.resolve() != models.path("vosk-ru").resolve():
            return []
        return ["vosk-ru"]

    def _get_microphone(self):
        if self.microphone is None:
            from .asr import Microphone
            self.microphone = Microphone(device=self.cfg.get("mic_device", ""))
        return self.microphone

    def mics_info(self) -> list[dict]:
        try:
            from .asr import list_mics
            return [{"id": m["id"], "title": f"{m['name']} — {m['api'].replace('Windows ', '')}"} for m in list_mics()]
        except Exception:  # noqa: BLE001  — без звуковой подсистемы настройки всё равно должны открываться
            return []

    def _load_engine(self):
        from .asr import get_engine
        return get_engine(int(self.cfg.get("asr_threads", 0)))

    def prepare_voice(self) -> None:
        """В фоне загружает модели и держит микрофон наготове, чтобы первое же нажатие клавиши отвечало мгновенно."""
        want = self.cfg.get("speech_backend", "gigaam") == "gigaam" and not self.speech_models_missing()
        warm = want and self.cfg.get("mic_warm", True) and self.cfg.get("ptt_key", "right ctrl") != "off"
        if not warm and self.microphone is not None and self.mic == "off":
            self.microphone.stop()
        if not want or self._engine_loading:
            return
        self._engine_loading = True

        def work():
            try:
                if self.engine is None:
                    self.engine = self._load_engine()
                self._apply_mic_filter()
                if warm:
                    self._get_microphone().start()
                self.emit("voice_ready", ready=True, warm=bool(warm))
            except Exception as e:  # noqa: BLE001
                self.emit("toast", text=f"Голос не готов: {e}", level="err")
            finally:
                self._engine_loading = False
        threading.Thread(target=work, daemon=True).start()

    def _apply_mic_filter(self) -> None:
        recognizer = getattr(self.engine, "recognizer", None)
        if recognizer is not None:
            recognizer.mic_filter = self.cfg.get("mic_filter", "none")

    # --- удержание клавиши ---
    def ptt_down(self) -> bool:
        with self._ptt_lock:
            if self._ptt is not None or self.mic != "off":
                return False
            if self.cfg.get("speech_backend", "gigaam") != "gigaam":
                self.emit("toast", text="Удержание клавиши работает с движком GigaAM (Настройки → Распознавание)", level="info")
                return False
            missing = self.speech_models_missing()
            if missing:
                self.ask_download(missing)
                return False
            if self.engine is None:
                self.emit("toast", text="Загружаю модель распознавания — секунду…", level="info")
                self.prepare_voice()
                return False
            self.stop_speaking()                          # начали говорить — ассистент замолкает
            try:
                mic = self._get_microphone()
                was_warm = mic.running
                mic.start()
            except Exception as e:  # noqa: BLE001
                self.emit("toast", text=f"Микрофон недоступен: {e}", level="err")
                return False
            q = mic.subscribe(preroll=was_warm)
            session = self.engine.session(on_partial=lambda t: self.emit("partial", text=t),
                                          on_level=lambda v: self.emit("level", v=round(v, 3)))
            ptt = {"q": q, "mic": mic, "session": session, "release": threading.Event(), "cancel": False,
                   "start": time.monotonic(), "released_at": 0.0}
            self._ptt = ptt
            self._set_mic("on")
            ptt["thread"] = threading.Thread(target=self._ptt_worker, args=(ptt,), daemon=True)
            ptt["thread"].start()
            return True

    def ptt_up(self, cancel: bool = False) -> None:
        with self._ptt_lock:
            ptt = self._ptt
            if ptt is None or ptt["release"].is_set():
                return
            ptt["released_at"] = time.monotonic()
            ptt["cancel"] = cancel or (ptt["released_at"] - ptt["start"] < MIN_HOLD)
            ptt["release"].set()

    def _ptt_worker(self, ptt: dict) -> None:
        q, session = ptt["q"], ptt["session"]
        try:
            while not ptt["release"].is_set():
                if time.monotonic() - ptt["start"] > PTT_MAX_SECONDS:    # отпускание потерялось
                    self.ptt_up()
                    break
                try:
                    session.feed(q.get(timeout=0.05))
                except queue.Empty:
                    pass
            if not ptt["cancel"] and session.quiet_for < PTT_TAIL:    # уже тишина — дописывать нечего
                end = time.monotonic() + PTT_TAIL
                while time.monotonic() < end:
                    try:
                        session.feed(q.get(timeout=0.03))
                    except queue.Empty:
                        pass
            ptt["mic"].unsubscribe(q)
            while not q.empty():                      # то, что накопилось, пока обрабатывали
                chunk = q.get_nowait()
                if not ptt["cancel"]:
                    session.feed(chunk)
            if ptt["cancel"]:
                return
            self._set_mic("loading")
            text = clean_transcript(session.finish())
            ms = int((time.monotonic() - ptt["released_at"]) * 1000)
            self.emit("partial", text="")
            if text:
                self.submit(text, voice=True, asr_ms=ms)
            else:
                self.emit("toast", text="Не расслышала. Держи клавишу, пока говоришь", level="info")
        except Exception as e:  # noqa: BLE001
            self.emit("sys", text=f"Ошибка распознавания: {e}")
        finally:
            ptt["mic"].unsubscribe(q)
            if not self.cfg.get("mic_warm", True):
                ptt["mic"].stop()
            self.emit("partial", text="")
            with self._ptt_lock:
                self._ptt = None
                self._set_mic("off")

    def toggle_mic(self) -> None:
        if self._ptt is not None:
            return
        if self.mic != "off":
            self.stop_evt.set()
            return
        missing = self.speech_models_missing()
        if missing:
            self.ask_download(missing, then="mic")
            return
        self.stop_evt = threading.Event()
        self._set_mic("loading")
        threading.Thread(target=self._voice_worker, args=(self.stop_evt,), daemon=True).start()

    def _set_mic(self, state: str) -> None:
        self.mic = state
        self.emit("mic", state=state)

    def _voice_worker(self, stop: threading.Event) -> None:
        try:
            from .speech import make_listener
            gigaam = self.cfg.get("speech_backend", "gigaam") == "gigaam"
            listener = make_listener(self.cfg, self._get_microphone()) if gigaam else make_listener(self.cfg)
            self._set_mic("on")
            for kind, text in listener.listen(stop):
                if self.speaker and self.speaker.speaking.is_set():
                    continue  # не слушаем собственный голос
                if kind == "level":
                    self.emit("level", v=round(text, 3))
                    continue
                if kind == "partial":
                    self.emit("partial", text=text)
                    continue
                self.emit("partial", text="")
                if self.cfg.get("wake_required") and not strip_wake_word(normalize(text))[1]:
                    self.emit("toast", text=f"Нет обращения «{self.zeta.name}»: {text}", level="info")
                    continue
                self.submit(clean_transcript(text), voice=True)
        except Exception as e:  # noqa: BLE001
            self.emit("sys", text=f"Голос недоступен: {e}")
        finally:
            self.emit("partial", text="")
            self._set_mic("off")

    # ---------- модели ----------
    def startup_check(self) -> None:
        """Один раз после подключения окна: что скачать, и включить смысловой поиск."""
        if self._startup_done:
            return
        self._startup_done = True
        need = []
        if self.cfg.get("semantic", True) and not models.installed("e5-small"):
            need.append("e5-small")
        need += self.speech_models_missing()
        voice = self.cfg.get("tts_voice", "irina")
        if (self.zeta.tts_mode != "off" and self.cfg.get("tts_engine", "natural") == "natural"
                and self.tts_info()["package"] and not natural_available(voice) and f"tts-{voice}" in models.MODELS):
            need.append(f"tts-{voice}")
        ask = [m for m in need if m not in set(self.cfg.get("skip_download", []))]
        if ask:
            self.ask_download(ask, remember=True)
        self.load_semantic()
        self.prepare_voice()

    def ask_download(self, ids: list[str], then: str = "", remember: bool = False) -> None:
        ids = [i for i in ids if i in models.MODELS]
        self.emit("ask_download", ids=ids, then=then, remember=remember,
                  items=[{"id": i, "title": models.MODELS[i].title, "size_mb": models.MODELS[i].size_mb} for i in ids])

    def decline_download(self, ids: list[str]) -> None:
        self.cfg["skip_download"] = sorted(set(self.cfg.get("skip_download", [])) | set(ids))
        self._save()
        self.emit("toast", text="Модели не скачаны. Позже: Настройки → Модели", level="info")

    def download(self, ids: list[str], then: str = "") -> None:
        if self.downloading:
            self.emit("toast", text="Загрузка уже идёт", level="warn")
            return
        ids = [i for i in ids if i in models.MODELS]
        self.downloading = True
        self.dl_cancel = threading.Event()
        threading.Thread(target=self._download_worker, args=(ids, then), daemon=True).start()

    def cancel_download(self) -> None:
        self.dl_cancel.set()

    def _download_worker(self, ids: list[str], then: str) -> None:
        err = None
        for i in ids:
            try:
                models.download(i, lambda d, t, i=i: self.emit("dl", title=models.MODELS[i].title, done=d, total=t), self.dl_cancel)
            except models.Cancelled:
                err = "загрузка отменена"
                break
            except Exception as e:  # noqa: BLE001
                err = f"{models.MODELS[i].title}: {e}"
                break
        self.downloading = False
        if not err:
            self.cfg["skip_download"] = [m for m in self.cfg.get("skip_download", []) if m not in ids]
            self._save()
        if not err and any(i.startswith("tts-") for i in ids):
            self._rebuild_speaker()
        self.emit("dl_done", ids=ids, error=err, models=self.models_info(), tts=self.tts_info())
        if not err and "e5-small" in ids:
            self.load_semantic()
        if not err and any(i.startswith("tts-") for i in ids):
            self.emit("settings", key="tts_voice", value=self.cfg.get("tts_voice"))
            if then == "tts":
                self.preview_voice()
        if not err and any(i.startswith("asr-") for i in ids):
            self.prepare_voice()
        if not err and then == "mic":
            self.toggle_mic()

    def load_semantic(self) -> None:
        if not self.cfg.get("semantic", True) or self.zeta.semantic is not None or not models.installed("e5-small"):
            return

        def work():
            try:
                from .semantic import try_enable
                self.emit("toast", text="Загружаю модель смыслового поиска…", level="info")
                if try_enable(self.zeta):
                    self.emit("toast", text="Смысловой поиск включён: понимаю перефразировки", level="ok")
                    self.emit("badges", semantic=True)
            except Exception as e:  # noqa: BLE001
                self.emit("toast", text=f"Смысловой поиск недоступен: {e}", level="err")
        threading.Thread(target=work, daemon=True).start()
