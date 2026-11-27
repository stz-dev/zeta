"""Озвучка ответов.

NaturalSpeaker — нейросетевой голос (Piper через sherpa-onnx, офлайн): текст → «человеческий» вид (speechtext) →
фразы → синтез идёт на шаг впереди воспроизведения, поэтому первая фраза звучит почти сразу.
SystemSpeaker — запасной вариант: голос Windows (SAPI5) через pyttsx3.

Оба движка сообщают интерфейсу: on_state(True/False) — начали/закончили говорить, on_level(0..1) — громкость в
текущий момент (по ней анимируется сфера ассистента).
"""
from __future__ import annotations

import queue
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .speechtext import humanize, split_sentences

VOICES = {"irina": "Ирина", "denis": "Денис", "dmitri": "Дмитрий", "ruslan": "Руслан"}
PAUSE = {".": 0.28, "!": 0.28, "?": 0.3, "…": 0.35, ",": 0.12, ":": 0.2, ";": 0.18}


def voice_dir(voice: str) -> Path:
    from .models import MODELS_DIR
    return MODELS_DIR / "tts" / f"vits-piper-ru_RU-{voice}-medium"


def natural_available(voice: str) -> bool:
    """Есть ли и пакет sherpa-onnx, и файлы выбранного голоса."""
    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        return False
    return (voice_dir(voice) / "tokens.txt").exists()


class BaseSpeaker:
    def __init__(self, on_state: Callable[[bool], None] | None = None, on_level: Callable[[float], None] | None = None) -> None:
        self.on_state, self.on_level = on_state, on_level
        self.speaking = threading.Event()   # микрофон не слушает, пока Zeta говорит
        self.kind = "base"
        self._pending = 0
        self._lock = threading.Lock()

    def _begin(self) -> None:
        with self._lock:
            self._pending += 1
            if self._pending == 1:
                self.speaking.set()
                if self.on_state:
                    self.on_state(True)

    def _end(self) -> None:
        with self._lock:
            self._pending = max(0, self._pending - 1)
            if self._pending == 0:
                self.speaking.clear()
                if self.on_level:
                    self.on_level(0.0)
                if self.on_state:
                    self.on_state(False)

    def say(self, text: str) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class NaturalSpeaker(BaseSpeaker):
    def __init__(self, voice: str = "irina", speed: float = 1.0, on_state=None, on_level=None) -> None:
        super().__init__(on_state, on_level)
        self.kind = "natural"
        self.voice, self.speed = voice, speed
        self.ready = threading.Event()
        self.error: str | None = None
        self._q: queue.Queue = queue.Queue()
        self._epoch = 0
        self._gen = ThreadPoolExecutor(max_workers=1)   # синтез строго по одному: движок не потокобезопасен
        self._tts = None
        self._sr = 22050
        threading.Thread(target=self._run, daemon=True).start()

    # ---------- загрузка ----------
    def _load(self) -> None:
        import sherpa_onnx
        d = voice_dir(self.voice)
        onnx = next(d.glob("*.onnx"))
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(onnx), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data")),
                num_threads=2, provider="cpu"),
            max_num_sentences=1)
        self._tts = sherpa_onnx.OfflineTts(cfg)
        self._sr = self._tts.sample_rate
        self._tts.generate("Привет.", sid=0, speed=1.0)   # прогрев: первый вызов заметно медленнее

    def _run(self) -> None:
        try:
            self._load()
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.ready.set()
            while True:                                    # не копим очередь, но и не падаем
                item = self._q.get()
                if item is None:
                    return
                self._end()
        self.ready.set()
        while True:
            item = self._q.get()
            if item is None:
                return
            text, epoch = item
            try:
                if epoch == self._epoch:
                    self._speak(text, epoch)
            except Exception as e:  # noqa: BLE001
                self.error = str(e)
            finally:
                self._end()

    # ---------- воспроизведение ----------
    def _synth(self, sentence: str):
        import numpy as np
        audio = self._tts.generate(sentence, sid=0, speed=max(0.5, min(1.8, self.speed)))
        s = np.asarray(audio.samples, dtype=np.float32)
        if s.size:
            peak = float(abs(s).max())
            if peak > 0.01:
                s = s * min(3.0, 0.72 / peak)            # Piper звучит тихо — выравниваем до приятной громкости
        return s

    def _speak(self, text: str, epoch: int) -> None:
        import numpy as np
        import sounddevice as sd
        sentences = split_sentences(humanize(text))
        if not sentences:
            return
        futures = [self._gen.submit(self._synth, s) for s in sentences]
        stream = sd.OutputStream(samplerate=self._sr, channels=1, dtype="float32")
        stream.start()
        try:
            for sentence, fut in zip(sentences, futures):
                if epoch != self._epoch:
                    break
                samples = fut.result()
                pause = np.zeros(int(self._sr * PAUSE.get(sentence[-1:], 0.15)), dtype=np.float32)
                data = np.concatenate([samples, pause])
                step = int(self._sr * 0.04)                 # кусочки по 40 мс: уровень для анимации и мгновенная остановка
                for i in range(0, len(data), step):
                    if epoch != self._epoch:
                        break
                    chunk = data[i:i + step]
                    if self.on_level:
                        self.on_level(min(1.0, float((chunk ** 2).mean() ** 0.5) * 7))
                    stream.write(chunk.reshape(-1, 1))
        finally:
            for f in futures:
                f.cancel()
            try:
                stream.abort() if epoch != self._epoch else stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass

    # ---------- API ----------
    def say(self, text: str) -> None:
        if text and text.strip():
            self._begin()
            self._q.put((text, self._epoch))

    def stop(self) -> None:
        self._epoch += 1                                   # всё, что в очереди и играет сейчас, устаревает

    def set_speed(self, speed: float) -> None:
        self.speed = speed

    def close(self) -> None:
        self.stop()
        self._q.put(None)


class SystemSpeaker(BaseSpeaker):
    """Голос Windows через pyttsx3. Уровень для анимации имитируется по словам."""

    def __init__(self, speed: float = 1.0, on_state=None, on_level=None) -> None:
        super().__init__(on_state, on_level)
        self.kind = "system"
        self.speed = speed
        self.ready = threading.Event()
        self.error: str | None = None
        self._q: queue.Queue = queue.Queue()
        self._epoch = 0
        self._engine = None
        self._level = 0.0
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._ticker, daemon=True).start()

    def _run(self) -> None:
        try:
            import pyttsx3
            engine = pyttsx3.init()
            for v in engine.getProperty("voices"):
                if "russian" in v.name.lower() or "ru" in str(v.languages).lower() or "irina" in v.name.lower():
                    engine.setProperty("voice", v.id)
                    break
            engine.setProperty("rate", int(185 * self.speed))
            engine.connect("started-word", lambda name, location, length: setattr(self, "_level", random.uniform(0.45, 0.95)))
            self._engine = engine
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
        self.ready.set()
        while True:
            item = self._q.get()
            if item is None:
                return
            text, epoch = item
            try:
                if self._engine and epoch == self._epoch:
                    self._engine.setProperty("rate", int(185 * self.speed))
                    for s in split_sentences(humanize(text)):
                        if epoch != self._epoch:
                            break
                        self._engine.say(s)
                        self._engine.runAndWait()
            except Exception as e:  # noqa: BLE001
                self.error = str(e)
            finally:
                self._end()

    def _ticker(self) -> None:
        while True:
            time.sleep(0.04)
            if self.speaking.is_set():
                self._level *= 0.82
                if self.on_level:
                    self.on_level(self._level)

    def say(self, text: str) -> None:
        if text and text.strip():
            self._begin()
            self._q.put((text, self._epoch))

    def stop(self) -> None:
        self._epoch += 1
        try:
            if self._engine:
                self._engine.stop()
        except Exception:  # noqa: BLE001
            pass

    def set_speed(self, speed: float) -> None:
        self.speed = speed

    def close(self) -> None:
        self.stop()
        self._q.put(None)


def make_speaker(cfg: dict, on_state=None, on_level=None) -> BaseSpeaker:
    """Естественный голос, если он установлен и выбран; иначе — системный."""
    speed = float(cfg.get("tts_speed", 1.0))
    voice = cfg.get("tts_voice", "irina")
    if cfg.get("tts_engine", "natural") == "natural" and natural_available(voice):
        return NaturalSpeaker(voice, speed, on_state, on_level)
    return SystemSpeaker(speed, on_state, on_level)
