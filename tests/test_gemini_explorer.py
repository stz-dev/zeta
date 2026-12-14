"""Gemini как запасной помощник (без сети) и плагин «Игры, проводник и терминал»."""
import json
import sys

import pytest

from zeta import api, core
from zeta.core import Assistant, DEFAULT_CONFIG


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    api._stores.clear()
    out = []
    a = Assistant({**DEFAULT_CONFIG, "semantic": False, "disabled_plugins": []}, out=out.append)
    a.out, a.data = out, tmp_path
    yield a
    api._stores.clear()


@pytest.fixture()
def gemini(zeta, monkeypatch):
    """Подменяет сеть: replies — очередь ответов модели, sent — что ушло бы в Google."""
    mod = sys.modules["zeta_user_gemini"]
    box = type("Box", (), {"replies": [], "sent": [], "zeta": zeta, "mod": mod})()

    def fake(url, key, body):
        box.sent.append((url, key, body["contents"][0]["parts"][0]["text"]))
        reply = box.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}
    monkeypatch.setattr(mod, "_post", fake)
    zeta.plugin_context("gemini").store.set("settings", {"api_key": "test-key"})
    return box


def test_without_key_nothing_is_sent(zeta, monkeypatch):
    monkeypatch.setattr(sys.modules["zeta_user_gemini"], "_post", lambda *a: pytest.fail("сеть без ключа"))
    assert zeta.handle("абракадабра кракозябра").startswith("Не поняла")
    assert "добавьте ключ" in zeta.handle("гемини что такое квазар")


def test_known_command_does_not_call_gemini(gemini):
    gemini.zeta.handle("потратил 250 на кофе")
    assert not gemini.sent


def test_fixes_command_and_runs_it(gemini):
    gemini.replies = [{"commands": ["потратил 300 на такси"]}]
    assert "такси — 300" in gemini.zeta.handle("на такси улетело триста рубликов")
    assert any("Gemini понял как" in line for line in gemini.zeta.out)
    url, key, prompt = gemini.sent[0]
    assert key == "test-key" and "test-key" not in url + prompt
    assert "потратил {sum} на {cat}" in prompt


def test_data_is_sent_only_when_asked(gemini):
    gemini.zeta.handle("потратил 777 на сюрприз")
    gemini.zeta.memory.add("ключи у бабушки Глафиры")
    gemini.replies = [{"need": ["memory"]}, {"answer": "У бабушки."}]
    assert gemini.zeta.handle("где же мои ключики лежат а") == "У бабушки."
    first, second = gemini.sent[0][2], gemini.sent[1][2]
    assert "Глафиры" not in first and "сюрприз" not in first
    assert "Глафиры" in second and "сюрприз" not in second


def test_data_toggles_hide_sources(gemini):
    gemini.zeta.memory.add("ключи у бабушки Глафиры")
    gemini.zeta.handle("потратил 777 на сюрприз")
    gemini.zeta.plugin_context("gemini").store.set("settings", {"api_key": "k", "send_memory": False, "send_data": False})
    gemini.replies = [{"need": ["memory", "expenses"], "answer": "Не знаю."}]
    gemini.zeta.handle("расскажи что ты обо мне знаешь пожалуйста")
    assert len(gemini.sent) == 1 and "- memory" not in gemini.sent[0][2]


def test_dangerous_command_needs_yes(gemini):
    gemini.zeta.handle("потратил 500 на кофе")
    gemini.replies = [{"commands": ["удали последний расход"]}]
    assert "Выполнить?" in gemini.zeta.handle("та трата была ошибкой выкинь ее")
    assert gemini.zeta.plugin_context("expenses").store.get("items")
    gemini.zeta.handle("да")
    assert not gemini.zeta.plugin_context("expenses").store.get("items")


def test_invented_command_is_not_run(gemini):
    gemini.replies = [{"commands": ["format c всё стереть"], "answer": ""}]
    assert "не понял" in gemini.zeta.handle("сделай нечто совсем странное")


def test_errors_are_readable(gemini):
    gemini.replies = [gemini.mod.GeminiError("ключ не принят")]
    assert "ключ не принят" in gemini.zeta.handle("абракадабра кракозябра")


def test_key_never_reaches_the_browser(tmp_path, monkeypatch):
    from zeta import controller
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(controller, "save_config", lambda cfg: None)
    api._stores.clear()
    c = controller.Controller(tts=False, hotkey=False)
    c.plugin_settings("gemini", {"api_key": "super-secret", "model": "m1"})
    c.plugin_settings("gemini", {"api_key": "", "auto": False})          # пустой ключ — не менять
    info = next(p for p in c.plugins_info() if p["name"] == "gemini")
    assert "super-secret" not in json.dumps(info)
    fields = {f["key"]: f for f in info["settings"]}
    assert fields["api_key"]["filled"] and fields["model"]["value"] == "m1" and fields["auto"]["value"] is False
    c.plugin_settings("gemini", {"api_key": None})
    assert not next(p for p in c.plugins_info() if p["name"] == "gemini")["settings"][0]["filled"]
    api._stores.clear()


# ---------- игры, проводник, терминал ----------
@pytest.fixture()
def ex(zeta, monkeypatch, tmp_path):
    mod = sys.modules["zeta_user_explorer"]
    calls = []
    monkeypatch.setattr(mod.os, "startfile", lambda t, **kw: calls.append((t, kw.get("arguments", ""))), raising=False)
    monkeypatch.setattr(mod, "_terminal", lambda folder, shell="powershell.exe": calls.append((shell, str(folder))))
    monkeypatch.setattr(mod, "games", lambda: [("Dota 2", "steam://rungameid/570"), ("Fortnite", "com.epicgames.launcher://x")])
    monkeypatch.setitem(mod.FOLDERS, "рабочий стол", tmp_path / "desk")
    return zeta, calls


def test_games(ex):
    zeta, calls = ex
    assert "Dota 2" in zeta.handle("запусти игру дота")
    assert calls[-1][0] == "steam://rungameid/570"
    assert "Fortnite" in zeta.handle("мои игры")
    assert "Не нашла игру" in zeta.handle("запусти игру тетрис")


def test_explorer_and_terminal(ex):
    zeta, calls = ex
    zeta.handle("открой корзину")
    assert calls[-1] == ("explorer.exe", "shell:RecycleBinFolder")
    zeta.handle("открой терминал в загрузках")
    assert calls[-1][0] == "powershell.exe" and calls[-1][1].endswith("Downloads")
    assert "Создала" in zeta.handle("создай папку отчеты")
    assert (zeta.data / "desk" / "отчеты").is_dir()


def test_ping_accepts_only_addresses(ex):
    mod = sys.modules["zeta_user_explorer"]
    assert mod._host("google точка com") == "google.com" and mod._host("8.8.8.8") == "8.8.8.8"
    assert mod._host("-t localhost") is None and mod._host("a & calc.exe") is None


def test_fixed_phrases_reach_their_commands(zeta):
    wrong = []
    for cmd in [c for c in zeta.router.commands if c.plugin in ("explorer", "gemini")]:
        for pat in cmd.patterns:
            if "{" not in pat.raw:
                found = zeta.router.parse(pat.raw)
                if not found or found[0].func is not cmd.func:
                    wrong.append((pat.raw, found and f"{found[0].plugin}.{found[0].func.__name__}"))
    assert not wrong
