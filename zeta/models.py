"""Модели Zeta: реестр, проверка наличия, скачивание с прогрессом.

Ничего не скачивается без согласия пользователя: интерфейс (GUI/CLI) сначала
спрашивает, затем вызывает `download()`. Все модели лежат в папке `models/`.
"""
from __future__ import annotations

import os
import shutil
import tarfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests

from .core import ROOT

MODELS_DIR = ROOT / "models"
HEADERS = {"User-Agent": "zeta-assistant"}
CONNECTIONS = 12
PARALLEL_FROM = 20 * 1024 * 1024      # файлы от 20 МБ качаем кусками
Progress = Callable[[int, int], None]  # (скачано байт, всего байт; всего=0 — неизвестно)


class Cancelled(Exception):
    pass


@dataclass
class ModelSpec:
    id: str
    title: str
    size_mb: int
    kind: str                      # zip | tar | files | hf
    check: str                     # путь (внутри models/), по которому определяем «установлено»
    url: str = ""                  # для zip / tar
    extract_to: str = ""            # для tar: подпапка внутри models/
    files: dict = field(default_factory=dict)   # для files: {имя файла: url}
    repo: str = ""                 # для hf


_E5 = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main"
MODELS: dict[str, ModelSpec] = {
    "vosk-ru": ModelSpec(
        "vosk-ru", "Распознавание речи Vosk (русский, small)", 46, "zip", "vosk-model-small-ru-0.22",
        url="https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"),
    "e5-small": ModelSpec(
        "e5-small", "Семантический поиск multilingual-e5-small (ONNX)", 135, "files", "e5-small/model_quantized.onnx",
        files={"e5-small/model_quantized.onnx": f"{_E5}/onnx/model_quantized.onnx",
               "e5-small/tokenizer.json": f"{_E5}/tokenizer.json"}),
}
_ASR = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"
GIGAAM_DIR = "asr/sherpa-onnx-nemo-transducer-punct-giga-am-v3-russian-2025-12-16"
STREAM_DIR = "asr/sherpa-onnx-streaming-zipformer-small-ru-vosk-int8-2025-08-16"
MODELS["asr-gigaam"] = ModelSpec(
    "asr-gigaam", "Распознавание речи GigaAM v3 (русский, высокая точность)", 162, "tar", f"{GIGAAM_DIR}/tokens.txt",
    url=f"{_ASR}/{GIGAAM_DIR.split('/')[1]}.tar.bz2", extract_to="asr")
MODELS["asr-stream"] = ModelSpec(
    "asr-stream", "Текст на лету во время речи (потоковая модель)", 23, "tar", f"{STREAM_DIR}/tokens.txt",
    url=f"{_ASR}/{STREAM_DIR.split('/')[1]}.tar.bz2", extract_to="asr")
MODELS["asr-vad"] = ModelSpec(
    "asr-vad", "Определение начала и конца речи (Silero VAD)", 1, "files", "asr/silero_vad.onnx",
    files={"asr/silero_vad.onnx": f"{_ASR}/silero_vad.onnx"})
ASR_MODELS = ("asr-gigaam", "asr-stream", "asr-vad")

_VOICES = {"irina": "Ирина (женский)", "denis": "Денис (мужской)", "dmitri": "Дмитрий (мужской)", "ruslan": "Руслан (мужской)"}
for _v, _t in _VOICES.items():   # нейросетевые голоса Piper (через sherpa-onnx), ~64 МБ каждый
    MODELS[f"tts-{_v}"] = ModelSpec(
        f"tts-{_v}", f"Голос «{_t}» — естественная озвучка (Piper)", 64, "tar", f"tts/vits-piper-ru_RU-{_v}-medium/tokens.txt",
        url=f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-{_v}-medium.tar.bz2",
        extract_to="tts")
for _n, _mb in (("tiny", 75), ("base", 145), ("small", 465)):
    MODELS[f"whisper-{_n}"] = ModelSpec(f"whisper-{_n}", f"Распознавание речи Whisper {_n}", _mb, "hf",
                                        f"whisper-{_n}/model.bin", repo=f"Systran/faster-whisper-{_n}")


def path(model_id: str) -> Path:
    """Путь к «главному» файлу/папке модели."""
    return MODELS_DIR / MODELS[model_id].check


def installed(model_id: str) -> bool:
    return path(model_id).exists()


# ---------- низкоуровневое скачивание ----------
def _head_size(url: str) -> int:
    try:
        r = requests.head(url, headers=HEADERS, allow_redirects=True, timeout=15)
        return int(r.headers.get("Content-Length", 0))
    except Exception:  # noqa: BLE001
        return 0


def download_file(url: str, dest: Path, progress: Progress | None = None, cancel: threading.Event | None = None,
                  base: int = 0, total: int = 0) -> None:
    """Скачивание в dest.part, проверка размера, атомарное переименование.
    Большие файлы — несколькими соединениями с докачкой оборвавшихся кусков (GitHub отдаёт одно соединение медленно)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        size, ranges = _probe(url)
        if ranges and size >= PARALLEL_FROM:
            _download_parts(url, part, size, progress, cancel, base, total)
            os.replace(part, dest)
            return
        with requests.get(url, headers=HEADERS, stream=True, timeout=30, allow_redirects=True) as r:
            r.raise_for_status()
            expected = int(r.headers.get("Content-Length", 0))
            done = 0
            with part.open("wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(base + done, total or expected)
            if expected and done != expected:
                raise IOError(f"файл скачан не полностью ({done} из {expected} байт)")
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def safe_extract_tar(tar_path: Path, target: Path) -> None:
    """Распаковка tar.* с защитой от выхода за пределы папки и от ссылок."""
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with tarfile.open(tar_path) as t:
        for m in t.getmembers():
            if not (root / m.name).resolve().is_relative_to(root) or m.issym() or m.islnk() or m.isdev():
                raise ValueError(f"небезопасный элемент в архиве: {m.name}")
        t.extractall(root)


def _probe(url: str) -> tuple[int, bool]:
    """-> (размер файла, поддерживает ли сервер скачивание кусками)."""
    try:
        r = requests.head(url, headers=HEADERS, allow_redirects=True, timeout=15)
        return int(r.headers.get("Content-Length", 0)), r.headers.get("Accept-Ranges", "").lower() == "bytes"
    except Exception:  # noqa: BLE001
        return 0, False


def _download_parts(url: str, part: Path, size: int, progress, cancel, base: int, total: int) -> None:
    with part.open("wb") as f:
        f.truncate(size)
    done = [0]
    lock = threading.Lock()
    failed = threading.Event()

    def segment(start: int, end: int) -> None:
        pos, attempts = start, 0
        with part.open("r+b") as f:
            while pos <= end:
                if failed.is_set():
                    return
                before = pos
                try:
                    headers = {**HEADERS, "Range": f"bytes={pos}-{end}"}
                    with requests.get(url, headers=headers, stream=True, timeout=30, allow_redirects=True) as r:
                        if r.status_code != 206:
                            raise IOError(f"сервер не отдал кусок файла (HTTP {r.status_code})")
                        for chunk in r.iter_content(64 * 1024):
                            if cancel is not None and cancel.is_set():
                                raise Cancelled()
                            chunk = chunk[:end - pos + 1]
                            f.seek(pos)
                            f.write(chunk)
                            pos += len(chunk)
                            with lock:
                                done[0] += len(chunk)
                                if progress:
                                    progress(base + done[0], total or size)
                except Cancelled:
                    failed.set()
                    raise
                except Exception:
                    attempts = 0 if pos > before else attempts + 1     # пока данные идут — не сдаёмся
                    if attempts >= 5:
                        failed.set()
                        raise
                    time.sleep(1 + attempts)

    step = -(-size // CONNECTIONS)
    with ThreadPoolExecutor(max_workers=CONNECTIONS) as pool:
        jobs = [pool.submit(segment, a, min(a + step, size) - 1) for a in range(0, size, step)]
        errors = [j.exception() for j in jobs]
    for kind in (Cancelled, Exception):
        for e in errors:
            if isinstance(e, kind):
                raise e
    if done[0] != size:
        raise IOError(f"файл скачан не полностью ({done[0]} из {size} байт)")


def safe_extract(zip_path: Path, target: Path) -> None:
    """Распаковка zip с защитой от выхода за пределы папки (zip-slip)."""
    target = target.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for m in z.namelist():
            if not (target / m).resolve().is_relative_to(target):
                raise ValueError(f"небезопасный путь в архиве: {m}")
        z.extractall(target)


def download(model_id: str, progress: Progress | None = None, cancel: threading.Event | None = None) -> Path:
    spec = MODELS[model_id]
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if spec.kind == "zip":
        zpath = MODELS_DIR / (model_id + ".zip")
        try:
            download_file(spec.url, zpath, progress, cancel)
            top = MODELS_DIR / spec.check
            try:
                safe_extract(zpath, MODELS_DIR)
            except BaseException:
                shutil.rmtree(top, ignore_errors=True)
                raise
        finally:
            zpath.unlink(missing_ok=True)
    elif spec.kind == "tar":
        tpath = MODELS_DIR / (model_id + ".tar.bz2")
        dest = MODELS_DIR / spec.extract_to
        try:
            download_file(spec.url, tpath, progress, cancel)
            safe_extract_tar(tpath, dest)
        finally:
            tpath.unlink(missing_ok=True)
    elif spec.kind == "files":
        sizes = [_head_size(u) for u in spec.files.values()]
        total, base = sum(sizes), 0
        for (rel, url), size in zip(spec.files.items(), sizes):
            download_file(url, MODELS_DIR / rel, progress, cancel, base, total)
            base += size
    elif spec.kind == "hf":
        from huggingface_hub import snapshot_download  # прогресс недоступен -> (0, 0)
        if progress:
            progress(0, 0)
        snapshot_download(spec.repo, local_dir=str(MODELS_DIR / f"whisper-{model_id.split('-', 1)[1]}"))
    if not installed(model_id):
        raise IOError(f"после скачивания не найден {path(model_id)}")
    return path(model_id)


def fmt_size(mb: int) -> str:
    return f"{mb} МБ"


# ---------- консольный режим ----------
def cli_ensure(ids: list[str], skip: list[str] | None = None) -> list[str]:
    """Спрашивает в консоли и скачивает недостающее. -> список скачанных id."""
    missing = [i for i in ids if not installed(i) and i not in (skip or [])]
    if not missing:
        return []
    print("Не хватает моделей:")
    for i in missing:
        print(f"  • {MODELS[i].title} — {fmt_size(MODELS[i].size_mb)}")
    if input("Скачать сейчас? [y/N] ").strip().lower() not in {"y", "yes", "д", "да"}:
        return []
    got = []
    for i in missing:
        def prog(d, t, title=MODELS[i].title):
            print(f"\r  {title}: {d / 1e6:.0f}/{t / 1e6:.0f} МБ" if t else f"\r  {title}: …", end="", flush=True)
        try:
            download(i, prog)
            got.append(i)
            print()
        except Exception as e:  # noqa: BLE001
            print(f"\n  ошибка: {e}")
    return got
