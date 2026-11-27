"""Долговременная память ассистента: что он знает о пользователе (профиль) и о чём его просили помнить (факты).

Хранится в data/memory.json и переживает перезапуски. Это не «контекст диалога» (там последние команды),
а то, что ассистент помнит о вас всегда: имя, город, предпочтения, заметки «запомни, что …».
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from .parser import normalize, similarity

STOP = {"что", "где", "мои", "мой", "моя", "мое", "про", "о", "об", "обо", "это", "у", "я", "ты", "в", "на", "и", "а", "с", "по",
        "для", "как", "какой", "ли", "лежат", "лежит", "находится", "меня", "мне", "мною"}
PROFILE_LABELS = {"name": "Имя", "city": "Город", "birthday": "День рождения", "age": "Возраст"}
KINDS = ("fact", "like", "dislike")


def _tokens(s: str) -> list[str]:
    return [t for t in normalize(s).split() if t not in STOP and len(t) > 1]


def score(query: str, fact: str) -> float:
    """Доля слов запроса, найденных в факте (с поправкой на падежи: сравнение по началу слова)."""
    qt, ft = _tokens(query), _tokens(fact)
    if not qt:
        return 0.0
    hits = sum(1 for q in qt if any(similarity(q, f) >= 0.78 or (min(len(q), len(f)) >= 4 and q[:4] == f[:4]) for f in ft))
    return hits / len(qt)


class Memory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.on_change: Callable[[], None] | None = None
        self.profile: dict[str, str] = {}
        self.facts: list[dict] = []
        self._load()

    # ---------- хранение ----------
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        except (OSError, ValueError):
            data = {}
        self.profile = {k: str(v) for k, v in (data.get("profile") or {}).items() if k in PROFILE_LABELS and v}
        self.facts = [f for f in (data.get("facts") or []) if isinstance(f, dict) and f.get("text")]

    def _save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"profile": self.profile, "facts": self.facts}, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        if self.on_change:
            self.on_change()

    # ---------- профиль ----------
    def get(self, key: str, default: str | None = None) -> str | None:
        return self.profile.get(key, default)

    def set(self, key: str, value: str) -> None:
        if key not in PROFILE_LABELS:
            raise ValueError(f"неизвестное поле профиля: {key}")
        with self._lock:
            value = str(value).strip()[:80]
            if value:
                self.profile[key] = value
            else:
                self.profile.pop(key, None)
            self._save()

    # ---------- факты ----------
    def add(self, text: str, kind: str = "fact") -> dict:
        text = " ".join(str(text).split())[:300]
        if not text:
            raise ValueError("пустой факт")
        with self._lock:
            for f in self.facts:                      # дубликат не копим — освежаем время
                if normalize(f["text"]) == normalize(text) and f.get("kind") == kind:
                    f["ts"] = time.time()
                    self._save()
                    return f
            fact = {"id": uuid.uuid4().hex[:8], "text": text, "kind": kind if kind in KINDS else "fact", "ts": time.time()}
            self.facts.append(fact)
            del self.facts[:-500]
            self._save()
            return fact

    def delete(self, fact_id: str) -> bool:
        with self._lock:
            n = len(self.facts)
            self.facts = [f for f in self.facts if f["id"] != fact_id]
            changed = len(self.facts) != n
            if changed:
                self._save()
            return changed

    def delete_many(self, ids: list[str]) -> int:
        with self._lock:
            keep = [f for f in self.facts if f["id"] not in set(ids)]
            n = len(self.facts) - len(keep)
            if n:
                self.facts = keep
                self._save()
            return n

    def clear(self, profile: bool = True, facts: bool = True) -> None:
        with self._lock:
            if profile:
                self.profile = {}
            if facts:
                self.facts = []
            self._save()

    def search(self, query: str, limit: int = 3) -> list[dict]:
        scored = sorted(((score(query, f["text"]), f) for f in self.facts), key=lambda x: (-x[0], -x[1].get("ts", 0)))
        return [f for s, f in scored if s >= 0.5][:limit]

    def by_kind(self, kind: str) -> list[dict]:
        return [f for f in self.facts if f.get("kind") == kind]

    def recent(self, n: int = 6) -> list[dict]:
        return sorted(self.facts, key=lambda f: -f.get("ts", 0))[:n]

    def info(self) -> dict:
        return {"profile": dict(self.profile), "facts": sorted(self.facts, key=lambda f: -f.get("ts", 0))}

    def summary(self) -> str:
        lines = [f"{PROFILE_LABELS[k]}: {v}" for k, v in self.profile.items()]
        lines += [("♥ " if f["kind"] == "like" else "✕ " if f["kind"] == "dislike" else "• ") + f["text"] for f in self.recent(8)]
        return "\n".join(lines)
