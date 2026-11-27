"""Семантический запасной уровень: фраза -> ближайший пример команды.

Если шаблоны ничего не нашли, фраза кодируется маленькой мультиязычной моделью
(multilingual-e5-small, ONNX int8, ~118 МБ) и сравнивается с примерами команд,
которые плагины перечисляют в `examples=[...]`. Обучение не нужно: новый плагин
просто даёт 5–10 примерных фраз. Эмбеддинги примеров кэшируются на диск.

Ограничение: только команды БЕЗ слотов (слоты нечего подставлять).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .parser import normalize


class Encoder:
    """multilingual-e5-small через onnxruntime + tokenizers."""

    def __init__(self, model_dir: Path, model_file: str = "model_quantized.onnx", threads: int = 2) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.enable_truncation(max_length=64)
        pad = self.tok.token_to_id("<pad>")
        self.tok.enable_padding(pad_id=1 if pad is None else pad, pad_token="<pad>")
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(model_dir / model_file), so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        encs = self.tok.encode_batch(["query: " + t for t in texts])  # префикс требуется моделью e5
        ids = np.array([e.ids for e in encs], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feeds["token_type_ids"] = np.zeros_like(ids)
        hidden = self.sess.run(None, feeds)[0]                     # (B, T, H)
        m = mask[..., None].astype(np.float32)
        emb = (hidden * m).sum(1) / np.maximum(m.sum(1), 1e-9)     # mean pooling
        return emb / np.maximum(np.linalg.norm(emb, axis=1, keepdims=True), 1e-9)


class SemanticIndex:
    def __init__(self, encoder, cache_path: Path | None = None) -> None:
        self.encoder = encoder
        self.cache_path = cache_path
        self.cmds: list = []
        self.mat = np.zeros((0, 1), dtype=np.float32)

    # ---------- кэш ----------
    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8")).hexdigest()

    def _load_cache(self) -> dict[str, np.ndarray]:
        if self.cache_path and self.cache_path.exists():
            try:
                z = np.load(self.cache_path, allow_pickle=False)
                return dict(zip(z["keys"].tolist(), z["vecs"]))
            except Exception:  # noqa: BLE001  битый кэш — просто пересчитаем
                pass
        return {}

    def _save_cache(self, cache: dict[str, np.ndarray]) -> None:
        if self.cache_path and cache:
            keys = np.array(list(cache.keys()))
            np.savez(self.cache_path, keys=keys, vecs=np.stack(list(cache.values())))

    # ---------- индекс ----------
    def build(self, commands) -> int:
        phrases, owners = [], []
        for cmd in commands:
            if getattr(cmd, "examples", None) and not cmd.has_slots:
                for ex in cmd.examples:
                    phrases.append(normalize(ex))
                    owners.append(cmd)
        cache = self._load_cache()
        missing = sorted({p for p in phrases if self._key(p) not in cache})
        if missing:
            for p, v in zip(missing, self.encoder.encode(missing)):
                cache[self._key(p)] = v.astype(np.float32)
            self._save_cache(cache)
        mat = np.stack([cache[self._key(p)] for p in phrases]) if phrases else np.zeros((0, 1), np.float32)
        self.cmds, self.mat = owners, mat  # подмена целиком: безопасно для параллельного search()
        return len(phrases)

    def command_scores(self, text: str) -> dict[int, float]:
        """Близость фразы к каждой команде с примерами: {id(cmd): сходство}. Нужна, чтобы разрешать ничьи между плагинами."""
        cmds, mat = self.cmds, self.mat
        if not len(cmds):
            return {}
        sims = mat @ self.encoder.encode([normalize(text)])[0]
        best: dict[int, float] = {}
        for c, s in zip(cmds, sims):
            if s > best.get(id(c), -1):
                best[id(c)] = float(s)
        return best

    def search(self, text: str, threshold: float = 0.88, margin: float = 0.015):
        """-> (Command, score) | None. Нужен и порог, и отрыв от второй по близости команды."""
        cmds, mat = self.cmds, self.mat
        if not len(cmds):
            return None
        q = self.encoder.encode([normalize(text)])[0]
        sims = mat @ q
        best: dict[int, float] = {}
        for c, s in zip(cmds, sims):
            if s > best.get(id(c), -1):
                best[id(c)] = float(s)
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        top_id, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else -1.0
        if top >= threshold and top - second >= margin:
            return next(c for c in cmds if id(c) == top_id), top
        return None


def try_enable(assistant) -> bool:
    """Подключает семантический уровень, если модель уже скачана. Тяжёлую часть вызывать не в UI-потоке."""
    from . import models
    if not models.installed("e5-small"):
        return False
    from .core import ROOT
    enc = Encoder(models.path("e5-small").parent)
    assistant.enable_semantic(enc, ROOT / "models" / "e5-small" / "examples_cache.npz")
    return True
