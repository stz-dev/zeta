"""Ядро Zeta: собирает плагины, парсит фразу, выполняет команду и помнит контекст диалога."""
from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .api import Context, Reply, Skip
from .loader import discover
from .mathwords import MathError, calculate, looks_like_math, read_number
from .speechtext import plural
from .memory import Memory
from .parser import Command, CommandRouter, normalize, set_wake_words, similarity, strip_wake_word

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
RES = Path(sys._MEIPASS) if FROZEN else ROOT            # ресурсы внутри сборки (иконки, веб-интерфейс)
BUILTIN_DIR = (RES / "zeta" / "builtin") if FROZEN else Path(__file__).parent / "builtin"
DATA_DIR = ROOT / "data"                                 # данные плагинов (списки дел и т.п.)
DEFAULT_CONFIG = {
    "assistant_name": "Zeta",             # имя и слово-обращение
    "assistant_aliases": [],              # как ещё может распознаться имя: ["зета", "зэта"]
    "accent": "violet",                   # тема интерфейса: violet | ocean | sunset | emerald
    "multi": True,                        # несколько команд в одном сообщении: «открой блокнот и включи музыку»
    "context": True,                      # помнить контекст диалога («повтори», «а для …», «закрой его»)
    "memory": True,                       # долговременная память: профиль пользователя и «запомни, что …»
    "language": "ru",
    "tts": True,                          # устарело: заменено на tts_mode (оставлено для совместимости)
    "tts_mode": "replies",                # off | voice (только на голосовые команды) | replies | all (вообще всё)
    "tts_engine": "natural",              # natural (нейросеть) | system (голос Windows)
    "tts_voice": "irina",                 # irina | denis | dmitri | ruslan
    "tts_speed": 1.0,
    "theme": "dark",                      # dark | light | auto
    "accent_colors": ["#8b6cff", "#38bdf8", "#f472b6"],   # палитра для accent = custom
    "effects": "full",                    # full | lite (без размытия и тяжёлых анимаций)
    "autostart": False,
    "pronunciations": {},                 # как произносить слова: {"GPT": "джи пи ти"}
    "speech_backend": "gigaam",          # gigaam (точный и быстрый) | vosk | whisper
    "ptt_key": "right ctrl",             # удерживать и говорить: right ctrl | right alt | right shift | f8 | f9 | scroll lock | off
    "mic_warm": True,                    # держать микрофон наготове, чтобы не терять первый слог (звук не сохраняется)
    "mic_device": "",                    # «имя|драйвер»; пусто — микрофон по умолчанию (подбирает tools/mic_setup.py)
    "mic_filter": "none",                # none | highpass | normalize
    "asr_threads": 0,                    # 0 — по числу физических ядер
    "vosk_model": "models/vosk-model-small-ru-0.22",
    "whisper_model": "base",              # tiny | base | small ...
    "plugins_dir": "plugins",
    "apps": {},                           # свои алиасы: {"фотошоп": "C:\\...\\Photoshop.exe"}
    "plugins": {},                        # настройки по плагинам
    "disabled_plugins": [],
    "wake_required": False,               # в голосе реагировать только на «зета ...»
    "semantic": True,                     # запасной поиск команды по смыслу (e5-small)
    "semantic_threshold": 0.88,
    "semantic_margin": 0.015,
    "skip_download": [],                  # модели, на скачивание которых пользователь ответил «нет»
}

YES = {"да", "ага", "угу", "давай", "конечно", "подтверждаю", "yes", "ок", "окей", "ok", "валяй", "да давай", "делай"}
NO = {"нет", "не", "не надо", "отмена", "отмени", "no", "стоп", "не нужно", "ни в коем случае"}
CONFIRM_TTL = 30.0   # сек: столько ждём «да/нет»
HISTORY_MAX = 30
# слова-связки между командами; длинные проверяются первыми
CONNECTORS = [("а", "потом"), ("а", "затем"), ("и", "потом"), ("и", "затем"), ("а", "еще"), ("и", "еще"), ("после", "этого"),
              ("потом",), ("затем",), ("далее",), ("и",), (",",)]
MAX_STEPS = 6
PRONOUNS = {"его", "ее", "их", "это", "этот", "эту", "этого", "тот", "то"}
FILLERS = {"на", "в", "во", "для", "про", "о", "об", "с", "со", "к", "по", "до", "от", "у", "за"}


def load_config(path: Path | None = None) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = path or ROOT / "config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    return cfg


def save_config(cfg: dict, path: Path | None = None) -> None:
    path = path or ROOT / "config.json"
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass
class Pending:
    question: str
    on_yes: Callable
    on_no: Callable | None
    created: float


@dataclass
class Turn:
    """Один выполненный шаг диалога — основа контекста."""
    text: str
    cmd: Command | None
    args: dict
    reply: str | None
    ts: float = field(default_factory=time.time)

    @property
    def label(self) -> str:
        return self.text


class Assistant:
    def __init__(self, config: dict | None = None, speaker=None, out=print) -> None:
        self.config = config or load_config()
        self.router = CommandRouter()
        self.plugins = []
        self.all_plugins = []
        self.errors: list[str] = []
        self.speaker = speaker
        self._out = out
        self.on_notify: Callable[[str, str], None] | None = None   # интерфейс вешает сюда тосты
        self.on_turn: Callable[[Turn | None], None] | None = None  # …и обновление панели контекста
        self.pending: Pending | None = None
        self._deferred: list = []                 # команды из многокомандного сообщения, ждущие ответа «да/нет»
        self.semantic = None
        self.last_latency_ms = 0.0
        self.memory = Memory(DATA_DIR / "memory.json")
        self.history: list[Turn] = []
        self.session: dict = {}
        self.last_reply = ""
        self.last_speech: str | None = None                        # отдельный текст озвучки у последнего ответа
        self.voice_turn = False                                    # текущая команда пришла голосом (для tts_mode=voice)
        self.apply_name()
        self.load_plugins()

    @property
    def memory_on(self) -> bool:
        return bool(self.config.get("memory", True))

    # ---------- имя ----------
    @property
    def name(self) -> str:
        return (self.config.get("assistant_name") or "Zeta").strip() or "Zeta"

    def apply_name(self) -> list[str]:
        """Пересчитать слова-обращения после смены имени."""
        return set_wake_words(self.name, self.config.get("assistant_aliases", []))

    # ---------- плагины ----------
    def load_plugins(self) -> None:
        self.router = CommandRouter()
        self.plugins = []
        builtin, e1 = discover(BUILTIN_DIR, "zeta_builtin")
        user, e2 = discover(ROOT / self.config["plugins_dir"], "zeta_user")
        self.errors = e1 + e2
        for pl in builtin:
            pl.builtin = True
        self.all_plugins = builtin + user
        disabled = set(self.config.get("disabled_plugins", []))
        for p in self.all_plugins:
            if p.name in disabled:
                continue
            self.plugins.append(p)
            for cmd in p.commands:
                self.router.add(cmd)
        if self.semantic is not None:
            self.semantic.build(self.router.commands)

    def enable_semantic(self, encoder, cache_path=None) -> int:
        """Подключает семантический уровень. Вызывать из фонового потока (энкодер медленный на первом запуске)."""
        from .semantic import SemanticIndex
        idx = SemanticIndex(encoder, cache_path)
        n = idx.build(self.router.commands)
        self.semantic = idx
        return n

    def _ctx(self, plugin_name: str) -> Context:
        pl = next((p for p in self.all_plugins if p.name == plugin_name), None)
        return Context(self, self.config, getattr(pl, "path", None),
                       self.config.get("plugins", {}).get(plugin_name, {}), plugin_name, pl)

    def plugin_context(self, plugin_name: str) -> Context:
        return self._ctx(plugin_name)

    def run_phrase(self, phrase: str, skip_plugins: tuple = ()) -> bool:
        """Выполнить готовую фразу только шаблонами (без запасных обработчиков). -> нашлась ли команда."""
        for cmd, m in self.router.parse_all(phrase):
            if cmd.plugin in skip_plugins:
                continue
            try:
                self._execute(cmd, m.args, phrase, allow_skip=True)
                return True
            except Skip:
                continue
        return False

    def _fallback(self, text: str) -> str | None:
        """Ничего не подошло: спрашиваем плагины с запасным обработчиком. None — никто не взялся."""
        for pl in self.plugins:
            if not pl.fallback_func:
                continue
            try:
                reply = pl.fallback_func(self._ctx(pl.name), text)
            except Exception as e:  # noqa: BLE001
                reply = f"Ошибка в плагине {pl.name}: {e}"
            if reply is None:
                continue
            if reply:
                self.say(str(reply), speech=getattr(reply, "speech", None))
                self._record(Turn(text, None, {}, str(reply)))
            return str(reply) or self.last_reply
        return None

    # ---------- вывод ----------
    @property
    def tts_mode(self) -> str:
        if not self.config.get("tts", True):          # старый переключатель «озвучка выкл» главнее
            return "off"
        mode = self.config.get("tts_mode")
        return mode if mode in ("off", "voice", "replies", "all") else "replies"

    def say(self, text: str, speak: bool = True, force: bool = False, speech: str | None = None) -> None:
        """Показать и (по режиму озвучки) произнести. speak=False — служебная реплика («поняла как …»),
        её произносит только режим «всё». force — уведомления (таймер): говорим, даже если режим «на голос»."""
        if speak:
            self.last_reply = text
        self.last_speech = speech if speech and speech != text else None
        self._out(text)
        mode = self.tts_mode
        if not self.speaker or mode == "off":
            return
        if speak:
            allowed = force or mode in ("replies", "all") or (mode == "voice" and self.voice_turn)
        else:
            allowed = mode == "all"
        if allowed:
            spoken = speech or (re.sub(r"\s*\(\d[.,]\d+\)\s*$", "", text).lstrip("≈ ").strip() if text.startswith("≈") else text)
            self.speaker.say(spoken)

    def stop_speaking(self) -> None:
        if self.speaker:
            self.speaker.stop()

    def notify(self, text: str, title: str = "Zeta") -> None:
        """Асинхронное уведомление (таймер сработал и т.п.): тост в окне + голос + в чат."""
        if self.on_notify:
            self.on_notify(text, title)
        self.say(text, force=True)

    # ---------- подтверждения ----------
    def ask_confirm(self, question: str, on_yes: Callable, on_no: Callable | None = None) -> str:
        self.pending = Pending(question, on_yes, on_no, time.monotonic())
        return question + " Скажи «да» или «нет»."

    def _answer_pending(self, text: str):
        """-> (обработано, ответ). Любая посторонняя фраза просто отменяет вопрос."""
        p, self.pending = self.pending, None
        deferred, self._deferred = self._deferred, []
        if p is None or time.monotonic() - p.created > CONFIRM_TTL:
            return False, None
        t, _ = strip_wake_word(normalize(text))
        is_yes = t in YES or any(similarity(t, w) >= 0.85 for w in YES if len(w) > 3)
        if is_yes:
            reply = p.on_yes()
        elif t in NO or any(similarity(t, w) >= 0.85 for w in NO if len(w) > 3):
            reply = p.on_no() if p.on_no else "Хорошо, отменила."
        else:
            return False, None
        if reply:
            self.say(str(reply), speech=getattr(reply, "speech", None))
        if deferred:                                  # «открой блокнот, очисти корзину и включи музыку»: музыка — после ответа
            self._run_plan(deferred, announce=False)
        return True, reply

    # ---------- контекст диалога ----------
    @property
    def context_on(self) -> bool:
        return bool(self.config.get("context", True))

    def last_turn(self) -> Turn | None:
        """Последняя выполненная команда (служебные команды вроде «повтори» не считаются)."""
        for t in reversed(self.history):
            if t.cmd is not None:
                return t
        return None

    def clear_context(self) -> None:
        self.history.clear()
        self.session.clear()
        if self.on_turn:
            self.on_turn(None)

    def _record(self, turn: Turn) -> None:
        if not self.context_on:
            return
        self.history.append(turn)
        del self.history[:-HISTORY_MAX]
        if self.on_turn:
            self.on_turn(turn)

    def rerun(self, turn: Turn) -> str | None:
        """Выполнить ту же команду с теми же аргументами ещё раз."""
        return self._execute(turn.cmd, dict(turn.args), turn.text)

    def follow_up(self, text: str) -> str | None:
        """«А для X?»: подставить X в прошлую команду. Не вышло — обработать как обычную фразу."""
        last = self.last_turn()
        t = normalize(text)
        standalone = self.router.parse(t)
        if standalone and standalone[0] is not last.cmd if last else False:
            return self.handle(text)            # «а который час» — это самостоятельная команда
        if last and last.cmd.has_slots:
            toks = t.split()
            trimmed = " ".join(toks[1:]) if toks and toks[0] in FILLERS else t
            for pat in last.cmd.patterns:
                lead = []
                for part in pat.parts:
                    if part[0] != "lit":
                        break
                    lead.append(part[1])
                if not lead:
                    continue
                for tail in dict.fromkeys([t, trimmed]):
                    found = self.router.parse(" ".join(lead) + " " + tail)
                    if found and found[0] is last.cmd:
                        return self._execute(found[0], found[1].args, " ".join(lead) + " " + tail)
        return self.handle(text)

    def _last_value(self) -> str | None:
        return next((v for t in reversed(self.history) for v in t.args.values() if isinstance(v, str)), None)

    def _fill_pronouns(self, args: dict) -> dict:
        """Слот, в который попало «его/это», заменяем последним значением из контекста."""
        if not any(isinstance(v, str) and v in PRONOUNS for v in args.values()):
            return args
        value = self._last_value()
        return {k: (value if isinstance(v, str) and v in PRONOUNS and value else v) for k, v in args.items()}

    def _resolve_pronoun(self, text: str) -> str | None:
        """«закрой его» -> «закрой блокнот»: подставляем последнее текстовое значение из контекста."""
        value = self._last_value()
        if not value:
            return None
        toks = normalize(text).split()
        for i, tok in enumerate(toks):
            if tok in PRONOUNS:
                return " ".join(toks[:i] + [value] + toks[i + 1:])
        return None

    # ---------- обработка ----------
    def _execute(self, cmd: Command, args: dict, text: str, via: str = "", allow_skip: bool = False) -> str | None:
        try:
            reply = cmd.func(self._ctx(cmd.plugin), **args)
        except Skip as s:
            if allow_skip:
                raise
            reply = s.message or "Не поняла команду."
        except Exception as e:  # noqa: BLE001  плагин не должен ронять ядро
            reply = f"Ошибка в плагине {cmd.plugin}: {e}"
        if via:                                   # «поняла как …» показываем только когда команда действительно взялась
            self.say(via, speak=False)
        if reply:
            self.say(str(reply), speech=getattr(reply, "speech", None))
        if not cmd.meta:
            self._record(Turn(text, cmd, args, str(reply) if reply else None))
        elif reply is None:
            return self.last_reply      # «повтори»/«а для…» уже произнесли результат внутри
        return reply

    # ---------- несколько команд в одном сообщении ----------
    @staticmethod
    def _split_tokens(text: str) -> list[str]:
        raw = text.lower().replace("ё", "е")
        raw = re.sub(r"\s*[,;]\s*", " , ", raw)
        raw = re.sub(r"(?<!\d)[.!?]+(?=\s|$)", " , ", raw)
        return raw.split()

    def _resolve_segment(self, seg: str, prev: Command | None):
        """Что это за команда? -> (cmd, args, текст, via) | None. Допускает «открой блокнот и КАЛЬКУЛЯТОР» (общий глагол)."""
        found = self.router.parse(seg)
        if found:
            return found[0], found[1].args, seg, ""
        toks = seg.split()
        if prev is not None and prev.has_slots and 0 < len(toks) <= 3 and read_number(toks, 0) is None:
            for pat in prev.patterns:
                lead = []
                for part in pat.parts:
                    if part[0] != "lit":
                        break
                    lead.append(part[1])
                if lead:
                    cand = " ".join(lead) + " " + seg
                    f = self.router.parse(cand)
                    if f and f[0] is prev:
                        return f[0], f[1].args, cand, ""
        hit = self._semantic_lookup(seg)
        if hit:
            return hit[0], {}, seg, hit[1]
        return None

    def _plan(self, text: str):
        """Режет «A и B, потом C» на команды. Возвращает список шагов, если ВСЕ части распознаны, иначе None."""
        if not self.config.get("multi", True):
            return None
        toks = self._split_tokens(text)
        cuts, i = [], 0
        while i < len(toks):
            for conn in CONNECTORS:
                n = len(conn)
                if 0 < i and i + n < len(toks) and tuple(toks[i:i + n]) == conn:
                    cuts.append((i, i + n))
                    i += n - 1
                    break
            i += 1
        if not cuts:
            return None
        merged = [cuts[0]]                                  # «, потом» / «и затем» стоят подряд — это одна связка
        for a, b in cuts[1:]:
            merged.append((merged[-1][0], b) if a == merged[-1][1] else (a, b))
        cuts = merged
        whole = self.router.parse(text)
        if whole and whole[0].atomic:                      # «запиши купить хлеб и молоко» — одна заметка
            return None
        cuts = cuts[:MAX_STEPS - 1]
        memo: dict = {}
        best = None
        for mask in range(1, 1 << len(cuts)):
            chosen = [c for k, c in enumerate(cuts) if mask >> k & 1]
            bounds, start = [], 0
            for a, b in chosen:
                bounds.append(toks[start:a])
                start = b
            bounds.append(toks[start:])
            steps, prev, ok = [], None, True
            for part in bounds:
                seg = " ".join(part).strip(" ,")
                if not seg or part[0] in ("и", "а", "потом", "затем", "далее", "еще"):
                    ok = False
                    break
                key = (seg, prev.patterns[0].raw if prev else "")
                if key not in memo:
                    memo[key] = self._resolve_segment(seg, prev)
                r = memo[key]
                if not r:
                    ok = False
                    break
                steps.append(r)
                prev = r[0]
            if ok and len(steps) > 1 and (best is None or len(steps) > len(best)):
                best = steps
        return best

    def _run_plan(self, plan: list, announce: bool = True) -> str | None:
        if announce and len(plan) > 1:
            n = len(plan)
            self.say(f"≈ разобрала на {n} {plural(n, ('команду', 'команды', 'команд'))}: " + " · ".join(p[2] for p in plan), speak=False)
        last = None
        for k, (cmd, args, text, via) in enumerate(plan):
            if self.context_on:
                args = self._fill_pronouns(args)
            last = self._execute(cmd, args, text, via)
            if self.pending and k < len(plan) - 1:
                self._deferred = plan[k + 1:]
                self.say("Остальные команды выполню после твоего ответа.", speak=False)
                break
        return last

    def handle(self, text: str) -> str | None:
        """Разбирает и выполняет фразу. Возвращает текст ответа."""
        t0 = time.perf_counter()
        try:
            return self._handle(text)
        finally:
            self.last_latency_ms = (time.perf_counter() - t0) * 1000

    def _handle(self, text: str) -> str | None:
        if self.pending:
            done, reply = self._answer_pending(text)
            if done:
                return reply
        stripped, woke = strip_wake_word(normalize(text))
        if woke and not stripped:           # просто позвали по имени
            self.say("Слушаю.")
            return "Слушаю."
        plan = self._plan(text)
        if plan:
            return self._run_plan(plan)
        cands = self.router.parse_all(text)
        if not cands and self.context_on:
            substituted = self._resolve_pronoun(text)
            if substituted:
                cands = self.router.parse_all(substituted)
                if cands:
                    text = substituted
        steps = [(c, m.args, "") for c, m in self._rank_ties(text, cands)]
        skip_msg = None
        tried = set()
        for attempt in range(2):                     # 1) шаблоны всех плагинов по близости  2) смысловой поиск как запасной
            for cmd, args, via in steps:
                tried.add(id(cmd))
                if self.context_on:
                    args = self._fill_pronouns(args)
                try:
                    return self._execute(cmd, args, text, via, allow_skip=True)
                except Skip as sk:                   # «это не моя команда» (нет такого приложения и т. п.) — берём следующего
                    skip_msg = skip_msg or sk.message
            steps = []
            if attempt == 0:
                hit = self._semantic_lookup(text)
                if hit and id(hit[0]) not in tried:
                    steps = [(hit[0], {}, hit[1])]
            if not steps:
                break
        if looks_like_math(text):                    # «двенадцать умножить на пять» без слова «посчитай»
            try:
                _, shown, spoken = calculate(text)
                self.say(shown, speech=spoken)
                return shown
            except MathError as e:
                if "ноль" in str(e):
                    self.say(str(e))
                    return str(e)
        reply = self._fallback(text)
        if reply is not None:
            return reply
        if skip_msg:
            self.say(skip_msg)
            return skip_msg
        hints = [re.sub(r"\{[^}]*\}", "…", h) for h in self.router.suggest(text)]
        reply = "Не поняла команду." + (" Похожее: " + "; ".join(hints) if hints else "")
        self.say(reply)
        return reply

    def _rank_ties(self, text: str, cands: list):
        """Если несколько плагинов подходят почти одинаково, выбираем того, чьи примеры ближе по смыслу."""
        if len(cands) < 2 or self.semantic is None or not self.config.get("semantic", True):
            return cands
        top = cands[0][1].score
        # смысл не должен ставить свободный «переведи {text}» впереди конкретного «переведи {n:int} {src:w}»
        typed = cands[0][1].typed
        group = []
        for c in cands:
            if top - c[1].score >= 0.03 or (typed and not c[1].typed):
                break
            group.append(c)
        if len(group) < 2:
            return cands
        try:
            sc = self.semantic.command_scores(text)
        except Exception:  # noqa: BLE001
            return cands
        group.sort(key=lambda c: -sc.get(id(c[0]), 0.0))      # sort устойчивый: при равенстве остаётся порядок по шаблонам
        return group + cands[len(group):]

    def _semantic_lookup(self, text: str):
        if self.semantic is None or not self.config.get("semantic", True):
            return None
        try:
            hit = self.semantic.search(text, self.config.get("semantic_threshold", 0.88),
                                       self.config.get("semantic_margin", 0.015))
        except Exception:  # noqa: BLE001
            return None
        if not hit:
            return None
        cmd, score = hit
        return cmd, f"≈ поняла как «{cmd.patterns[0].raw}» ({score:.2f})"
