"""Настройка микрофона под ваш голос: замер шума и громкости, выбор драйвера и обработки.

    python tools/mic_setup.py              # интерактивно: прочитайте фразы вслух
    python tools/mic_setup.py --simulate   # проверка самого инструмента на синтетической речи, микрофон не нужен

Всё происходит на этом компьютере. Записи держатся только в памяти и никуда не сохраняются; в
data/mic_setup_report.json пишутся цифры и распознанный текст прочитанных фраз.
"""
from __future__ import annotations

import argparse
import json
import queue
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np

from bench_asr import canon_words, intent, same_intent, word_errors
from zeta import asr
from zeta.core import Assistant, load_config, save_config

SR = asr.SAMPLE_RATE
REPORT = ROOT / "data" / "mic_setup_report.json"
PHRASES = [
    "открой блокнот", "который час", "громкость пятьдесят", "поставь таймер на пять минут",
    "сколько будет двенадцать умножить на пять", "запиши купить молоко и хлеб", "найди погоду в москве",
    "открой последний скачанный файл", "сделай скриншот", "сверни все окна", "следующий трек", "заряд батареи",
    "открой дискорд", "открой телеграм", "найди в ютубе смешные котики", "напомни через десять минут позвонить маме",
    "будильник на семь тридцать", "переведи пять километров в мили",
]
DEFAULT = ("", "none")


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0


def db(value: float) -> float:
    return round(20 * float(np.log10(max(value, 1e-6))), 1)


# ============================ запись ============================
class Capture:
    """Слушает все варианты одного микрофона одновременно, чтобы сравнивать их на одной и той же фразе."""

    def __init__(self, devices: list[str]) -> None:
        self.mics, self.queues = {}, {}
        for device in devices:
            mic = asr.Microphone(device=device)
            try:
                if device:                                   # без отката на устройство по умолчанию: он исказил бы сравнение
                    import sounddevice as sd
                    sd.check_input_settings(samplerate=SR, channels=1, dtype="float32", **asr.stream_args(device))
                mic.start()
            except Exception as e:  # noqa: BLE001
                print(f"  пропускаю {device}: {e}")
                continue
            self.mics[device] = mic
        if not self.mics:
            raise SystemExit("Не удалось открыть ни один микрофон. Проверьте: Параметры → Конфиденциальность → Микрофон.")

    def record(self, is_speech=None, seconds: float = 12.0, tail: float = 1.0) -> dict[str, np.ndarray]:
        """Пишет до паузы `tail` после речи (или ровно `seconds`, если is_speech не задан)."""
        queues = {d: m.subscribe(preroll=True) for d, m in self.mics.items()}
        chunks: dict[str, list] = {d: [] for d in queues}
        lead = next(iter(queues))
        start, spoke, silence = time.monotonic(), False, 0.0
        while time.monotonic() - start < seconds:
            try:
                chunk = queues[lead].get(timeout=0.2)
            except queue.Empty:
                continue
            chunks[lead].append(chunk)
            if is_speech:
                if is_speech(chunk):
                    spoke, silence = True, 0.0
                else:
                    silence += len(chunk) / SR
                if spoke and silence >= tail:
                    break
        for d, q in queues.items():
            self.mics[d].unsubscribe(q)
            while not q.empty():
                chunks[d].append(q.get_nowait())
        return {d: np.concatenate(c) if c else np.zeros(0, np.float32) for d, c in chunks.items()}

    def close(self) -> None:
        for mic in self.mics.values():
            mic.stop()


def candidates() -> list[str]:
    """Варианты ТОГО ЖЕ микрофона, что выбран в Windows по умолчанию, через разные драйверы (+ сам «по умолчанию»)."""
    import sounddevice as sd
    default = sd.query_devices(kind="input")["name"][:31]
    return [""] + [m["id"] for m in asr.list_mics() if m["name"][:31] == default]


def title(device: str) -> str:
    return device.replace("|", " — ") if device else "по умолчанию (как сейчас)"


# ============================ громкость Windows ============================
def windows_volume():
    """Регулятор уровня записи Windows (устройство по умолчанию) или None."""
    try:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        interface = AudioUtilities.GetMicrophone().Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        # QueryInterface, а не ctypes.cast: cast не увеличивает счётчик ссылок и объект освобождался дважды
        return interface.QueryInterface(IAudioEndpointVolume)
    except Exception:  # noqa: BLE001
        return None


def ask(question: str) -> bool:
    return input(f"{question} [д/н]: ").strip().lower() in ("д", "да", "y", "yes", "l")


def advise_level(peak: float, speech: float) -> int:
    """-1 убавить, +1 прибавить, 0 уровень хороший."""
    if peak >= 0.97:
        return -1
    if peak < 0.25 and speech < 0.04:
        return 1
    return 0


def tune_volume(capture: Capture, engine) -> dict:
    volume = windows_volume()
    before = round(volume.GetMasterVolumeLevelScalar() * 100) if volume else None
    print(f"\n2. Уровень записи. Сейчас в Windows: {f'{before}%' if volume else 'не удалось прочитать'}")
    info: dict = {"volume_before": before}
    for _ in range(4):
        input("   Нажмите Enter и скажите обычным голосом, как будете говорить всегда: «раз, два, три, четыре, пять» ")
        audio = next(iter(capture.record(engine.speech_detector()).values()))
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        frames = [rms(audio[i:i + asr.BLOCK]) for i in range(0, len(audio), asr.BLOCK)]
        speech = float(np.percentile(frames, 85)) if frames else 0.0
        info.update(peak_db=db(peak), speech_db=db(speech))
        step = advise_level(peak, speech)
        print(f"   пик {db(peak)} дБ, речь {db(speech)} дБ — " +
              ("перегруз, звук искажается" if step < 0 else "тихо" if step > 0 else "уровень хороший"))
        if not step or not volume:
            break
        now = volume.GetMasterVolumeLevelScalar()
        new = min(1.0, max(0.05, now + (0.15 if step > 0 else -0.15)))
        if abs(new - now) < 0.01 or not ask(f"   Изменить уровень записи Windows {now * 100:.0f}% → {new * 100:.0f}%?"):
            break
        volume.SetMasterVolumeLevelScalar(new, None)
    if volume:
        info["volume_after"] = round(volume.GetMasterVolumeLevelScalar() * 100)
    return info


# ============================ оценка ============================
def evaluate(takes: list[tuple[str, dict]], transcribe, assistant) -> list[dict]:
    """takes: [(фраза, {устройство: звук})] → таблица по всем сочетаниям «драйвер + обработка», лучшие сверху."""
    refs = {p: intent(assistant, p) for p, _ in takes}
    rows = []
    for device in takes[0][1]:
        for mode in asr.MIC_FILTERS:
            ok = errors = words = 0
            misses = []
            for phrase, audio in takes:
                text = transcribe(asr.apply_filter(audio[device], mode))
                ref, hyp = canon_words(phrase), canon_words(asr.clean_transcript(text))
                good = same_intent(refs[phrase], intent(assistant, text))
                ok += good
                errors += word_errors(ref, hyp)
                words += len(ref)
                if not good:
                    misses.append([phrase, text])
            rows.append({"device": device, "filter": mode, "commands": ok, "total": len(takes),
                         "wer": round(errors / words * 100, 1), "misses": misses})
    rows.sort(key=lambda r: (-r["commands"], r["wer"], (r["device"], r["filter"]) != DEFAULT, r["filter"] != "none"))
    return rows


def choose(rows: list[dict]) -> dict:
    """Менять настройки стоит только при заметном выигрыше: на двух десятках фраз разница в одну — случайность."""
    base = next((r for r in rows if (r["device"], r["filter"]) == DEFAULT), None)
    best = rows[0]
    if base and best["commands"] - base["commands"] < 2 and base["wer"] - best["wer"] < 3:
        return base
    return best


# ============================ сценарий ============================
def simulate(count: int) -> list[tuple[str, dict]]:
    from bench_asr import synthesize
    from zeta.tts import NaturalSpeaker
    speaker = NaturalSpeaker("irina", 1.0)
    speaker.ready.wait(60)
    rng = np.random.default_rng(3)
    return [(p, {"": synthesize(speaker, p, 1.0, 15, rng)}) for p in PHRASES[:count]]


def interactive(engine) -> tuple[list[tuple[str, dict]], dict]:
    print("Настройка микрофона. Займёт 3–4 минуты. Закройте Zeta, выключите музыку и сядьте как обычно.\n"
          "Записи никуда не сохраняются.\n")
    capture = Capture(candidates())
    try:
        print("Сравниваю варианты:", *[f"  • {title(d)}" for d in capture.mics], sep="\n")
        input("\n1. Фоновый шум. Нажмите Enter и помолчите 4 секунды ")
        time.sleep(0.5)                                      # щелчок клавиши не считаем шумом
        for mic in capture.mics.values():
            mic._ring.clear()
        quiet = capture.record(seconds=4)
        info: dict = {"noise_db": {title(d): db(rms(a)) for d, a in quiet.items()}}
        print("   шум:", ", ".join(f"{v} дБ" for v in info["noise_db"].values()), "(тише −50 дБ — отлично, громче −35 дБ — шумно)")
        info.update(tune_volume(capture, engine))
        input(f"\n3. Сейчас по одной появятся {len(PHRASES)} фраз. Прочитайте каждую обычным голосом и замолчите.\n"
              "   Нажмите Enter, когда готовы ")
        takes = []
        for n, phrase in enumerate(PHRASES, 1):
            for attempt in (1, 2):
                time.sleep(0.8)
                for mic in capture.mics.values():
                    mic._ring.clear()
                print(f"\n   [{n}/{len(PHRASES)}]  {phrase.upper()}")
                audio = capture.record(engine.speech_detector())
                text = engine.recognizer.transcribe(next(iter(audio.values())))
                if text:
                    print(f"   услышала: {text}")
                    takes.append((phrase, audio))
                    break
                print("   ничего не услышала" + (", повторите" if attempt == 1 else ", пропускаю"))
        return takes, info
    finally:
        capture.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Настройка микрофона Zeta")
    parser.add_argument("--simulate", action="store_true", help="проверить инструмент на синтетической речи")
    args = parser.parse_args()
    print("Загружаю модели распознавания…")
    engine = asr.get_engine()
    if args.simulate:
        takes, info = simulate(5), {"simulated": True}
    else:
        takes, info = interactive(engine)
    if len(takes) < (3 if args.simulate else 8):
        raise SystemExit("Распознано слишком мало фраз для выводов. Проверьте микрофон и запустите ещё раз.")

    print("\nСравниваю варианты, около минуты…")
    assistant = Assistant(load_config(), out=lambda t: None)
    rows = evaluate(takes, engine.recognizer.transcribe, assistant)
    print(f"\n{'вариант':62s} {'обработка':10s} команды   ошибки в словах")
    for r in rows:
        print(f"{title(r['device']):62s} {r['filter']:10s} {r['commands']:>2}/{r['total']:<5} {r['wer']}%")
    best = choose(rows)
    print(f"\nЛучший вариант: {title(best['device'])}, обработка: {best['filter']} — "
          f"{best['commands']}/{best['total']} команд, ошибок в словах {best['wer']}%")
    for phrase, heard in best["misses"]:
        print(f"   не поняла: «{phrase}» → «{heard}»")

    if args.simulate:
        return
    applied = ask("\nПрименить этот вариант?")
    if applied:
        cfg = load_config()
        cfg["mic_device"], cfg["mic_filter"] = best["device"], best["filter"]
        save_config(cfg)
        print("Сохранено в config.json. Запустите Zeta заново.")
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps({**info, "applied": applied, "best": best, "rows": rows}, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(f"Отчёт: {REPORT}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nПрервано, настройки не менялись (кроме громкости, если вы это подтвердили).")
