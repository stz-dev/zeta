"""Дымовой тест окна: создаётся, переключает страницы, получает сообщения, закрывается."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

tk = pytest.importorskip("tkinter")


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("ZETA_SELFTEST", "1")  # без диалогов скачивания
    from zeta.ui.app import App
    try:
        a = App()
    except tk.TclError:
        pytest.skip("нет дисплея")
    a.cfg.update(tts=False, semantic=False)
    yield a
    a.destroy()


def pump(app, n=15):
    for _ in range(n):
        app.update()


def test_pages_and_chat(app):
    for page in ("plugins", "settings", "chat"):
        app._show(page)
        pump(app)
    app.submit("который час")
    for _ in range(40):
        app.update()
        import time
        time.sleep(0.02)
    assert app.chat.count >= 2          # реплика пользователя + ответ
    assert app.busy == 0


def test_plugin_cards_and_filter(app):
    app._refresh_plugins()
    pump(app)
    assert len(app.cards) >= 11
    app.q_var.set("таймер")
    pump(app)
    visible = [p.name for c, p in app.cards if c.winfo_manager()]
    assert "timers" in visible and "files" not in visible


def test_confirm_buttons_appear(app):
    app.submit("очисти список дел")
    import time
    for _ in range(60):
        app.update()
        time.sleep(0.02)
    assert app.zeta.pending is not None and app._pending_row is not None
    app.zeta.pending = None
