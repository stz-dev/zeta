"""Тесты менеджера загрузок (локальный HTTP-сервер, без интернета) и семантического слоя (заглушка-энкодер)."""
import http.server
import io
import sys
import threading
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pytest

from zeta import models
from zeta.core import Assistant, DEFAULT_CONFIG
from zeta.semantic import SemanticIndex


# ---------- загрузки ----------
@pytest.fixture()
def server(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    (root / "data.bin").write_bytes(b"x" * 1_000_000)
    with zipfile.ZipFile(root / "model.zip", "w") as z:
        z.writestr("mymodel/conf.txt", "ok")
    with zipfile.ZipFile(root / "evil.zip", "w") as z:
        z.writestr("../evil.txt", "bad")

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(root), **k)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_download_file_progress(server, tmp_path):
    seen = []
    models.download_file(f"{server}/data.bin", tmp_path / "out" / "d.bin", lambda d, t: seen.append((d, t)))
    assert (tmp_path / "out" / "d.bin").stat().st_size == 1_000_000
    assert seen[-1] == (1_000_000, 1_000_000)
    assert not list((tmp_path / "out").glob("*.part"))


def test_cancel_removes_part(server, tmp_path):
    ev = threading.Event()
    ev.set()
    with pytest.raises(models.Cancelled):
        models.download_file(f"{server}/data.bin", tmp_path / "d.bin", cancel=ev)
    assert not list(tmp_path.glob("d.bin*"))


def test_zip_extract_and_slip(server, tmp_path):
    models.download_file(f"{server}/model.zip", tmp_path / "m.zip")
    models.safe_extract(tmp_path / "m.zip", tmp_path / "dst")
    assert (tmp_path / "dst" / "mymodel" / "conf.txt").read_text() == "ok"
    models.download_file(f"{server}/evil.zip", tmp_path / "e.zip")
    with pytest.raises(ValueError):
        models.safe_extract(tmp_path / "e.zip", tmp_path / "dst2")
    assert not (tmp_path / "evil.txt").exists()


def test_registry_sane():
    assert {"vosk-ru", "e5-small", "whisper-base"} <= set(models.MODELS)
    assert not models.installed("whisper-small") or models.path("whisper-small").exists()


# ---------- семантика (заглушка: символьные триграммы) ----------
class FakeEncoder:
    DIM = 512

    def encode(self, texts):
        out = np.zeros((len(texts), self.DIM), np.float32)
        for i, t in enumerate(texts):
            t = f" {t} "
            for j in range(len(t) - 2):
                out[i, hash(t[j:j + 3]) % self.DIM] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


@pytest.fixture(scope="module")
def zeta(tmp_path_factory):
    a = Assistant(dict(DEFAULT_CONFIG), out=lambda *_: None)
    a.config.update(semantic_threshold=0.3, semantic_margin=0.02)  # шкала заглушки не такая, как у e5
    a.enable_semantic(FakeEncoder(), tmp_path_factory.mktemp("c") / "cache.npz")
    for cmd in a.router.commands:  # не нажимаем реальные медиа-клавиши и т.п.
        cmd.func = (lambda name: lambda ctx, **kw: f"ran:{name}")(cmd.func.__name__)
    return a


def test_index_only_slotless_with_examples(zeta):
    assert zeta.semantic.mat.shape[0] > 10
    assert all(not c.has_slots and c.examples for c in zeta.semantic.cmds)


def test_paraphrase_hits(zeta):
    assert zeta.handle("врубай музыку пожалуйста") == "ran:play_pause"
    assert zeta.handle("сделай погромче") == "ran:vol_up"


def test_semantic_disabled_in_config(zeta):
    zeta.config["semantic"] = False
    try:
        assert "Не поняла" in zeta.handle("врубай музыку пожалуйста")
    finally:
        zeta.config["semantic"] = True


def test_dangerous_not_reachable_semantically(zeta):
    # у lock/close нет examples -> по смыслу не вызываются
    assert not any(c.func.__name__ in ("lock", "close_app") for c in zeta.semantic.cmds)


def test_template_still_has_priority(zeta):
    assert zeta.handle("который час") == "ran:tell_time"


def test_cache_roundtrip(tmp_path):
    a = Assistant(dict(DEFAULT_CONFIG), out=lambda *_: None)
    calls = []

    class Counting(FakeEncoder):
        def encode(self, texts):
            calls.append(len(texts))
            return super().encode(texts)

    idx = SemanticIndex(Counting(), tmp_path / "c.npz")
    idx.build(a.router.commands)
    first = sum(calls)
    calls.clear()
    SemanticIndex(Counting(), tmp_path / "c.npz").build(a.router.commands)
    assert first > 0 and sum(calls) == 0  # второй раз всё из кэша
