"""Замер распознавания: точность понимания команд, ошибки в словах (WER) и задержка.

    python tools/bench_asr.py

Речь СИНТЕТИЧЕСКАЯ (голос Piper «Ирина», разные скорости и шум): цифры годятся для сравнения движков между собой,
на живом голосе и реальном микрофоне точность будет ниже.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np

from zeta import asr, models
from zeta.core import Assistant, load_config
from zeta.mathwords import MathError, calculate, read_number
from zeta.parser import normalize
from zeta.phonetic import phonetic
from zeta.parser import similarity
from zeta.tts import NaturalSpeaker

SR = asr.SAMPLE_RATE
PHRASES = [
    "открой блокнот", "открой калькулятор", "запусти диспетчер задач", "который час", "какая сегодня дата", "громкость пятьдесят",
    "прибавь громкость", "выключи звук", "поставь таймер на пять минут", "таймер на двадцать секунд",
    "напомни через десять минут позвонить маме", "сколько будет двенадцать умножить на пять", "посчитай сто двадцать плюс тридцать пять",
    "запиши купить молоко и хлеб", "добавь задачу полить цветы", "что в списке дел", "найди погоду в москве", "открой загрузки",
    "открой последний скачанный файл", "сделай скриншот", "сверни все окна", "переключи окно", "включи музыку", "следующий трек",
    "заблокируй компьютер", "заряд батареи", "сколько свободно на диске", "загрузка процессора", "привет", "как дела", "ты кто",
    "меня зовут иван", "запомни что ключи в синей сумке", "что ты обо мне знаешь", "переведи пять километров в мили",
    "потратил двести на кофе", "сколько дней до нового года", "расскажи шутку", "подбрось монетку", "открой дискорд",
    "открой телеграм", "открой фотошоп", "открой стим", "открой хром", "найди в ютубе смешные котики", "яркость семьдесят",
    "будильник на семь тридцать", "повтори", "отмени выключение",
]
CONDITIONS = [("чисто, обычный темп", 1.0, None), ("быстрая речь", 1.3, None), ("шум 15 дБ", 1.0, 15), ("тихо + шум 8 дБ", 1.1, 8)]


def resample(x: np.ndarray, src: int) -> np.ndarray:
    n = int(len(x) * SR / src)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def synthesize(speaker, text: str, speed: float, snr: float | None, rng) -> np.ndarray:
    speaker.speed = speed
    audio = resample(speaker._synth(text), speaker._sr)
    audio = np.concatenate([np.zeros(SR // 5, np.float32), audio, np.zeros(SR // 5, np.float32)])
    if snr is not None:
        power = float(np.mean(audio[np.abs(audio) > 0.01] ** 2))
        audio = audio + rng.normal(0, np.sqrt(power / 10 ** (snr / 10)), len(audio)).astype(np.float32)
        if snr < 10:
            audio = audio * 0.15                      # тихий микрофон
    return np.clip(audio, -1, 1).astype(np.float32)


def canon_words(text: str) -> list[str]:
    toks, out, i = normalize(text).split(), [], 0
    while i < len(toks):
        n = read_number(toks, i)
        if n:
            out.append(str(n[0]))
            i = n[1]
        else:
            out.append(toks[i])
            i += 1
    return out


def word_errors(ref: list[str], hyp: list[str]) -> int:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1]


def intent(a: Assistant, text: str):
    found = a.router.parse(asr.clean_transcript(text))
    return (found[0].func.__name__, found[1].args) if found else None


def same_intent(ref, hyp) -> bool:
    if ref is None or hyp is None or ref[0] != hyp[0] or ref[1].keys() != hyp[1].keys():
        return False
    for k, v in ref[1].items():
        h = hyp[1][k]
        if k == "expr":
            try:
                if calculate(v)[0] != calculate(h)[0]:
                    return False
            except MathError:
                return False
        elif k == "app":
            from zeta.phonetic import best_app
            if similarity(phonetic(v), phonetic(h)) < 0.82 and not best_app(v, [h]):
                return False
        elif k in ("src", "dst"):                 # «мили» и «миле» — одна и та же единица для конвертера
            unit = sys.modules["zeta_user_converter"]._unit
            if unit(v) is None or unit(v) != unit(h):
                return False
        elif isinstance(v, int):
            if v != h:
                return False
        elif similarity(" ".join(canon_words(str(v))), " ".join(canon_words(str(h)))) < 0.85:
            return False
    return True


def vosk_engine():
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    model = Model(str(models.path("vosk-ru")))

    def run(x):
        rec = KaldiRecognizer(model, SR)
        rec.AcceptWaveform((x * 32767).astype(np.int16).tobytes())
        return json.loads(rec.FinalResult()).get("text", "")
    return run


def main() -> None:
    speaker = NaturalSpeaker("irina", 1.0)
    speaker.ready.wait(60)
    rng = np.random.default_rng(7)
    data = [(c, p, synthesize(speaker, p, spd, snr, rng)) for c, spd, snr in CONDITIONS for p in PHRASES]
    total_audio = sum(len(x) for *_, x in data) / SR
    a = Assistant(load_config(), out=lambda t: None)
    refs = {p: intent(a, p) for p in PHRASES}
    broken = [p for p, r in refs.items() if r is None]
    assert not broken, f"эталонные фразы не разбираются: {broken}"
    print(f"фраз: {len(PHRASES)} x {len(CONDITIONS)} условий = {len(data)}, аудио {total_audio:.0f} с\n")

    print("— число потоков GigaAM —")
    gdir = models.MODELS_DIR / models.GIGAAM_DIR
    sample = [x for c, p, x in data[:20]]
    timings = {}
    for threads in (1, 2, 3, 4, 6, 8):
        rec = asr.Recognizer(gdir, threads)
        t = time.perf_counter()
        for x in sample:
            rec.transcribe(x)
        timings[threads] = (time.perf_counter() - t) / len(sample) * 1000
        print(f"  {threads} поток(ов): {timings[threads]:.0f} мс на фразу")
    best = min(timings, key=timings.get)
    print(f"  лучший вариант: {best}; по умолчанию программа берёт {asr.default_threads()}\n")

    engines = {}
    if models.installed("vosk-ru"):
        engines["Vosk small (было)"] = vosk_engine()
    stream = asr.Streamer(models.MODELS_DIR / models.STREAM_DIR)

    def run_stream(x):
        feed, text = stream.session(), ""
        for i in range(0, len(x), asr.BLOCK):
            text = feed(x[i:i + asr.BLOCK]) or text
        return feed(np.zeros(SR // 2, np.float32)) or text
    engines["потоковая zipformer (черновик)"] = run_stream
    giga = asr.Recognizer(gdir, 0)
    engines["GigaAM v3"] = giga.transcribe

    for name, fn in engines.items():
        stats = {c: [0, 0, 0, 0] for c, *_ in CONDITIONS}      # верно, всего, ошибки слов, слов
        lat, misses = [], []
        for cond, phrase, x in data:
            t = time.perf_counter()
            text = fn(x)
            lat.append((time.perf_counter() - t) * 1000)
            ref, hyp = canon_words(phrase), canon_words(asr.clean_transcript(text))
            ok = same_intent(refs[phrase], intent(a, text))
            s = stats[cond]
            s[0] += ok
            s[1] += 1
            s[2] += word_errors(ref, hyp)
            s[3] += len(ref)
            if not ok:
                misses.append((cond, phrase, text))
        ok = sum(s[0] for s in stats.values())
        wer = sum(s[2] for s in stats.values()) / sum(s[3] for s in stats.values()) * 100
        print(f"=== {name}")
        print(f"  команды поняты: {ok}/{len(data)} ({ok / len(data) * 100:.1f}%)   WER {wer:.1f}%   "
              f"время на фразу: медиана {np.median(lat):.0f} мс, 95% {np.percentile(lat, 95):.0f} мс")
        for cond, s in stats.items():
            print(f"    {cond:24s} {s[0]}/{s[1]}  WER {s[2] / s[3] * 100:.1f}%")
        for m in misses[:12]:
            print(f"    ✗ [{m[0]}] «{m[1]}» -> «{m[2]}»")
        print()

    print("— задержка «отпустил клавишу → текст готов» (звук подаётся в реальном времени) —")
    engine = asr.get_engine()
    for label, hold in (("отпустил сразу после последнего слова", 0.0), ("подержал ещё 0,4 с", 0.4)):
        lat, spec = [], 0
        for cond, phrase, x in data[:25]:
            voiced = np.nonzero(np.abs(x) > 0.02)[0]
            cut = min(len(x), voiced[-1] + int(hold * SR) + 1)
            audio = np.concatenate([x[:cut], np.zeros(max(0, int(hold * SR) - (len(x) - voiced[-1])), np.float32)])
            s = engine.session(on_partial=lambda t: None)
            start = time.perf_counter()
            for n, i in enumerate(range(0, len(audio), asr.BLOCK)):
                wait = start + n * asr.BLOCK / SR - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                s.feed(audio[i:i + asr.BLOCK])
            t = time.perf_counter()
            s.finish()
            lat.append((time.perf_counter() - t) * 1000)
            spec += s.used_speculation
        print(f"  {label}: медиана {np.median(lat):.0f} мс, 95% {np.percentile(lat, 95):.0f} мс (заранее готовых: {spec}/{len(lat)})")


if __name__ == "__main__":
    main()
