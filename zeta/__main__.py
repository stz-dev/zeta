"""Запуск:  python -m zeta [--voice] [--no-tts] [--wake] [--backend vosk|whisper]"""
from __future__ import annotations

import argparse
import sys
import threading

from .core import Assistant, load_config
from .parser import normalize, strip_wake_word


def main() -> None:
    ap = argparse.ArgumentParser(prog="zeta", description="Zeta — офлайн-ассистент для ПК")
    ap.add_argument("--voice", action="store_true", help="голосовое управление (микрофон)")
    ap.add_argument("--wake", action="store_true", help="в голосе реагировать только на фразы со словом «зета»")
    ap.add_argument("--no-tts", action="store_true", help="не озвучивать ответы")
    ap.add_argument("--backend", choices=["gigaam", "vosk", "whisper"], help="движок распознавания речи")
    ap.add_argument("--cli", action="store_true", help="консольный режим вместо окна")
    ap.add_argument("--check", action="store_true", help="загрузить плагины и записать итог в check.json (проверка сборки)")
    ap.add_argument("--tk", action="store_true", help="запасное окно на tkinter (классический интерфейс)")
    ap.add_argument("--no-window", action="store_true", help="только запустить сервер и напечатать адрес (для разработки)")
    ap.add_argument("--port", type=int, default=0, help="порт веб-интерфейса (по умолчанию случайный)")
    args = ap.parse_args()
    if args.check:
        import json
        from .core import ROOT
        a = Assistant(load_config(), out=lambda t: None)
        info = {"plugins": [p.name for p in a.all_plugins], "commands": len(a.router.commands), "errors": a.errors}
        try:
            import sherpa_onnx
            import sounddevice  # noqa: F401
            from .tts import natural_available
            info["tts"] = {"sherpa": sherpa_onnx.__version__, "voice_installed": natural_available("irina")}
        except Exception as e:  # noqa: BLE001
            info["tts"] = {"error": str(e)}
        (ROOT / "check.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    if not (args.cli or args.voice):
        if args.tk:
            from .gui import run_gui
            run_gui()
        else:
            if hasattr(sys.stdout, "reconfigure") and sys.stdout:
                sys.stdout.reconfigure(encoding="utf-8")
            from .web.launch import run_web
            run_web(no_window=args.no_window, port=args.port, tts=not args.no_tts)
        return

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    cfg = load_config()
    if args.backend:
        cfg["speech_backend"] = args.backend
    speaker = None
    if not args.no_tts and cfg.get("tts"):
        try:
            from .speech import Speaker
            speaker = Speaker()
        except Exception as e:  # noqa: BLE001
            print(f"[tts отключён: {e}]")
    from . import models
    want = ["e5-small"] if cfg.get("semantic", True) else []
    if args.voice:
        backend = cfg.get("speech_backend", "gigaam")
        want += (list(models.ASR_MODELS) if backend == "gigaam" else
                 ["whisper-" + cfg.get("whisper_model", "base")] if backend == "whisper" else ["vosk-ru"])
    models.cli_ensure(want, cfg.get("skip_download"))
    zeta = Assistant(cfg, speaker=speaker, out=lambda t: print(f"zeta> {t}"))
    try:
        from .semantic import try_enable
        if cfg.get("semantic", True) and try_enable(zeta):
            print("[смысловой поиск включён]")
    except Exception as e:  # noqa: BLE001
        print(f"[смысловой поиск недоступен: {e}]")
    for err in zeta.errors:
        print(f"[плагин не загружен] {err}")
    print(f"Zeta готова. Плагинов: {len(zeta.plugins)}, команд: {len(zeta.router.commands)}. "
          f"Скажи/напиши «помощь». Выход: exit")

    if args.voice:
        from .speech import make_listener
        listener = make_listener(cfg)
        print("Слушаю микрофон... (Ctrl+C — выход)")
        try:
            for kind, text in listener.listen(threading.Event()):
                if kind == "level":
                    continue
                if kind == "partial":
                    print(f"\r... {text}", end="", flush=True)
                    continue
                print(f"\r🎤 {text}" + " " * 20)
                if args.wake and not strip_wake_word(normalize(text))[1]:
                    continue
                zeta.handle(text)
                print(f"   ({zeta.last_latency_ms:.1f} мс на парсинг+выполнение)")
        except KeyboardInterrupt:
            pass
        return

    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line.lower() in {"exit", "quit", "выход"}:
            break
        if line:
            zeta.handle(line)
            if hasattr(zeta, "last_latency_ms"):
                print(f"   ({zeta.last_latency_ms:.2f} мс)")


if __name__ == "__main__":
    main()
