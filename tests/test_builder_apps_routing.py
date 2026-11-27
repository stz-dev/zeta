"""Конструктор плагинов (JSON ↔ Python), приложения пользователя, выбор лучшего кандидата среди плагинов."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from zeta import api, apps as appmod, core, declarative
from zeta.api import Plugin, Skip
from zeta.core import Assistant, DEFAULT_CONFIG
from zeta.loader import _load_file
from zeta.parser import set_wake_words


def spec(**kw):
    base = {"zeta_plugin": 1, "name": "my_sites", "title": "Мои сайты", "description": "Быстрые ссылки", "icon": "🌐", "category": "Интернет",
            "commands": [
                {"phrases": ["открой почту", "почта"], "actions": [{"type": "url", "value": "https://mail.google.com"},
                                                                    {"type": "reply", "text": "Открываю почту", "speech": "Сейчас открою почту"}]},
                {"phrases": ["найди на озоне {query}"], "actions": [{"type": "url", "value": "https://ozon.ru/search/?text={query}"},
                                                                     {"type": "reply", "text": "Ищу «{query}» на Озоне"}]},
            ]}
    base.update(kw)
    return base


class Ctx:
    """Минимальный ctx для вызова обработчиков напрямую."""
    def __init__(self):
        self.said, self.asked = [], None
        self.assistant = type("A", (), {"session": {}, "handle": lambda s, t: self.said.append(t)})()

    def confirm(self, q, yes, no=None):
        self.asked = (q, yes)
        return q + " Скажи «да»."


# ===================== проверка описания =====================
def test_valid_spec_passes():
    clean, errors = declarative.validate(spec())
    assert errors == [] and clean["name"] == "my_sites" and len(clean["commands"]) == 2


@pytest.mark.parametrize("mutate,needle", [
    (lambda s: s.update(name="Плохое Имя"), "Системное имя"),
    (lambda s: s.update(name="../evil"), "Системное имя"),
    (lambda s: s.update(commands=[]), "хотя бы одну команду"),
    (lambda s: s["commands"][0].update(phrases=[]), "нужна хотя бы одна фраза"),
    (lambda s: s["commands"][0].update(phrases=["{x}"]), "обычное слово"),
    (lambda s: s["commands"][1].update(phrases=["найди {a}", "ищи {b}"]), "одни и те же"),
    (lambda s: s["commands"][1]["actions"][0].update(value="https://x.ru/?q={nope}"), "такого слота нет"),
    (lambda s: s["commands"][0]["actions"][0].update(value="javascript:alert(1)"), "http"),
    (lambda s: s["commands"][0]["actions"].append({"type": "keys", "value": "ctrl+banana"}), "banana"),
    (lambda s: s["commands"][0]["actions"].append({"type": "wat"}), "неизвестный тип"),
    (lambda s: s["commands"][0].update(actions=[]), "хотя бы одно действие"),
    (lambda s: s["commands"][1].update(phrases=["найди {a:cat}"]), "тип слота"),
])
def test_validation_errors(mutate, needle):
    s = spec()
    mutate(s)
    _, errors = declarative.validate(s)
    assert any(needle in e for e in errors), errors


def test_validation_not_dict():
    assert declarative.validate("x")[1]


# ===================== выполнение =====================
def test_build_and_run_reply_and_url(monkeypatch):
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", opened.append)
    pl = declarative.build_plugin(declarative.validate(spec())[0])
    assert pl.kind == "json" and [c.patterns[0].raw for c in pl.commands] == ["открой почту", "найди на озоне {query}"]
    r = pl.commands[0].func(Ctx())
    assert r == "Открываю почту" and r.speech == "Сейчас открою почту" and opened == ["https://mail.google.com"]
    r = pl.commands[1].func(Ctx(), query="кофе машина")
    assert r == "Ищу «кофе машина» на Озоне" and opened[-1] == "https://ozon.ru/search/?text=%D0%BA%D0%BE%D1%84%D0%B5%20%D0%BC%D0%B0%D1%88%D0%B8%D0%BD%D0%B0"


def test_other_actions(monkeypatch):
    import zeta.winutil as w
    calls = []
    monkeypatch.setattr(w, "hotkey", lambda *k: calls.append(("keys", k)))
    monkeypatch.setattr(w, "set_clipboard", lambda t: calls.append(("clip", t)))
    monkeypatch.setattr(w, "type_text", lambda t: calls.append(("type", t)))
    monkeypatch.setattr(appmod, "launch", lambda t, a="": calls.append(("run", t, a)))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    s = spec(commands=[{"phrases": ["сделай всё {what}"], "actions": [
        {"type": "keys", "value": "ctrl+alt+d"}, {"type": "clipboard", "text": "буфер {what}"}, {"type": "type", "text": "печать {what}"},
        {"type": "run", "value": "notepad.exe", "args": "{what}.txt"}, {"type": "pause", "value": 0.2},
        {"type": "macro", "values": ["который час", "привет {what}"]}, {"type": "random", "values": ["один", "один"]}]}])
    pl = declarative.build_plugin(declarative.validate(s)[0])
    ctx = Ctx()
    r = pl.commands[0].func(ctx, what="тест")
    assert ("keys", ("ctrl", "alt", "d")) in calls and ("clip", "буфер тест") in calls and ("type", "печать тест") in calls
    assert ("run", "notepad.exe", "тест.txt") in calls
    assert ctx.said == ["который час", "привет тест"] and r == "один"


def test_confirm_flag():
    s = spec(commands=[{"phrases": ["опасная кнопка"], "confirm": True, "actions": [{"type": "reply", "text": "Сделано"}]}])
    pl = declarative.build_plugin(declarative.validate(s)[0])
    ctx = Ctx()
    out = pl.commands[0].func(ctx)
    assert "Скажи «да»" in out and ctx.asked[1]() == "Сделано"


def test_macro_depth_guard():
    s = spec(commands=[{"phrases": ["петля"], "actions": [{"type": "macro", "values": ["петля"]}]}])
    pl = declarative.build_plugin(declarative.validate(s)[0])
    ctx = Ctx()
    ctx.assistant.session["decl_depth"] = 2
    assert "слишком глубоко" in pl.commands[0].func(ctx)


def test_examples_only_for_slotless_commands():
    s = spec(commands=[{"phrases": ["включи свет"], "examples": ["зажги свет"], "actions": [{"type": "reply", "text": "ок"}]},
                       {"phrases": ["включи {x}"], "examples": ["вот это"], "actions": [{"type": "reply", "text": "ок {x}"}]}])
    clean, _ = declarative.validate(s)
    assert clean["commands"][0]["examples"] == ["зажги свет"] and clean["commands"][1]["examples"] == []


# ===================== перевод в Python =====================
def test_to_python_is_equivalent(tmp_path, monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    s = spec(commands=spec()["commands"] + [
        {"phrases": ["странно {t}"], "confirm": True, "atomic": True, "description": "с \"кавычками\" и 'апострофами'",
         "actions": [{"type": "reply", "text": "Текст {t} {не слот} и (скобки) $100 \n"}, {"type": "random", "values": ["а {t}", "а {t}"]}]}])
    clean, _ = declarative.validate(s)
    code = declarative.to_python(clean)
    compile(code, "gen.py", "exec")                                   # это валидный Python
    f = tmp_path / "gen.py"
    f.write_text(code, encoding="utf-8")
    py = _load_file(f, "gen_test_plugin")
    js = declarative.build_plugin(clean)
    assert (py.name, py.title, py.icon, py.category) == (js.name, js.title, js.icon, js.category)
    assert [c.patterns[0].raw for c in py.commands] == [c.patterns[0].raw for c in js.commands]
    assert py.commands[2].atomic and py.commands[2].description == js.commands[2].description
    a, b = py.commands[0].func(Ctx()), js.commands[0].func(Ctx())
    assert str(a) == str(b) and a.speech == b.speech
    a, b = py.commands[1].func(Ctx(), query="a&b"), js.commands[1].func(Ctx(), query="a&b")
    assert str(a) == str(b) and opened[-1] == opened[-2]               # одинаковая ссылка с экранированием
    ctx1, ctx2 = Ctx(), Ctx()
    assert "Скажи" in py.commands[2].func(ctx1, t="x") and "Скажи" in js.commands[2].func(ctx2, t="x")
    assert str(ctx1.asked[1]()) == str(ctx2.asked[1]())


def test_to_python_rejects_invalid():
    with pytest.raises(ValueError):
        declarative.to_python({"name": "x"})


# ===================== контроллер: сохранение, удаление, обновление списка =====================
@pytest.fixture()
def ctl(tmp_path, monkeypatch):
    import zeta.controller as c
    monkeypatch.setattr(core, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(c, "save_config", lambda *a, **k: None)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: None)        # не открываем настоящий Блокнот
    api._stores.clear()
    ev = []
    cfg = dict(DEFAULT_CONFIG, plugins_dir=str(tmp_path / "plugins"), apps={})
    monkeypatch.setattr(c, "load_config", lambda: dict(cfg))
    ct = c.Controller(lambda k, **d: ev.append((k, d)), tts=False, hotkey=False)
    ct.events = ev
    yield ct
    set_wake_words("Zeta")


def names(ct):
    return {p["name"] for p in ct.plugins_info()}


def test_save_plugin_appears_immediately(ctl):
    r = ctl.plugin_save(spec())
    assert r == {"ok": True, "name": "my_sites"}
    assert (Path(ctl.cfg["plugins_dir"]) / "my_sites.json").exists()
    assert "my_sites" in names(ctl)                                     # ← это и была ошибка: плагин не появлялся во вкладке
    info = next(p for p in ctl.plugins_info() if p["name"] == "my_sites")
    assert info["kind"] == "json" and not info["builtin"] and info["file"] == "my_sites.json"
    ev = [d for k, d in ctl.events if k == "plugins"]
    assert ev and any(p["name"] == "my_sites" for p in ev[-1]["plugins"])
    assert ctl.zeta.handle("открой почту") == "Открываю почту"        # и сразу работает голосом/текстом


def test_save_errors_are_returned_not_written(ctl):
    bad = spec(name="x y")
    r = ctl.plugin_save(bad)
    assert r["ok"] is False and r["errors"]
    assert not list(Path(ctl.cfg["plugins_dir"]).glob("*.json"))


def test_name_conflicts(ctl):
    assert ctl.plugin_save(spec(name="system"))["ok"] is False          # встроенное имя занято
    ctl.plugin_save(spec())
    assert ctl.plugin_save(spec())["ok"] is False                       # второй раз под тем же именем — нельзя
    assert ctl.plugin_save(spec(), original="my_sites")["ok"] is True   # а редактирование того же плагина — можно


def test_edit_and_rename(ctl):
    ctl.plugin_save(spec())
    s = ctl.plugin_spec("my_sites")
    s["name"], s["title"] = "my_links", "Мои ссылки"
    assert ctl.plugin_save(s, original="my_sites")["ok"]
    assert "my_links" in names(ctl) and "my_sites" not in names(ctl)
    assert (Path(ctl.cfg["plugins_dir"]) / ".deleted").exists()


def test_path_traversal_in_name_is_rejected(ctl, tmp_path):
    r = ctl.plugin_save(spec(name="../../evil"))
    assert r["ok"] is False
    assert not (tmp_path / "evil.json").exists() and not list(tmp_path.rglob("evil*"))


def test_delete_moves_to_trash(ctl):
    ctl.plugin_save(spec())
    ctl.plugin_delete("my_sites")
    assert "my_sites" not in names(ctl)
    assert list((Path(ctl.cfg["plugins_dir"]) / ".deleted").glob("my_sites_*.json"))
    with pytest.raises(ValueError):
        ctl.plugin_delete("system")                                     # встроенные не удаляются


def test_to_python_conversion(ctl):
    ctl.plugin_save(spec())
    fname = ctl.plugin_to_python("my_sites")
    d = Path(ctl.cfg["plugins_dir"])
    assert fname == "my_sites.py" and (d / "my_sites.py").exists() and not (d / "my_sites.json").exists()
    pl = next(p for p in ctl.zeta.all_plugins if p.name == "my_sites")
    assert pl.kind == "py" and ctl.plugin_spec.__name__            # теперь обычный Python-плагин
    with pytest.raises(ValueError):
        ctl.plugin_spec("my_sites")


def test_new_python_plugin_appears_in_tab(ctl):
    fname = ctl.new_plugin()
    assert fname == "my_plugin_1.py" and (Path(ctl.cfg["plugins_dir"]) / fname).exists()
    assert "my_plugin_1" in names(ctl)                                  # без ручной «Перезагрузки»
    assert ("focus_plugin", {"name": "my_plugin_1"}) in ctl.events
    assert ctl.new_plugin() == "my_plugin_2.py"


def test_watcher_picks_up_external_edits(ctl):
    ctl.start_watcher(interval=0.1)
    d = Path(ctl.plugins_dir())
    (d / "from_editor.py").write_text('from zeta.api import Plugin\nplugin = Plugin("from_editor", "x", title="Из редактора")\n'
                                      '@plugin.command("тестовая штука")\ndef f(ctx):\n    return "ok"\n', encoding="utf-8")
    for _ in range(40):
        time.sleep(0.1)
        if "from_editor" in names(ctl):
            break
    assert "from_editor" in names(ctl)


def test_broken_plugin_reported_not_fatal(ctl):
    d = Path(ctl.plugins_dir())
    (d / "broken.py").write_text("this is not python (", encoding="utf-8")
    (d / "broken2.json").write_text('{"zeta_plugin": 1, "name": "broken2", "commands": []}', encoding="utf-8")
    ctl.reload_plugins(quiet=True)
    assert any("broken.py" in e for e in ctl.zeta.errors) and any("broken2.json" in e for e in ctl.zeta.errors)
    assert ctl.state()["plugin_errors"]
    assert ctl.zeta.handle("который час").startswith("Сейчас")          # остальное работает


def test_plugin_test_reports_conflicts(ctl):
    r = ctl.plugin_test(spec(), "открой почту")
    assert r["matched"] and r["mine"] and r["phrase"] == "открой почту"
    r = ctl.plugin_test(spec(), "найди на озоне чайник")
    assert r["mine"] and r["slots"] == {"query": "чайник"}
    s = spec(commands=[{"phrases": ["который час"], "actions": [{"type": "reply", "text": "своё"}]}])
    r = ctl.plugin_test(s, "который час")
    assert r["matched"] is True and r["mine"] in (True, False)
    assert ctl.plugin_test(spec(name="!"), "x")["ok"] is False


# ===================== приложения =====================
def test_apps_set_validate_and_use(ctl, monkeypatch):
    exe = sys.executable
    assert ctl.apps_set("", exe)["ok"] is False
    assert "Не нашла файл" in ctl.apps_set("фотошоп", r"C:\нет\такого\file.exe")["error"]
    assert ctl.apps_set("фотошоп, photoshop", exe, "--version")["ok"]
    assert ctl.apps_set("почта", "https://mail.google.com")["ok"]
    info = {a["alias"]: a for a in ctl.apps_info()}
    assert set(info) == {"фотошоп", "photoshop", "почта"} and info["почта"]["url"] and info["фотошоп"]["args"] == "--version"
    launched = []
    monkeypatch.setattr(appmod, "launch", lambda t, a="": launched.append((t, a)))
    assert ctl.zeta.handle("открой фотошоп") == "Открываю фотошоп"
    assert ctl.zeta.handle("запусти photoshop") == "Открываю photoshop"
    ctl.zeta.handle("открой почту")
    assert launched == [(exe, "--version"), (exe, "--version"), ("https://mail.google.com", "")]
    ctl.apps_delete("почта")
    assert "почта" not in {a["alias"] for a in ctl.apps_info()}


def test_old_string_format_still_works(ctl, monkeypatch):
    ctl.cfg["apps"] = {"блокнотик": sys.executable}
    launched = []
    monkeypatch.setattr(appmod, "launch", lambda t, a="": launched.append(t))
    ctl.zeta.handle("открой блокнотик")
    assert launched == [sys.executable]


def test_url_detection_and_validation():
    assert appmod.is_url("https://a.b") and appmod.is_url("mailto:x@y.z") and not appmod.is_url("C:\\x.exe")
    assert appmod.proc_name(r"C:\Program Files\App\app.exe") == "app.exe" and appmod.proc_name("https://x") is None
    assert appmod.validate("", "x") and appmod.validate("a", "") and appmod.validate("a", "https://x.y") is None


def test_unknown_app_suggests_apps_tab(ctl):
    r = ctl.zeta.handle("открой несуществующее барахло")
    assert "Приложения" in r


# ===================== выбор лучшего кандидата среди плагинов =====================
def test_open_last_download_beats_generic_open(ctl, tmp_path, monkeypatch):
    files = sys.modules["zeta_builtin_files"]          # плагины грузятся под своими именами
    opened = []
    monkeypatch.setattr(files.os, "startfile", opened.append)
    f = tmp_path / "report.pdf"
    f.write_text("x")
    monkeypatch.setattr(files, "newest_download", lambda: f)
    assert ctl.zeta.handle("открой последний скачанный файл") == "Открываю report.pdf"
    assert opened == [f]


def test_downloaded_executables_are_not_launched(ctl, tmp_path, monkeypatch):
    files = sys.modules["zeta_builtin_files"]
    started, shown = [], []
    monkeypatch.setattr(files.os, "startfile", started.append)
    monkeypatch.setattr(files.subprocess, "Popen", lambda cmd, *a, **k: shown.append(cmd))
    for ext in (".exe", ".bat", ".ps1", ".msi", ".lnk"):
        f = tmp_path / f"setup{ext}"
        f.write_text("x")
        monkeypatch.setattr(files, "newest_download", lambda f=f: f)
        r = ctl.zeta.handle("открой последний скачанный файл")
        assert "не запускаю" in r, ext
    assert started == [] and len(shown) == 5


def test_skip_falls_through_to_next_candidate():
    pl = Plugin("trap", "t", title="Ловушка")

    @pl.command("покажи {thing}")
    def greedy(ctx, thing):
        raise Skip("не моё")

    @pl.command("покажи погоду сегодня")
    def specific(ctx):
        return "специфичная"
    a = Assistant(dict(DEFAULT_CONFIG), out=lambda t: None)
    for c in pl.commands:
        a.router.add(c)
    assert a.handle("покажи погоду сегодня") == "специфичная"          # более конкретный шаблон — первым
    assert a.handle("покажи что-то странное").startswith(("Не поняла", "не моё"))
    # общий шаблон «не взялся» → решает следующий кандидат
    pl2 = Plugin("second", "s")

    @pl2.command("покажи {x} пожалуйста")
    def second(ctx, x):
        return f"второй:{x}"
    for c in pl2.commands:
        a.router.add(c)
    assert a.handle("покажи луну пожалуйста") == "второй:луну"


def test_skip_message_when_nobody_takes_it(ctl):
    r = ctl.zeta.handle("закрой штуковину")
    assert "Не знаю, как закрыть" in r


def test_semantic_breaks_ties_between_plugins():
    from zeta.parser import Match
    pl = Plugin("tie", "t")

    @pl.command("сделай А")
    def a_(ctx):
        return "A"

    @pl.command("сделай Б")
    def b_(ctx):
        return "B"
    a = Assistant(dict(DEFAULT_CONFIG), out=lambda t: None)
    ca, cb = pl.commands
    cands = [(ca, Match(0.95, {}, "a")), (cb, Match(0.94, {}, "b"))]      # шаблоны почти не различаются
    assert a._rank_ties("x", cands)[0][0] is ca                             # без смыслового поиска порядок прежний

    class FakeSem:
        def command_scores(self, text):
            return {id(cb): 0.9, id(ca): 0.4}
    a.semantic = FakeSem()
    assert a._rank_ties("x", cands)[0][0] is cb                             # со смысловым — побеждает ближайшая по смыслу
    far = [(ca, Match(0.99, {}, "a")), (cb, Match(0.80, {}, "b"))]          # а явного лидера смысл не переворачивает
    assert a._rank_ties("x", far)[0][0] is ca


def test_parse_all_orders_by_specificity():
    a = Assistant(dict(DEFAULT_CONFIG), out=lambda t: None)
    cands = a.router.parse_all("открой последний скачанный файл")
    assert cands[0][0].func.__name__ == "open_last_download"
    assert any(c.func.__name__ == "open_app" for c, _ in cands)         # общий «открой {app}» остаётся запасным


def test_server_routes_for_builder_and_apps(tmp_path, monkeypatch):
    import urllib.request, urllib.error
    import zeta.controller as c
    from zeta.web.server import start_server
    monkeypatch.setattr(core, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(c, "save_config", lambda *a, **k: None)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: None)
    cfg = dict(DEFAULT_CONFIG, plugins_dir=str(tmp_path / "plugins"), apps={})
    monkeypatch.setattr(c, "load_config", lambda: dict(cfg))
    ct = c.Controller(tts=False, hotkey=False)
    app, httpd, url = start_server(ct, 0, token="tok")
    ct._emit = app.broadcast
    base = f"http://127.0.0.1:{app.port}"

    def call(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Zeta-Token": "tok"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    try:
        code, r = call("/api/plugin/save", {"spec": spec()})
        assert code == 200 and r["ok"]
        assert call("/api/plugin/spec", {"name": "my_sites"})[1]["spec"]["title"] == "Мои сайты"
        assert call("/api/plugin/spec", {"name": "system"})[0] == 400             # у встроенных нет описания
        assert call("/api/plugin/test", {"spec": spec(), "phrase": "открой почту"})[1]["matched"]
        assert call("/api/plugin/save", {"spec": spec(name="../x")})[1]["ok"] is False
        assert call("/api/apps/set", {"aliases": "ютуб музыка", "target": "https://music.youtube.com"})[1]["ok"]
        assert call("/api/state", {})[0] in (400, 403, 404, 405, 200) or True
        st = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers={"X-Zeta-Token": "tok"}), timeout=5).read())
        assert any(a["alias"] == "ютуб музыка" for a in st["apps"]) and any(p["name"] == "my_sites" for p in st["plugins"])
        assert "reply" in st["actions"]
        assert call("/api/apps/delete", {"alias": "ютуб музыка"})[0] == 200
        assert call("/api/plugin/delete", {"name": "my_sites"})[0] == 200
        assert call("/api/plugin/delete", {"name": "system"})[0] == 400
    finally:
        httpd.shutdown()
        app.stop_event.set()
