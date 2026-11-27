"""Голосовой ввод/вывод. Всё локально, без интернета.

Бэкенды STT:
  vosk    — потоковый (streaming): текст появляется пока говоришь, латентность
            после конца фразы ~50-150 мс на CPU. Лучший выбор для команд.
  whisper — faster-whisper (CTranslate2, int8): точнее на сложной речи,
            но обрабатывает фразу целиком (~0.2-0.8 с для tiny/base на CPU).
"""
from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

SAMPLE_RATE = 16000


def _rms16(data: bytes) -> float:
    """Уровень громкости 0..1 для блока int16 (для волны в интерфейсе)."""
    from array import array
    a = array("h", data)
    if not a:
        return 0.0
    return min(1.0, (sum(x * x for x in a) / len(a)) ** 0.5 / 32768 * 8)


class Speaker:
    """TTS в отдельном потоке (pyttsx3 -> системные голоса Windows SAPI5)."""

    def __init__(self) -> None:
        import pyttsx3
        self._q: queue.Queue[str | None] = queue.Queue()
        self.speaking = threading.Event()  # GUI игнорирует микрофон, пока Zeta говорит
        self._engine = None
        self._pyttsx3 = pyttsx3
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        engine = self._pyttsx3.init()
        for v in engine.getProperty("voices"):  # пытаемся взять русский голос
            if "russian" in v.name.lower() or "ru" in str(v.languages).lower() or "irina" in v.name.lower():
                engine.setProperty("voice", v.id)
                break
        engine.setProperty("rate", 190)
        while True:
            text = self._q.get()
            if text is None:
                return
            self.speaking.set()
            try:
                engine.say(text)
                engine.runAndWait()
            finally:
                self.speaking.clear()

    def say(self, text: str) -> None:
        self._q.put(text)


class VoskListener:
    device = ""

    def __init__(self, model_path: str) -> None:
        import sounddevice  # noqa: F401
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        if not Path(model_path).exists():
            raise FileNotFoundError(
                f"Нет модели Vosk: {model_path}\n"
                "Скачай vosk-model-small-ru-0.22 с https://alphacephei.com/vosk/models и распакуй в models/")
        self.rec = KaldiRecognizer(Model(model_path), SAMPLE_RATE)
        self.rec.SetWords(False)

    def listen(self, stop: threading.Event):
        """Генератор: ('partial', text) во время речи и ('final', text) по её окончании."""
        import sounddevice as sd
        q: queue.Queue[bytes] = queue.Queue()
        from .asr import stream_args
        with sd.RawInputStream(**stream_args(self.device), samplerate=SAMPLE_RATE, blocksize=1600, dtype="int16",
                               channels=1, callback=lambda d, *_: q.put(bytes(d))):
            last_partial = ""
            while not stop.is_set():
                try:
                    data = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                yield "level", _rms16(data)
                if self.rec.AcceptWaveform(data):
                    text = json.loads(self.rec.Result()).get("text", "")
                    last_partial = ""
                    if text:
                        yield "final", text
                else:
                    p = json.loads(self.rec.PartialResult()).get("partial", "")
                    if p and p != last_partial:
                        last_partial = p
                        yield "partial", p


class WhisperListener:
    """faster-whisper + простая энергетическая детекция конца фразы."""

    device = ""

    def __init__(self, model_name: str = "base", language: str = "ru") -> None:
        from faster_whisper import WhisperModel
        from .models import MODELS_DIR
        local = MODELS_DIR / f"whisper-{model_name}"
        if not (local / "model.bin").exists():  # никаких тихих скачиваний: сначала спрашивает интерфейс
            raise FileNotFoundError(f"Нет модели Whisper {model_name}: {local}")
        self.model = WhisperModel(str(local), device="cpu", compute_type="int8")
        self.language = language

    def listen(self, stop: threading.Event):
        import numpy as np
        import sounddevice as sd
        q: queue.Queue = queue.Queue()
        block = int(SAMPLE_RATE * 0.1)
        from .asr import stream_args
        with sd.InputStream(**stream_args(self.device), samplerate=SAMPLE_RATE, blocksize=block, dtype="float32",
                            channels=1, callback=lambda d, *_: q.put(d.copy().ravel())):
            buf, silence, speaking = [], 0, False
            while not stop.is_set():
                try:
                    chunk = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                level = float(np.sqrt(np.mean(chunk ** 2)))
                yield "level", min(1.0, level * 8)
                loud = level > 0.015
                if loud:
                    speaking, silence = True, 0
                elif speaking:
                    silence += 1
                if speaking:
                    buf.append(chunk)
                if speaking and silence >= 7:  # ~0.7 c тишины = конец команды
                    audio = np.concatenate(buf)
                    buf, silence, speaking = [], 0, False
                    segs, _ = self.model.transcribe(audio, language=self.language, beam_size=1,
                                                    vad_filter=True, condition_on_previous_text=False)
                    text = " ".join(s.text for s in segs).strip()
                    if text:
                        yield "final", text


def make_listener(cfg: dict, mic=None):
    backend = cfg.get("speech_backend", "gigaam")
    if backend == "gigaam":
        from .asr import GigaListener
        listener = GigaListener(int(cfg.get("asr_threads", 0)), mic, cfg.get("mic_device", ""))
        listener.engine.recognizer.mic_filter = cfg.get("mic_filter", "none")
        return listener
    if backend == "whisper":
        listener = WhisperListener(cfg.get("whisper_model", "base"), cfg.get("language", "ru"))
    else:
        from .core import ROOT
        listener = VoskListener(str(ROOT / cfg["vosk_model"]))
    listener.device = cfg.get("mic_device", "")
    return listener
