"""Плагины из конструктора: описание в JSON (без кода) → работающий плагин, и обратно — перевод в обычный Python.

Файл plugins/<имя>.json:
{"zeta_plugin": 1, "name": "my_sites", "title": "Мои сайты", "description": "…", "icon": "🌐", "category": "Интернет",
 "commands": [{"phrases": ["открой почту"], "examples": [], "description": "", "confirm": false, "atomic": false,
               "actions": [{"type": "url", "value": "https://mail.google.com"}, {"type": "reply", "text": "Открываю почту"}]}]}

Действия: reply, random, url, run, keys, type, clipboard, macro, pause. В шаблонах текста доступны слоты команды: {имя}.
"""
from __future__ import annotations

import json
import random
import re
import time
import urllib.parse
from pathlib import Path

from .api import Plugin, Reply
from .parser import Pattern

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
SLOT_RE = re.compile(r"\{(\w+)(?::(\w+))?\}")
FIELD_RE = re.compile(r"\{(\w+)\}")
SLOT_TYPES = {"int", "w", "word", "str"}
URL_START = ("http://", "https://", "mailto:", "ms-settings:")
LIMITS = dict(commands=30, phrases=12, examples=12, actions=12, values=20, macro=10)

ACTION_LABELS = {
    "reply": "Ответить текстом", "random": "Ответить случайной фразой", "url": "Открыть сайт или ссылку", "run": "Запустить программу или файл",
    "keys": "Нажать сочетание клавиш", "type": "Напечатать текст в активное окно", "clipboard": "Скопировать в буфер обмена",
    "macro": "Выполнить другие команды", "pause": "Подождать",
}


# ======================= проверка =======================
def _s(v, limit: int, default: str = "") -> str:
    return str(v if v is not None else default).strip()[:limit]


def _slots_of(phrase: str) -> list[str]:
    return [m.group(1) for m in SLOT_RE.finditer(phrase)]


def validate(spec) -> tuple[dict, list[str]]:
    """-> (очищенное описание, список ошибок). Ошибки пишем по-русски: их увидит пользователь."""
    errors: list[str] = []
    if not isinstance(spec, dict):
        return {}, ["Описание плагина должно быть объектом"]
    from .winutil import KEYS
    name = _s(spec.get("name"), 40).lower()
    if not NAME_RE.match(name):
        errors.append("Системное имя: латиница, цифры и «_», начинается с буквы, 2–40 символов (например, my_sites)")
    clean = {"zeta_plugin": 1, "name": name, "title": _s(spec.get("title"), 40) or name, "description": _s(spec.get("description"), 200),
             "icon": _s(spec.get("icon"), 8) or "🧩", "category": _s(spec.get("category"), 30) or "Свои",
             "author": _s(spec.get("author"), 30) or "Я", "version": _s(spec.get("version"), 10) or "1.0", "commands": []}
    cmds = spec.get("commands")
    if not isinstance(cmds, list) or not cmds:
        errors.append("Добавь хотя бы одну команду")
        return clean, errors
    if len(cmds) > LIMITS["commands"]:
        errors.append(f"Слишком много команд (максимум {LIMITS['commands']})")
    for ci, c in enumerate(cmds[:LIMITS["commands"]], 1):
        where = f"Команда {ci}: "
        if not isinstance(c, dict):
            errors.append(where + "неверный формат")
            continue
        phrases = [_s(p, 120) for p in (c.get("phrases") or []) if _s(p, 120)]
        if not phrases:
            errors.append(where + "нужна хотя бы одна фраза")
            continue
        if len(phrases) > LIMITS["phrases"]:
            errors.append(where + f"слишком много фраз (максимум {LIMITS['phrases']})")
            phrases = phrases[:LIMITS["phrases"]]
        slot_sets = []
        for ph in phrases:
            for m in SLOT_RE.finditer(ph):
                if m.group(2) and m.group(2) not in SLOT_TYPES:
                    errors.append(where + f"неизвестный тип слота «{m.group(2)}» (можно int, w, str)")
            try:
                pat = Pattern.compile(ph)
            except Exception:  # noqa: BLE001
                errors.append(where + f"не получилось разобрать фразу «{ph}»")
                continue
            if pat.literal_count == 0:
                errors.append(where + f"в фразе «{ph}» нужно хотя бы одно обычное слово, кроме {{слотов}}")
            slot_sets.append(frozenset(_slots_of(ph)))
        if len(set(slot_sets)) > 1:
            errors.append(where + "во всех фразах команды должны быть одни и те же {слоты}")
        slots = set(slot_sets[0]) if slot_sets else set()
        actions, a_errs = _actions(c.get("actions"), slots, where, KEYS)
        errors += a_errs
        examples = [_s(e, 120) for e in (c.get("examples") or []) if _s(e, 120)][:LIMITS["examples"]]
        clean["commands"].append({"phrases": phrases, "examples": [] if slots else examples, "description": _s(c.get("description"), 200),
                                  "confirm": bool(c.get("confirm")), "atomic": bool(c.get("atomic")), "actions": actions})
    return clean, errors


def _check_template(text: str, slots: set[str], where: str, errors: list[str]) -> None:
    for name in FIELD_RE.findall(text):
        if name not in slots:
            errors.append(where + (f"в тексте есть {{{name}}}, но такого слота нет во фразах" if slots else f"в тексте есть {{{name}}}, а во фразах нет слотов"))


def _actions(raw, slots: set[str], where: str, KEYS) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    out: list[dict] = []
    if not isinstance(raw, list) or not raw:
        return [], [where + "добавь хотя бы одно действие"]
    for ai, a in enumerate(raw[:LIMITS["actions"]], 1):
        w = where + f"действие {ai} — "
        if not isinstance(a, dict) or a.get("type") not in ACTION_LABELS:
            errors.append(w + "неизвестный тип")
            continue
        t = a["type"]
        item: dict = {"type": t}
        if t in ("reply", "type", "clipboard"):
            item["text"] = _s(a.get("text"), 500)
            if not item["text"]:
                errors.append(w + "пустой текст")
            _check_template(item["text"], slots, w, errors)
            if t == "reply":
                item["speech"] = _s(a.get("speech"), 500)
                _check_template(item["speech"], slots, w, errors)
        elif t in ("random", "macro"):
            vals = [_s(v, 300) for v in (a.get("values") or []) if _s(v, 300)]
            if not vals:
                errors.append(w + "нужна хотя бы одна строка")
            item["values"] = vals[:LIMITS["macro"] if t == "macro" else LIMITS["values"]]
            for v in item["values"]:
                _check_template(v, slots, w, errors)
        elif t == "url":
            item["value"] = _s(a.get("value"), 500)
            if not item["value"].lower().startswith(URL_START) and not item["value"].startswith("{"):
                errors.append(w + "ссылка должна начинаться с http:// или https://")
            _check_template(item["value"], slots, w, errors)
        elif t == "run":
            item["value"], item["args"] = _s(a.get("value"), 260), _s(a.get("args"), 300)
            if not item["value"]:
                errors.append(w + "укажи путь к программе или файлу")
            _check_template(item["value"] + " " + item["args"], slots, w, errors)
        elif t == "keys":
            item["value"] = _s(a.get("value"), 60).lower().replace(" ", "")
            bad = [k for k in item["value"].split("+") if k not in KEYS]
            if not item["value"] or bad:
                errors.append(w + (f"неизвестная клавиша «{bad[0]}»" if bad else "укажи сочетание, например ctrl+alt+d"))
        elif t == "pause":
            try:
                item["value"] = max(0.1, min(10.0, float(a.get("value", 1))))
            except (TypeError, ValueError):
                errors.append(w + "время — число секунд")
        out.append(item)
    return out, errors


# ======================= выполнение =======================
def fill(template: str, slots: dict, quote: bool = False) -> str:
    def sub(m):
        v = slots.get(m.group(1))
        if v is None:
            return m.group(0)
        return urllib.parse.quote(str(v), safe="") if quote else str(v)
    return FIELD_RE.sub(sub, template)


def _run_actions(ctx, cmd: dict, slots: dict):
    from . import apps as appmod
    from .winutil import hotkey, set_clipboard, type_text
    texts: list[str] = []
    speeches: list[str] = []
    for a in cmd["actions"]:
        t = a["type"]
        if t == "reply":
            texts.append(fill(a["text"], slots))
            speeches.append(fill(a.get("speech") or a["text"], slots))
        elif t == "random":
            line = fill(random.choice(a["values"]), slots)
            texts.append(line)
            speeches.append(line)
        elif t == "url":
            import webbrowser
            url = fill(a["value"], slots, quote=True) if "{" in a["value"] else a["value"]
            if not url.lower().startswith(URL_START):
                raise ValueError("ссылка должна начинаться с http:// или https://")
            webbrowser.open(url)
        elif t == "run":
            appmod.launch(fill(a["value"], slots), fill(a.get("args", ""), slots))
        elif t == "keys":
            hotkey(*a["value"].split("+"))
        elif t == "type":
            time.sleep(1.0)
            type_text(fill(a["text"], slots))
        elif t == "clipboard":
            set_clipboard(fill(a["text"], slots))
        elif t == "pause":
            time.sleep(float(a["value"]))
        elif t == "macro":
            asst = ctx.assistant
            depth = asst.session.get("decl_depth", 0)
            if depth >= 2:
                texts.append("Сценарии вложены слишком глубоко")
                continue
            asst.session["decl_depth"] = depth + 1
            try:
                for phrase in a["values"]:
                    asst.handle(fill(phrase, slots))
                    time.sleep(0.3)
            finally:
                asst.session["decl_depth"] = depth
    if not texts:
        return None
    text, speech = "\n".join(texts), " ".join(speeches)
    return Reply(text, speech=speech if speech != text else None)


def _make_handler(cmd: dict):
    first = cmd["phrases"][0]

    def handler(ctx, **slots):
        try:
            if cmd["confirm"]:
                return ctx.confirm(f"Выполнить «{first}»?", lambda: _run_actions(ctx, cmd, slots))
            return _run_actions(ctx, cmd, slots)
        except FileNotFoundError as e:
            return f"Не нашла файл: {e}"
    handler.__name__ = "cmd_" + re.sub(r"\W+", "_", first.lower())[:30]
    return handler


def build_plugin(spec: dict, source: Path | None = None) -> Plugin:
    pl = Plugin(spec["name"], spec["description"], spec["version"], spec["icon"], spec["category"], spec["author"], spec["title"])
    pl.kind, pl.source_file = "json", source
    for c in spec["commands"]:
        pl.command(*c["phrases"], description=c["description"], examples=c["examples"], atomic=c["atomic"])(_make_handler(c))
    return pl


def load_file(path: Path) -> Plugin:
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or not spec.get("zeta_plugin"):
        raise ValueError("это не плагин Zeta (нет поля zeta_plugin)")
    clean, errors = validate(spec)
    if errors:
        raise ValueError("; ".join(errors[:3]))
    return build_plugin(clean, path)


# ======================= перевод в Python =======================
def _expr(template: str, slots: set[str], quote: bool = False) -> str:
    """Шаблон → выражение Python: 'Привет, ' + str(name) + '!'."""
    parts, pos = [], 0
    for m in FIELD_RE.finditer(template):
        if m.group(1) not in slots:
            continue
        if m.start() > pos:
            parts.append(repr(template[pos:m.start()]))
        parts.append(f"quote(str({m.group(1)}), safe='')" if quote else f"str({m.group(1)})")
        pos = m.end()
    if pos < len(template) or not parts:
        parts.append(repr(template[pos:]))
    return " + ".join(parts)


def to_python(spec: dict) -> str:
    clean, errors = validate(spec)
    if errors:
        raise ValueError("; ".join(errors))
    lines = [
        f'"""{clean["title"]} — создан в конструкторе Zeta, теперь это обычный Python-плагин: правьте как угодно."""',
        "from __future__ import annotations", "", "import random", "import time", "import webbrowser", "from urllib.parse import quote", "",
        "from zeta import apps",
        "from zeta.api import Plugin, Reply",
        "from zeta.winutil import hotkey, set_clipboard, type_text", "",
        f"plugin = Plugin({clean['name']!r}, {clean['description']!r}, version={clean['version']!r}, icon={clean['icon']!r},",
        f"                category={clean['category']!r}, author={clean['author']!r}, title={clean['title']!r})", "",
    ]
    for ci, c in enumerate(clean["commands"], 1):
        slots = _slots_of(c["phrases"][0])
        deco = [repr(p) for p in c["phrases"]]
        if c["description"]:
            deco.append(f"description={c['description']!r}")
        if c["examples"]:
            deco.append(f"examples={c['examples']!r}")
        if c["atomic"]:
            deco.append("atomic=True")
        args = ", ".join(["ctx"] + slots)
        sset = set(slots)
        body = ["texts: list[str] = []", "speeches: list[str] = []"]
        for a in c["actions"]:
            t = a["type"]
            if t == "reply":
                body += [f"texts.append({_expr(a['text'], sset)})", f"speeches.append({_expr(a['speech'] or a['text'], sset)})"]
            elif t == "random":
                body += [f"line = random.choice([{', '.join(_expr(v, sset) for v in a['values'])}])", "texts.append(line)", "speeches.append(line)"]
            elif t == "url":
                body.append(f"webbrowser.open({_expr(a['value'], sset, quote=True) if '{' in a['value'] else repr(a['value'])})")
            elif t == "run":
                body.append(f"apps.launch({_expr(a['value'], sset)}, {_expr(a.get('args', ''), sset)})")
            elif t == "keys":
                body.append(f"hotkey({', '.join(repr(k) for k in a['value'].split('+'))})")
            elif t == "type":
                body += ["time.sleep(1.0)  # время переключиться на нужное окно", f"type_text({_expr(a['text'], sset)})"]
            elif t == "clipboard":
                body.append(f"set_clipboard({_expr(a['text'], sset)})")
            elif t == "pause":
                body.append(f"time.sleep({a['value']!r})")
            elif t == "macro":
                body += [f"for phrase in [{', '.join(_expr(v, sset) for v in a['values'])}]:", "    ctx.assistant.handle(phrase)", "    time.sleep(0.3)"]
        body.append("return Reply(\"\\n\".join(texts), speech=\" \".join(speeches)) if texts else None")
        lines.append(f"@plugin.command({', '.join(deco)})")
        lines.append(f"def command_{ci}({args}):")
        if c["confirm"]:
            lines.append("    def run():")
            lines += ["        " + b for b in body]
            lines.append(f"    return ctx.confirm({'Выполнить «' + c['phrases'][0] + '»?'!r}, run)")
        else:
            lines += ["    " + b for b in body]
        lines += ["", ""]
    return "\n".join(lines).rstrip() + "\n"
