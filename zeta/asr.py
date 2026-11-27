"""Быстрое и точное распознавание речи (офлайн, CPU).

Три модели (sherpa-onnx):
  GigaAM v3 (transducer, с пунктуацией) — финальный текст, высокая точность на русском;
  потоковый zipformer (23 МБ)           — черновой текст «на лету», пока человек говорит;
  Silero VAD (0,6 МБ)                   — где в звуке есть речь.

Режимы:
  удержание клавиши (HoldSession) — микрофон уже «тёплый», есть пред-буфер (первый слог не теряется), а при паузе
      фраза распознаётся заранее: к моменту отпускания клавиши ответ часто уже готов;
  свободные руки (GigaListener)   — конец фразы определяет VAD по паузе.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
BLOCK = 512                     # 32 мс — окно Silero VAD
EDGE_PAD = 0.4                  # тишина по краям фразы (подобрано замером)
PREROLL = 0.4                   # сек звука ДО нажатия клавиши, которые добавляются к фразе
SPEC_PAUSE = 0.15               # пауза, после которой начинаем распознавать заранее
HOLD_VAD_SILENCE = 0.1          # столько тишины VAD ещё считает речью в режиме удержания
HANDS_FREE_SILENCE = 0.45       # пауза, завершающая фразу в режиме «свободные руки»
MIN_HOLD = 0.25                 # более короткое нажатие считаем случайным
FILLERS = re.compile(r"(?<!\w)(пожалуйста|плиз|э+м*|м{2,}|эм+)(?!\w)", re.IGNORECASE)


def default_threads() -> int:
    """По замерам (tools/bench_asr.py) половины физических ядер хватает: больше потоков не ускоряет короткие фразы."""
    return max(1, min(4, (os.cpu_count() or 4) // 4))


_UNITS = {"км": "километров", "см": "сантиметров", "мм": "миллиметров", "м": "метров", "кг": "килограмм", "мл": "миллилитров",
          "л": "литров", "мин": "минут", "сек": "секунд", "руб": "рублей"}


def _as_spoken(t: str) -> str:
    """GigaAM оформляет речь «по-письменному» (5 км, 7:30, 15%, YouTube) — возвращаем вид, понятный командам."""
    t = re.sub(r"(\d)\s*(" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")(?!\w)\.?(?=\s|[,!?]|$)",
               lambda m: f"{m.group(1)} {_UNITS[m.group(2)]}", t)
    t = re.sub(r"(\d)\s*%", r"\1 процентов", t)
    t = re.sub(r"(\d)\s*₽", r"\1 рублей", t)
    t = re.sub(r"(?<![\d:])(\d{1,2}):(\d{2})(?![\d:])", r"\1 \2", t)               # «будильник на 7:30»
    t = re.sub(r"(?<![\d,.])(\d{1,3}) (\d{3})(?![\d,.])", r"\1\2", t)                 # «2 000» → «2000»
    t = re.sub(r"(?i)(?<!\w)(в|на)\s+youtube(?!\w)", r"\1 ютубе", t)
    return re.sub(r"(?i)(?<!\w)youtube(?!\w)", "ютуб", t)


def clean_transcript(text: str) -> str:
    """Убирает то, что мешает разбору команды: «пожалуйста», «эм», лишние запятые и точку в конце."""
    t = FILLERS.sub(" ", _as_spoken(text))
    t = re.sub(r"\s*,(\s*,)+", ",", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;")
    return re.sub(r"[.…!?]+$", "", t).strip(" ,;")


MIC_FILTERS = ("none", "highpass", "normalize")


def apply_filter(samples: np.ndarray, mode: str) -> np.ndarray:
    """Необязательная обработка звука под конкретный микрофон; нужный режим выбирает tools/mic_setup.py замером.

    highpass  — срезает гул ниже ~80 Гц (вентилятор, стук по столу);
    normalize — подтягивает тихую запись по громкости (не больше чем в 10 раз).
    """
    x = np.asarray(samples, dtype=np.float32)
    if x.size == 0 or mode not in ("highpass", "normalize"):
        return x
    if mode == "normalize":
        peak = float(np.max(np.abs(x - x.mean())))
        return x if peak < 1e-4 else ((x - x.mean()) * min(10.0, 0.9 / peak)).astype(np.float32)
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(x.size, 1 / SAMPLE_RATE)
    spectrum *= np.clip((freqs - 60) / 40, 0, 1)                 # плавный переход 60…100 Гц
    return np.fft.irfft(spectrum, x.size).astype(np.float32)


def prepare(samples: np.ndarray) -> np.ndarray:
    """Подготовка звука: убрать постоянную составляющую и добавить тишину по краям.

    Усиление тихой записи СПЕЦИАЛЬНО не делаем: по замерам оно ухудшает распознавание (поднимает и шум),
    а тишина 0,4 с по краям помогает модели не терять первые и последние слова.
    """
    x = np.asarray(samples, dtype=np.float32)
    if x.size == 0:
        return x
    x = x - float(x.mean())
    pad = np.zeros(int(SAMPLE_RATE * EDGE_PAD), dtype=np.float32)
    return np.concatenate([pad, x, pad])


def _files(directory: Path) -> dict:
    out = {}
    for part in ("encoder", "decoder", "joiner"):
        found = sorted(directory.glob(f"*{part}*.onnx"), key=lambda p: ("int8" not in p.name, p.name))
        if not found:
            raise FileNotFoundError(f"Нет файла {part} в {directory}")
        out[part] = str(found[0])
    out["tokens"] = str(directory / "tokens.txt")
    return out


# ============================ модели ============================
class Recognizer:
    """GigaAM v3: целая фраза → текст. Потокобезопасен."""

    def __init__(self, directory: Path, threads: int = 0) -> None:
        import sherpa_onnx
        f = _files(directory)
        self.threads = threads or default_threads()
        self.mic_filter = "none"
        self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            f["encoder"], f["decoder"], f["joiner"], f["tokens"], num_threads=self.threads, model_type="nemo_transducer")
        self._lock = threading.Lock()
        self.transcribe(np.zeros(SAMPLE_RATE // 2, dtype=np.float32))     # прогрев: первый вызов в разы медленнее

    def transcribe(self, samples: np.ndarray) -> str:
        audio = prepare(apply_filter(samples, self.mic_filter))
        with self._lock:
            stream = self._rec.create_stream()
            stream.accept_waveform(SAMPLE_RATE, audio)
            self._rec.decode_stream(stream)
            return stream.result.text.strip()


class Streamer:
    """Черновой текст во время речи (потоковая модель)."""

    def __init__(self, directory: Path) -> None:
        import sherpa_onnx
        f = _files(directory)
        self._rec = sherpa_onnx.OnlineRecognizer.from_transducer(f["tokens"], f["encoder"], f["decoder"], f["joiner"], num_threads=1)

    def session(self):
        stream = self._rec.create_stream()

        def feed(chunk: np.ndarray) -> str:
            stream.accept_waveform(SAMPLE_RATE, chunk)
            while self._rec.is_ready(stream):
                self._rec.decode_stream(stream)
            return self._rec.get_result(stream).strip().lower()
        return feed


def make_vad(model: Path, min_silence: float = 0.2):
    """Silero VAD. -> объект VoiceActivityDetector."""
    import sherpa_onnx
    cfg = sherpa_onnx.VadModelConfig(
        silero_vad=sherpa_onnx.SileroVadModelConfig(model=str(model), threshold=0.4, min_silence_duration=min_silence,
                                                    min_speech_duration=0.08, window_size=BLOCK, max_speech_duration=25),
        sample_rate=SAMPLE_RATE)
    return sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=40)


class Engine:
    """Все модели вместе; загружается один раз и живёт, пока работает программа."""

    def __init__(self, threads: int = 0) -> None:
        from .models import MODELS_DIR, GIGAAM_DIR, STREAM_DIR
        self.recognizer = Recognizer(MODELS_DIR / GIGAAM_DIR, threads)
        stream_dir = MODELS_DIR / STREAM_DIR
        self.streamer = Streamer(stream_dir) if (stream_dir / "tokens.txt").exists() else None
        self.vad_path = MODELS_DIR / "asr" / "silero_vad.onnx"
        self.executor = ThreadPoolExecutor(max_workers=1)

    def speech_detector(self):
        """-> функция(chunk) -> bool: идёт ли сейчас речь."""
        vad = make_vad(self.vad_path, HOLD_VAD_SILENCE)

        def is_speech(chunk: np.ndarray) -> bool:
            vad.accept_waveform(chunk)
            while not vad.empty():
                vad.pop()
            return vad.is_speech_detected()
        return is_speech

    def session(self, **callbacks) -> "HoldSession":
        return HoldSession(self.recognizer.transcribe, self.speech_detector(), self.executor,
                           self.streamer.session() if self.streamer else None, **callbacks)


_engine: Engine | None = None
_engine_lock = threading.Lock()


def get_engine(threads: int = 0) -> Engine:
    global _engine
    with _engine_lock:
        if _engine is None or (threads and _engine.recognizer.threads != threads):
            _engine = Engine(threads)
        return _engine


# ============================ удержание клавиши ============================
class HoldSession:
    """Одна фраза «пока держат клавишу». feed() получает куски звука, finish() возвращает текст."""

    def __init__(self, transcribe, is_speech, executor, stream_feed=None, on_partial=None, on_level=None) -> None:
        self._transcribe, self._is_speech, self._executor, self._stream = transcribe, is_speech, executor, stream_feed
        self.on_partial, self.on_level = on_partial, on_level
        self.chunks: list[np.ndarray] = []
        self.samples = 0
        self.speech_end = 0          # позиция (в отсчётах), где последний раз была речь
        self.loudest = 0.0
        self._silence = 0
        self._spec = None            # (future, сколько отсчётов он покрывает)
        self._partial = ""
        self.used_speculation = False

    def feed(self, chunk: np.ndarray) -> None:
        self.chunks.append(chunk)
        self.samples += len(chunk)
        level = float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0.0
        self.loudest = max(self.loudest, level)
        if self.on_level:
            self.on_level(min(1.0, level * 8))
        if self._is_speech(chunk):
            self.speech_end, self._silence = self.samples, 0
        else:
            self._silence += len(chunk)
        if self._stream and self.on_partial:
            text = self._stream(chunk)
            if text and text != self._partial:
                self._partial = text
                self.on_partial(text)
        # пауза после речи — распознаём заранее, пока клавиша ещё нажата
        if (self.speech_end and self._silence >= SPEC_PAUSE * SAMPLE_RATE
                and (self._spec is None or self._spec[1] < self.speech_end) and (self._spec is None or self._spec[0].done())):
            audio = np.concatenate(self.chunks)
            self._spec = (self._executor.submit(self._transcribe, audio), self.samples)

    @property
    def quiet_for(self) -> float:
        """Сколько секунд назад закончилась речь (0 — пока говорят или речи ещё не было)."""
        return self._silence / SAMPLE_RATE if self.speech_end else 0.0

    def finish(self) -> str:
        if not self.chunks or (not self.speech_end and self.loudest < 0.006):
            return ""                                     # тишина — не гоняем модель и не выдумываем слова
        if self._spec and self.speech_end and self._spec[1] >= self.speech_end:
            self.used_speculation = True                  # после заранее распознанного куска речи не было
            return self._spec[0].result()
        return self._executor.submit(self._transcribe, np.concatenate(self.chunks)).result()


# ============================ микрофон ============================
HOST_APIS = ("MME", "Windows DirectSound", "Windows WASAPI")    # WDM-KS захватывает устройство монопольно — не берём
VIRTUAL_INPUTS = ("sound mapper", "переназначение", "первичный драйвер", "primary sound", "stereo mix", "стерео микшер")


def list_mics() -> list[dict]:
    """Настоящие устройства записи: [{id: «имя|драйвер», name, api, index}]. id не меняется при перезагрузке."""
    import sounddevice as sd
    apis = sd.query_hostapis()
    out = []
    for index, d in enumerate(sd.query_devices()):
        api = apis[d["hostapi"]]["name"]
        if d["max_input_channels"] < 1 or api not in HOST_APIS or any(v in d["name"].lower() for v in VIRTUAL_INPUTS):
            continue
        out.append({"id": f"{d['name']}|{api}", "name": d["name"], "api": api, "index": index})
    return out


def stream_args(device: str) -> dict:
    """Параметры sd.InputStream для сохранённого микрофона. Пусто или не найден — устройство по умолчанию."""
    if not device:
        return {}
    found = next((m for m in list_mics() if m["id"] == device), None)
    if not found:
        return {}
    args: dict = {"device": found["index"]}
    if found["api"] == "Windows WASAPI":
        import sounddevice as sd
        args["extra_settings"] = sd.WasapiSettings(auto_convert=True)   # чтобы Windows сама отдала 16 кГц
    return args


class Microphone:
    """Постоянно открытый поток 16 кГц с пред-буфером. Звук никуда не пишется: пока никто не слушает,
    в памяти лежат только последние доли секунды."""

    def __init__(self, preroll: float = PREROLL, device: str = "") -> None:
        self.device = device
        self._ring: deque = deque(maxlen=max(1, int(preroll * SAMPLE_RATE / BLOCK)))
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._stream = None

    @property
    def running(self) -> bool:
        return self._stream is not None

    def _callback(self, indata, frames=None, time_info=None, status=None) -> None:
        chunk = np.array(indata, dtype=np.float32).reshape(-1)
        with self._lock:
            self._ring.append(chunk)
            for q in self._subs:
                q.put(chunk)

    def start(self) -> None:
        if self._stream is None:
            import sounddevice as sd
            base = dict(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK, latency="low",
                        callback=self._callback)
            try:
                stream = sd.InputStream(**base, **stream_args(self.device))
                stream.start()
            except sd.PortAudioError:
                if not self.device:
                    raise
                stream = sd.InputStream(**base)          # выбранный микрофон занят или отключён — берём обычный
                stream.start()
            self._stream = stream

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            self._ring.clear()

    def subscribe(self, preroll: bool = True) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            if preroll:
                for c in self._ring:
                    q.put(c)
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)


# ============================ свободные руки ============================
class GigaListener:
    """Совместим с остальными движками: listen(stop) -> ('level'|'partial'|'final', значение)."""

    def __init__(self, threads: int = 0, mic: Microphone | None = None, device: str = "") -> None:
        self.engine = get_engine(threads)
        self.mic = mic or Microphone(device=device)

    def listen(self, stop: threading.Event):
        own = not self.mic.running
        self.mic.start()
        q = self.mic.subscribe(preroll=False)
        vad = make_vad(self.engine.vad_path, HANDS_FREE_SILENCE)
        feed = self.engine.streamer.session() if self.engine.streamer else None
        partial = ""
        try:
            while not stop.is_set():
                try:
                    chunk = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                yield "level", min(1.0, float(np.sqrt(np.mean(chunk ** 2))) * 8)
                vad.accept_waveform(chunk)
                if feed and vad.is_speech_detected():
                    text = feed(chunk)
                    if text and text != partial:
                        partial = text
                        yield "partial", text
                while not vad.empty():
                    segment = np.array(vad.front.samples, dtype=np.float32)
                    vad.pop()
                    text = clean_transcript(self.engine.recognizer.transcribe(segment))
                    feed = self.engine.streamer.session() if self.engine.streamer else None
                    partial = ""
                    if text:
                        yield "final", text
        finally:
            self.mic.unsubscribe(q)
            if own:
                self.mic.stop()


def timed(fn, *a):
    t = time.perf_counter()
    r = fn(*a)
    return r, time.perf_counter() - t
