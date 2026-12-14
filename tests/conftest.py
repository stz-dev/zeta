"""Общие настройки тестов: никаких настоящих моделей распознавания и микрофона.

Контроллер при подключении окна сам грузит модели и открывает микрофон в фоне. В тестах это не нужно,
а завершение процесса посреди загрузки нативной библиотеки роняет интерпретатор.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _no_real_voice(monkeypatch):
    from zeta.controller import Controller
    monkeypatch.setattr(Controller, "prepare_voice", lambda self: None)
    monkeypatch.setenv("ZETA_OFFLINE", "1")          # плагин Gemini не должен ходить в сеть из тестов
