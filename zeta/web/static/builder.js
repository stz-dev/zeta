"use strict";
/* Конструктор плагинов: базовые вещи — через интерфейс, глубже — через код («В код» / «Python»). */
const EMOJIS = ["🧩", "🌐", "🚀", "🎵", "📁", "💡", "🏠", "🎮", "📺", "🛒", "📧", "⚙️", "📝", "🔧", "⭐", "🎯"];
const TR = { а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "e", ж: "zh", з: "z", и: "i", й: "y", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "h", ц: "c", ч: "ch", ш: "sh", щ: "sch", ъ: "", ы: "y", ь: "", э: "e", ю: "yu", я: "ya" };
const slug = t => { let s = t.toLowerCase().split("").map(c => TR[c] ?? c).join("").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, ""); if (!/^[a-z]/.test(s)) s = "p_" + s; return (s.length < 2 ? "my_plugin" : s).slice(0, 40); };
const lines = t => String(t || "").split("\n").map(x => x.trim()).filter(Boolean);
let B = null;

const act = (type, extra = {}) => ({ type, text: "", speech: "", values: "", value: "", args: "", ...extra });
const cmd = (phrases = "", actions = [act("reply")], extra = {}) => ({ phrases, examples: "", description: "", confirm: false, atomic: false, actions, ...extra });
const TEMPLATES = {
  blank: { label: "С нуля", ui: () => ({ title: "", name: "", icon: "🧩", category: "Свои", description: "", commands: [cmd()] }) },
  links: { label: "🌐 Быстрые ссылки", ui: () => ({ title: "Мои сайты", name: "my_sites", icon: "🌐", category: "Интернет", description: "Открывает любимые сайты и ищет на них", commands: [
    cmd("открой почту\nпочта", [act("url", { value: "https://mail.google.com" }), act("reply", { text: "Открываю почту" })]),
    cmd("найди на озоне {query}", [act("url", { value: "https://www.ozon.ru/search/?text={query}" }), act("reply", { text: "Ищу «{query}» на Озоне" })])] }) },
  qa: { label: "💬 Вопрос — ответ", ui: () => ({ title: "Мои ответы", name: "my_answers", icon: "💬", category: "Свои", description: "Отвечает на ваши любимые вопросы", commands: [
    cmd("что у нас на обед", [act("random", { values: "Паста с курицей\nСуп и салат\nПицца — ты заслужил" })]),
    cmd("пароль от вайфая", [act("reply", { text: "Он написан на роутере, на наклейке снизу", speech: "Пароль написан на роутере, на наклейке снизу" })])] }) },
  launcher: { label: "🚀 Запуск программ", ui: () => ({ title: "Рабочий режим", name: "work_mode", icon: "🚀", category: "Продуктивность", description: "Одной фразой запускает всё для работы", commands: [
    cmd("включи рабочий режим", [act("run", { value: "notepad.exe" }), act("url", { value: "https://calendar.google.com" }), act("reply", { text: "Рабочий режим включён" })])] }) },
  chain: { label: "⛓ Цепочка команд", ui: () => ({ title: "Доброе утро", name: "good_morning", icon: "☀️", category: "Продуктивность", description: "Утренняя сводка одной фразой", commands: [
    cmd("доброе утро ассистент\nутренняя сводка", [act("macro", { values: "который час\nкакой сегодня день недели\nзаряд батареи" })])] }) },
};

function toUI(spec) {
  return { title: spec.title || "", name: spec.name || "", icon: spec.icon || "🧩", category: spec.category || "Свои", description: spec.description || "",
    commands: (spec.commands || []).map(c => cmd((c.phrases || []).join("\n"), (c.actions || []).map(a => act(a.type, { text: a.text || "", speech: a.speech || "", values: (a.values || []).join("\n"), value: a.value ?? "", args: a.args || "" })),
      { examples: (c.examples || []).join("\n"), description: c.description || "", confirm: !!c.confirm, atomic: !!c.atomic })) };
}
function collect() {
  const u = B.ui;
  return { zeta_plugin: 1, name: u.name, title: u.title, description: u.description, icon: u.icon, category: u.category, author: "Я",
    commands: u.commands.map(c => ({ phrases: lines(c.phrases), examples: lines(c.examples), description: c.description, confirm: c.confirm, atomic: c.atomic,
      actions: c.actions.map(a => {
        const o = { type: a.type };
        if (["reply"].includes(a.type)) { o.text = a.text; o.speech = a.speech; }
        else if (["type", "clipboard"].includes(a.type)) o.text = a.text;
        else if (["random", "macro"].includes(a.type)) o.values = lines(a.values);
        else if (a.type === "pause") o.value = parseFloat(a.value) || 1;
        else { o.value = a.value; if (a.type === "run") o.args = a.args; }
        return o;
      }) })) };
}
const slotsOf = phrases => [...(lines(phrases)[0] || "").matchAll(/\{(\w+)(?::\w+)?\}/g)].map(m => m[1]);

function openBuilder(spec, original) {
  B = { original: original || null, ui: spec ? toUI(spec) : TEMPLATES.blank.ui(), nameTouched: !!original, dirty: false };
  renderBuilder();
  $("#builder").classList.add("show");
  setTimeout(() => $("#bTitle")?.focus(), 200);
}
function tryCloseBuilder() {
  if (!$("#builder").classList.contains("show")) return false;
  const close = () => { $("#builder").classList.remove("show"); B = null; };
  if (B && B.dirty) confirmDialog("Закрыть без сохранения?", "Всё, что ты ввёл в конструкторе, пропадёт.", "Закрыть", close); else close();
  return true;
}
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#builder").classList.contains("show") && !$("#modal").classList.contains("show")) { e.stopPropagation(); e.preventDefault(); tryCloseBuilder(); } }, true);
$("#builder").addEventListener("mousedown", e => { if (e.target === $("#builder")) tryCloseBuilder(); });

function field(label, el, cls = "") { const d = h("div", cls); d.appendChild(h("label", "", esc(label))); d.appendChild(el); return d; }
function input(value, onInput, ph = "", cls = "txt") { const i = h("input", cls); i.value = value || ""; i.placeholder = ph; i.spellcheck = false; i.oninput = () => { B.dirty = true; onInput(i.value); }; return i; }
function area(value, onInput, ph = "", rows = 3) { const t = h("textarea", "txt"); t.value = value || ""; t.placeholder = ph; t.rows = rows; t.spellcheck = false; t.oninput = () => { B.dirty = true; onInput(t.value); }; return t; }
function insertAt(ta, text) { const s = ta.selectionStart ?? ta.value.length; ta.value = ta.value.slice(0, s) + text + ta.value.slice(ta.selectionEnd ?? s); ta.focus(); ta.setSelectionRange(s + text.length, s + text.length); ta.dispatchEvent(new Event("input")); }

function renderBuilder() {
  const root = $("#builder"), u = B.ui; root.innerHTML = "";
  const panel = h("div", "bpanel"); root.appendChild(panel);
  const head = h("div", "bhead", `<div><h2>${B.original ? "Редактировать плагин" : "Новый плагин"}</h2><small>Соберите команды из готовых действий. Нужно сложнее — после сохранения нажмите «В код».</small></div>`);
  const x = h("button", "icon-btn", '<svg class="i" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'); x.onclick = tryCloseBuilder; head.appendChild(x);
  const body = h("div", "bbody"), form = h("div", "bform");
  if (!B.original) {
    const tp = h("div", "tpls");
    Object.entries(TEMPLATES).forEach(([k, t]) => { const b = h("button", "cat", esc(t.label)); b.onclick = () => { B.ui = t.ui(); B.nameTouched = false; B.dirty = true; renderBuilder(); }; tp.appendChild(b); });
    form.append(h("label", "", "Начать с шаблона"), tp);
  }
  /* о плагине */
  const nameIn = input(u.name, v => { u.name = v.toLowerCase(); B.nameTouched = true; }, "my_plugin");
  const titleIn = input(u.title, v => { u.title = v; if (!B.nameTouched) { u.name = slug(v || "plugin"); nameIn.value = u.name; } }, "Например: Мои сайты"); titleIn.id = "bTitle";
  const g1 = h("div", "grid2"); g1.append(field("Название плагина", titleIn), field("Системное имя (латиницей, оно же имя файла)", nameIn));
  const iconIn = input(u.icon, v => u.icon = v, "🧩"); iconIn.style.width = "100%";
  const emo = h("div", "emojis"); EMOJIS.forEach(e => { const b = h("button", u.icon === e ? "on" : "", e); b.type = "button"; b.onclick = () => { u.icon = e; iconIn.value = e; B.dirty = true; $$("button", emo).forEach(z => z.classList.toggle("on", z === b)); }; emo.appendChild(b); });
  const catIn = input(u.category, v => u.category = v, "Свои"); catIn.setAttribute("list", "bCats");
  const dl = h("datalist"); dl.id = "bCats"; [...new Set(S.plugins.map(p => p.category))].forEach(c => dl.appendChild(h("option", "", "")).value = c);
  const g2 = h("div", "grid3"); const iconBox = h("div", ""); iconBox.append(h("label", "", "Иконка"), iconIn, emo);
  g2.append(iconBox, field("Категория", catIn), field("Описание", input(u.description, v => u.description = v, "Что умеет этот плагин")));
  form.append(g1, g2, dl);
  body.appendChild(form);
  /* команды */
  const sec = h("div", "bsec", "<h3>Команды</h3>"); const add = h("button", "btn ghost sm", "＋ Добавить команду"); add.onclick = () => { u.commands.push(cmd()); B.dirty = true; renderCommands(); }; sec.appendChild(add);
  body.appendChild(sec);
  const box = h("div", ""); box.id = "bCmds"; body.appendChild(box);
  /* подвал */
  const foot = h("div", "bfoot"); const err = h("div", "errbox"); err.id = "bErr";
  const cancel = h("button", "btn ghost", "Отмена"), save = h("button", "btn primary", B.original ? "Сохранить изменения" : "Создать плагин");
  cancel.onclick = tryCloseBuilder;
  save.onclick = async () => {
    save.disabled = true; const r = await api("/api/plugin/save", { spec: collect(), original: B.original }); save.disabled = false;
    if (r.ok) { B.dirty = false; tryCloseBuilder(); }
    else err.innerHTML = (r.errors || [r.error || "Не получилось сохранить"]).map(e => "• " + esc(e)).join("<br>");
  };
  foot.append(err, cancel, save);
  panel.append(head, body, foot);
  renderCommands();
}

function renderCommands() {
  const box = $("#bCmds"); box.innerHTML = ""; const cmds = B.ui.commands;
  cmds.forEach((c, ci) => {
    const el = h("div", "bcmd");
    const hd = h("div", "bcmd-h", `<b>Команда ${ci + 1}</b>`);
    if (cmds.length > 1) { const rm = h("button", "icon-btn", '<svg class="i" viewBox="0 0 24 24"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>'); rm.title = "Удалить команду"; rm.onclick = () => { cmds.splice(ci, 1); B.dirty = true; renderCommands(); }; hd.appendChild(rm); }
    const ph = area(c.phrases, v => { c.phrases = v; hintRefresh(); }, "открой почту\nпочта\nоткрой мою почту", 3);
    const hints = h("div", "hints");
    const hintRefresh = () => {
      hints.innerHTML = "<span>Каждая строка — вариант фразы. Вставить слот:</span>";
      [["{text}", "слово или слова"], ["{n:int}", "число"], ["{w:w}", "одно слово"]].forEach(([s, t]) => { const b = h("button", "", s); b.type = "button"; b.title = t; b.onclick = () => insertAt(ph, s); hints.appendChild(b); });
      const sl = slotsOf(c.phrases); if (sl.length) hints.appendChild(h("span", "", " · в действиях можно писать: " + sl.map(s => "{" + s + "}").join(" ")));
    };
    hintRefresh();
    el.append(hd, field("Что сказать", ph), hints);
    /* действия */
    const actBox = h("div", ""); actBox.appendChild(h("label", "", "Что делать (по порядку)"));
    const list = h("div", ""); actBox.appendChild(list);
    const drawActs = () => {
      list.innerHTML = "";
      c.actions.forEach((a, ai) => {
        const row = h("div", "bact");
        const sel = h("select"); Object.entries(S.actions).forEach(([k, label]) => { const o = h("option", "", esc(label)); o.value = k; if (k === a.type) o.selected = true; sel.appendChild(o); });
        sel.onchange = () => { Object.assign(a, act(sel.value)); B.dirty = true; drawActs(); };
        const fields = h("div", "fields"); actFields(a, fields);
        const rm = h("button", "icon-btn", '<svg class="i" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'); rm.title = "Убрать действие";
        rm.onclick = () => { if (c.actions.length > 1) { c.actions.splice(ai, 1); B.dirty = true; drawActs(); } else toast("Нужно хотя бы одно действие", "warn"); };
        row.append(sel, fields, rm); list.appendChild(row);
      });
    };
    drawActs();
    const addAct = h("button", "btn ghost sm", "＋ Действие"); addAct.onclick = () => { c.actions.push(act("reply")); B.dirty = true; drawActs(); }; actBox.appendChild(addAct);
    el.appendChild(actBox);
    /* дополнительно */
    const more = h("details", ""); more.innerHTML = '<summary style="cursor:pointer;color:var(--ink3);font-size:12.5px;margin-top:14px">Дополнительно: описание, перефразировки, подтверждение</summary>';
    const mo = h("div", "more-opts");
    mo.append(field("Описание команды", input(c.description, v => c.description = v, "Показывается в списке плагинов")),
      field("Перефразировки для смыслового поиска (по строке; только для команд без слотов)", area(c.examples, v => c.examples = v, "включи почту\nмне нужна почта", 2)));
    const chk = (label, key) => { const l = h("label", "chk"); const i = h("input"); i.type = "checkbox"; i.checked = c[key]; i.onchange = () => { c[key] = i.checked; B.dirty = true; }; l.append(i, document.createTextNode(label)); return l; };
    mo.append(chk("Спрашивать «да/нет» перед выполнением (для опасных действий)", "confirm"), chk("Не резать фразу на несколько команд (если в слоте свободный текст с «и»)", "atomic"));
    more.appendChild(mo); el.appendChild(more);
    /* проверка */
    const lt = h("div", "livetest"), tin = h("input", "txt"); tin.placeholder = "Проверить: скажи фразу — увидишь, сработает ли команда и что попадёт в слоты"; const tres = h("div", "tres"); tres.id = "tres" + ci;
    const run = debounce(async () => {
      if (!tin.value.trim()) { tres.textContent = ""; tres.className = "tres"; return; }
      const r = await api("/api/plugin/test", { spec: collect(), phrase: tin.value });
      if (r.ok === false) { tres.className = "tres warn"; tres.textContent = "Сначала исправь: " + (r.errors || [])[0]; return; }
      if (!r.matched) { tres.className = "tres no"; tres.textContent = "✗ Фраза не распознаётся ни одной командой"; return; }
      const slots = Object.entries(r.slots || {}).map(([k, v]) => `${k} = «${v}»`).join(", ");
      if (r.mine) { tres.className = "tres ok"; tres.textContent = `✓ Сработает команда «${r.phrase}»` + (slots ? ` · ${slots}` : ""); }
      else { tres.className = "tres warn"; tres.textContent = `⚠ Эту фразу перехватит «${r.plugin}» (команда «${r.phrase}»). Измени формулировку.`; }
    }, 250);
    tin.oninput = run; lt.appendChild(tin); el.append(lt, tres);
    box.appendChild(el);
  });
}

function actFields(a, f) {
  const t = a.type;
  if (t === "reply") { f.append(area(a.text, v => a.text = v, "Что ответить. Можно со слотами: Ищу «{query}»", 2), input(a.speech, v => a.speech = v, "Что произнести голосом, если иначе (необязательно)")); }
  else if (t === "random") f.append(area(a.values, v => a.values = v, "Один вариант на строку — ответ выбирается случайно", 3));
  else if (t === "url") f.append(input(a.value, v => a.value = v, "https://example.com/search?q={query}"));
  else if (t === "run") {
    const pathIn = input(a.value, v => a.value = v, "Путь к программе или файлу, например notepad.exe"), pick = h("button", "btn ghost sm", "Обзор…"); pick.type = "button";
    pick.onclick = async () => { const r = await api("/api/apps/pick"); if (r.path) { a.value = r.path; pathIn.value = r.path; B.dirty = true; } };
    const row = h("div", "with-btn"); row.append(pathIn, pick); f.append(row, input(a.args, v => a.args = v, "Аргументы (необязательно)"));
  }
  else if (t === "keys") f.append(input(a.value, v => a.value = v, "ctrl+alt+d  ·  win+d  ·  ctrl+shift+esc  ·  playpause"));
  else if (t === "type") f.append(area(a.text, v => a.text = v, "Этот текст напечатается в окне, которое сейчас в фокусе (через секунду)", 2));
  else if (t === "clipboard") f.append(area(a.text, v => a.text = v, "Этот текст попадёт в буфер обмена", 2));
  else if (t === "macro") f.append(area(a.values, v => a.values = v, "Команды ассистента, по одной на строку: который час · включи музыку", 3));
  else if (t === "pause") { const n = input(a.value || "1", v => a.value = v, "секунды"); n.type = "number"; n.min = 0.1; n.max = 10; n.step = 0.1; f.append(n); }
}
