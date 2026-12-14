"use strict";
/* Zeta — интерфейс. Без фреймворков: состояние приходит с /api/state, события — по SSE (/api/events). */
const T = window.ZETA_TOKEN;
const root = document.documentElement;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const h = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const api = (path, body) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Zeta-Token": T }, body: JSON.stringify(body || {}) })
  .then(r => r.json()).catch(() => ({}));
const wait = ms => new Promise(r => setTimeout(r, ms));
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

const CAT_HUE = { "Система": 262, "Продуктивность": 205, "Ввод": 160, "Интернет": 190, "Развлечения": 320, "Здоровье": 140, "Файлы": 35, "Прочее": 230 };
const SUGGEST = [["🕐", "который час"], ["⏱", "таймер на 5 минут"], ["📸", "сделай скриншот"], ["🔋", "заряд батареи"], ["🎵", "включи музыку"], ["✅", "добавь задачу купить хлеб"]];
const ICON = {
  spark: '<svg class="i" viewBox="0 0 24 24"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/></svg>',
  chev: '<svg class="i" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>',
  speak: '<svg class="i" viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>',
  copy: '<svg class="i" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
};
const PRESETS = { violet: ["#8b6cff", "#38bdf8", "#f472b6"], ocean: ["#4f8dff", "#22d3ee", "#a78bfa"], sunset: ["#ff6b8b", "#ffb347", "#c084fc"], emerald: ["#19c37d", "#22d3ee", "#a3e635"] };
const PTT_LABELS = { "right ctrl": "Правый Ctrl", "right alt": "Правый Alt", "right shift": "Правый Shift", f8: "F8", f9: "F9", "scroll lock": "Scroll Lock", off: "Выкл" };
const MODE_LABELS = [["off", "Выкл"], ["voice", "На голос"], ["replies", "Ответы"], ["all", "Всё"]];

let S = null;                    // состояние с сервера
let plQuery = "", plCat = "Все";
const hist = []; let histI = 0;

/* ===================== оформление ===================== */
const mq = matchMedia("(prefers-color-scheme: dark)");
function applyAppearance() {
  const st = S.settings;
  root.dataset.accent = st.accent;
  root.dataset.theme = st.theme === "auto" ? (mq.matches ? "dark" : "light") : st.theme;
  root.classList.toggle("lite", st.effects === "lite");
  if (st.accent === "custom" && st.accent_colors) st.accent_colors.forEach((c, i) => root.style.setProperty(`--c${i + 1}`, c));
  else [1, 2, 3].forEach(i => root.style.removeProperty(`--c${i}`));
}
mq.addEventListener("change", () => { if (S && S.settings.theme === "auto") applyAppearance(); });
document.addEventListener("visibilitychange", () => root.classList.toggle("paused", document.hidden));   // свёрнуто — анимации на паузу

/* ===================== запуск ===================== */
async function boot() {
  S = await fetch("/api/state", { headers: { "X-Zeta-Token": T } }).then(r => r.json());
  $$(".view:not(.active)").forEach(v => v.classList.add("gone"));
  applyAppearance();
  applyName();
  buildSuggest();
  (S.chat || []).forEach(m => addMsg(m.kind, m.text, { restore: true, ts: m.ts, speech: m.speech, asrMs: m.asr_ms }));
  renderContext(S.context);
  setMic(S.mic);
  setSemantic(S.semantic);
  setSpeaking(!!S.tts.speaking);
  updateHint();
  renderPlugins();
  renderApps();
  renderMemory();
  renderSettings();
  placeGlow();
  connect();
}

let firstOpen = true;
function connect() {
  const es = new EventSource("/api/events?t=" + encodeURIComponent(T));
  es.onmessage = e => handle(JSON.parse(e.data));
  es.onopen = () => { if (!firstOpen) toast("Связь восстановлена", "ok"); firstOpen = false; };
  es.onerror = () => { if (!firstOpen) toast("Нет связи с ассистентом…", "warn"); };
}

/* ===================== события ===================== */
function handle(ev) {
  switch (ev.kind) {
    case "user": removeActions(); addMsg("user", ev.text, { ts: ev.ts, asrMs: ev.asr_ms }); break;
    case "zeta": showTyping(false); addMsg("zeta", ev.text, { pending: ev.pending, ts: ev.ts, speech: ev.speech }); break;
    case "note": showTyping(false); addMsg("note", ev.text); break;
    case "sys": addMsg("sys", ev.text); break;
    case "typing": showTyping(ev.on); break;
    case "done": if (!ev.busy) showTyping(false); break;
    case "toast": toast(ev.text, ev.level, ev.title); break;
    case "mic": setMic(ev.state); break;
    case "level": setLevel(ev.v); break;
    case "partial": setPartial(ev.text); break;
    case "speaking": setSpeaking(ev.on); break;
    case "tts_level": ttsTarget = Math.max(ttsTarget, ev.v); break;
    case "context": renderContext(ev); break;
    case "memory": S.memory = { enabled: ev.enabled, profile: ev.profile, facts: ev.facts }; renderMemory(); break;
    case "badges": setSemantic(ev.semantic); break;
    case "name": S.name = ev.name; applyName(); break;
    case "settings": S.settings[ev.key] = ev.value; updateHint(); break;
    case "voice_ready": S.voice.ready = ev.ready; break;
    case "plugins": S.plugins = ev.plugins; S.plugin_errors = ev.errors || []; renderPlugins(); break;
    case "apps": S.apps = ev.apps; renderApps(); break;
    case "focus_plugin": focusPlugin(ev.name); break;
    case "cleared": msgs.innerHTML = ""; $("#hero").classList.remove("gone"); showTyping(false); break;
    case "ask_download": askDownload(ev.items, ev.then, ev.remember); break;
    case "dl": showDownload(ev); break;
    case "dl_done": downloadDone(ev); break;
  }
}

/* ===================== присутствие ассистента (сфера) ===================== */
let busyTyping = false, speaking = false;
const orbs = () => [$("#brandOrb"), $("#heroOrb"), $("#presence"), ...$$(".msg.speaking-now .orb")];
function setLvl(v) { const s = v.toFixed(3); orbs().forEach(o => o.style.setProperty("--lvl", s)); micBtn.style.setProperty("--lvl", s); }
function updateState() {
  const listening = S.mic === "on";
  const label = speaking ? "Говорю…" : listening ? "Слушаю…" : busyTyping ? "Думаю…" : null;
  $("#chatSub").textContent = label || (S.context && S.context.enabled && S.context.slots && S.context.items.length
    ? "Можно уточнить: «а на 10 минут», «а для калькулятора»" : "Пиши или говори — команды выполняются сразу");
  $("#chatSub").style.color = label ? "var(--primary)" : "";
  orbs().forEach(o => { o.classList.toggle("speaking", speaking); o.classList.toggle("thinking", !speaking && busyTyping); });
  [$("#heroOrb"), $("#brandOrb"), $("#presence")].forEach(o => o.classList.toggle("listening", listening && !speaking));
}
let ttsTarget = 0, ttsCur = 0, ttsRaf = 0;
function setSpeaking(on) {
  speaking = on; S.tts.speaking = on;
  $("#stopSpeak").classList.toggle("show", on);
  $$(".msg.speaking-now").forEach(m => m.classList.remove("speaking-now"));
  if (on) { const last = $$(".msg.zeta").pop(); if (last) last.classList.add("speaking-now"); if (!ttsRaf) ttsRaf = requestAnimationFrame(ttsLoop); }
  updateState();
}
function ttsLoop() {
  ttsRaf = 0;
  ttsCur += (ttsTarget - ttsCur) * 0.4; ttsTarget *= 0.86;
  setLvl(ttsCur);
  if (speaking || ttsCur > 0.01) ttsRaf = requestAnimationFrame(ttsLoop); else setLvl(0);
}
$("#stopSpeak").onclick = () => api("/api/tts/stop");

/* ===================== чат ===================== */
const msgs = $("#msgs"), scroller = $("#scroll");
const fmtTime = ts => new Date((ts || Date.now() / 1000) * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
function scrollDown() { requestAnimationFrame(() => scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" })); }
function actBtn(icon, title, fn) { const b = h("button", "", icon); b.title = title; b.onclick = fn; return b; }

function addMsg(kind, text, o = {}) {
  showTyping(false);
  $("#hero").classList.add("gone");
  const m = h("div", `msg ${kind}${o.restore ? " restore" : ""}`);
  if (kind === "zeta") m.appendChild(h("div", "orb"));
  const b = h("div", "bubble");
  if (kind === "note") b.innerHTML = ICON.spark + `<span>${esc(text.replace(/^≈\s*/, ""))}</span>`;
  else b.textContent = text;
  if (kind === "user" || kind === "zeta") {
    const clean = text.replace(/^🎤\s*/, "");
    const bw = h("div", "bw"); bw.append(b, h("div", "ts", fmtTime(o.ts) + (o.asrMs != null ? ` · распознано за ${o.asrMs} мс` : "") + (o.speech ? ' · <span class="sp" title="Голосом звучит другой текст">🔊 озвучка отличается</span>' : "")));
    if (o.speech) b.title = "Голосом: " + o.speech;
    m.appendChild(bw);
    const acts = h("div", "acts");
    if (kind === "zeta") acts.appendChild(actBtn(ICON.speak, o.speech ? "Прочитать вслух (озвучка отличается от текста)" : "Прочитать вслух", () => api("/api/tts/say", { text: o.speech || clean })));
    acts.appendChild(actBtn(ICON.copy, "Копировать", () => { navigator.clipboard?.writeText(clean); toast("Скопировано", "ok"); }));
    m.appendChild(acts);
  } else m.appendChild(b);
  msgs.appendChild(m);
  while (msgs.children.length > 400) msgs.firstChild.remove();       // не раздуваем DOM
  if (o.pending) {
    const a = h("div", "actions");
    const yes = h("button", "btn primary sm", "Да"), no = h("button", "btn ghost sm", "Нет");
    yes.onclick = () => { removeActions(); api("/api/submit", { text: "да" }); };
    no.onclick = () => { removeActions(); api("/api/submit", { text: "нет" }); };
    a.append(yes, no); msgs.appendChild(a);
  }
  if (!o.restore) scrollDown(); else scroller.scrollTop = scroller.scrollHeight;
}
function removeActions() { $$(".actions", msgs).forEach(e => e.remove()); }

let typingEl = null;
function showTyping(on) {
  busyTyping = !!on; updateState();
  if (on && !typingEl) {
    typingEl = h("div", "msg zeta typing-row");
    typingEl.append(h("div", "orb thinking"), h("div", "bubble typing", "<i></i><i></i><i></i>"));
    msgs.appendChild(typingEl); scrollDown();
  } else if (!on && typingEl) { typingEl.remove(); typingEl = null; }
}

function buildSuggest() {
  const box = $("#suggest"); box.innerHTML = "";
  SUGGEST.forEach(([ic, t], i) => {
    const b = h("button", "sg spot", `<b>${ic}</b><span>${esc(t)}</span>`);
    b.style.setProperty("--i", i);
    b.onclick = () => api("/api/submit", { text: t });
    box.appendChild(b);
  });
}

$("#composer").addEventListener("submit", e => {
  e.preventDefault();
  const inp = $("#input"), text = inp.value.trim();
  if (!text) return;
  hist.push(text); histI = hist.length;
  inp.value = "";
  api("/api/submit", { text });
});
$("#input").addEventListener("keydown", e => {
  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    if (!hist.length) return;
    e.preventDefault();
    histI = Math.max(0, Math.min(hist.length, histI + (e.key === "ArrowUp" ? -1 : 1)));
    e.target.value = hist[histI] || "";
  }
});
let micTimer = null, micHolding = false;
const micEl = $("#mic");
micEl.addEventListener("pointerdown", e => {
  if (e.button !== 0) return;
  micEl.setPointerCapture(e.pointerId); micHolding = false;
  micTimer = setTimeout(() => { if (S.settings.speech_backend === "gigaam" && S.mic === "off") { micHolding = true; api("/api/ptt", { down: true }); } }, 220);
});
function micRelease(cancel) {
  if (micTimer === null) return;
  clearTimeout(micTimer); micTimer = null;
  if (micHolding) { micHolding = false; api("/api/ptt", { down: false, cancel }); } else if (!cancel) api("/api/mic");
}
micEl.addEventListener("pointerup", () => micRelease(false));
micEl.addEventListener("pointercancel", () => micRelease(true));
micEl.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); api("/api/mic"); } });
function updateHint() {
  const k = S.settings.ptt_key;
  $("#pttHint").innerHTML = (k && k !== "off" && S.settings.speech_backend === "gigaam" ? `<kbd>${esc(PTT_LABELS[k] || k)}</kbd> — держи и говори<br>` : "") +
    "<kbd>Ctrl</kbd><kbd>Alt</kbd><kbd>Z</kbd> — слушать до паузы";
}
$("#clearChat").onclick = () => api("/api/chat/clear");
$("#ctxRepeat").onclick = () => api("/api/submit", { text: "повтори" });
$("#ctxClear").onclick = () => api("/api/context/clear");

function renderContext(c) {
  S.context = c;
  const bar = $("#ctxbar");
  const items = (c && c.enabled) ? (c.items || []) : [];
  bar.classList.toggle("show", items.length > 0);
  const box = $("#ctxChips"); box.innerHTML = "";
  items.slice(0, 3).forEach(t => {
    const b = h("button", "ctx-chip", esc(t)); b.title = "Выполнить ещё раз";
    b.onclick = () => api("/api/submit", { text: t });
    box.appendChild(b);
  });
  updateState();
}

function setSemantic(on) {
  S.semantic = !!on;
  $("#semBadge .dot").className = "dot" + (on ? " on" : "");
  $("#semBadge span:last-child").textContent = on ? "Смысловой поиск включён" : "Смысловой поиск выключен";
  $("#stSem .dot").className = "dot" + (on ? " on" : "");
  $("#stSem span").textContent = on ? "Смысловой поиск: да" : "Смысловой поиск: нет";
}
function applyName() {
  $$("[data-name]").forEach(e => e.textContent = S.name);
  document.title = S.name;
  $("#input").placeholder = `Напиши команду для ${S.name}…`;
}

/* ===================== микрофон и волна ===================== */
const wrap = $("#inputWrap"), micBtn = $("#mic"), wave = $("#wave"), wctx = wave.getContext("2d");
let levels = new Array(72).fill(0), cur = 0, target = 0, raf = 0, tphase = 0, frame = 0;
function setLevel(v) { target = Math.max(target, v); }
function setPartial(t) {
  const el = $("#waveText");
  el.textContent = t || (S.mic === "loading" ? "Распознаю…" : "Слушаю…");
  el.classList.toggle("idle", !t);
}
function setMic(state) {
  S.mic = state;
  micBtn.classList.toggle("on", state === "on");
  micBtn.classList.toggle("loading", state === "loading");
  wrap.classList.toggle("listening", state === "on");
  wrap.classList.toggle("loading", state === "loading");
  $("#stMic .dot").className = "dot" + (state === "on" ? " rec" : state === "loading" ? " wait" : "");
  $("#stMic span").textContent = state === "on" ? "Микрофон слушает" : state === "loading" ? "Микрофон: загрузка…" : "Микрофон выключен";
  setPartial("");
  if (state !== "off") { sizeWave(); if (!raf) raf = requestAnimationFrame(drawWave); } else target = 0;
  updateState();
}
function sizeWave() {
  const r = wave.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  wave.width = r.width * d; wave.height = r.height * d; wctx.setTransform(d, 0, 0, d, 0, 0);
}
window.addEventListener("resize", debounce(() => { if (S && S.mic !== "off") sizeWave(); placeGlow(); }, 120));
function drawWave() {
  raf = 0;
  if (S.mic === "off" && Math.max(...levels) < 0.01) { wctx.clearRect(0, 0, wave.width, wave.height); setLvl(0); return; }
  frame++; tphase += 0.12;
  if (S.mic === "loading") target = 0.3 + 0.25 * Math.sin(tphase);
  cur += (target - cur) * 0.3; target *= 0.9;
  if (frame % 2 === 0) { levels.push(S.mic === "off" ? 0 : cur); levels.shift(); }
  if (!speaking) setLvl(cur);
  const w = wave.clientWidth, hh = wave.clientHeight;
  wctx.clearRect(0, 0, w, hh);
  const x0 = w * 0.6, x1 = w - 28, n = levels.length, step = (x1 - x0) / n;
  const cs = getComputedStyle(root);
  const g = wctx.createLinearGradient(x0, 0, x1, 0);
  g.addColorStop(0, cs.getPropertyValue("--c1")); g.addColorStop(.55, cs.getPropertyValue("--c2")); g.addColorStop(1, cs.getPropertyValue("--c3"));
  wctx.strokeStyle = g; wctx.lineCap = "round"; wctx.lineWidth = Math.max(2, step * 0.55);
  levels.forEach((v, i) => {
    const amp = Math.max(3, Math.min(hh * 0.78, v * hh * 1.5)), x = x0 + i * step + step / 2;
    wctx.globalAlpha = 0.25 + 0.75 * (i / n);
    wctx.beginPath(); wctx.moveTo(x, hh / 2 - amp / 2); wctx.lineTo(x, hh / 2 + amp / 2); wctx.stroke();
  });
  wctx.globalAlpha = 1;
  raf = requestAnimationFrame(drawWave);
}

/* ===================== навигация ===================== */
function placeGlow() {
  const a = $(".nav.active"), g = $("#navGlow");
  if (!a) return;
  g.style.setProperty("--y", a.offsetTop + "px"); g.style.height = a.offsetHeight + "px";
}
function go(name) {
  const target = $("#view-" + name), curView = $(".view.active");
  if (curView === target) return;
  $$(".nav").forEach(b => b.classList.toggle("active", b.dataset.view === name));
  target.classList.remove("gone"); void target.offsetWidth;          // дать браузеру отрисовать «из скрытого»
  curView.classList.remove("active"); target.classList.add("active");
  setTimeout(() => { if (!curView.classList.contains("active")) curView.classList.add("gone"); }, 700);   // скрытые панели не считаем и не рисуем
  placeGlow();
  if (name === "chat") setTimeout(() => $("#input").focus(), 300);
}
$$(".nav").forEach(b => b.onclick = () => go(b.dataset.view));
document.addEventListener("pointermove", e => {
  const s = e.target.closest && e.target.closest(".spot");
  if (!s) return;
  const r = s.getBoundingClientRect();
  s.style.setProperty("--mx", (e.clientX - r.left) + "px"); s.style.setProperty("--my", (e.clientY - r.top) + "px");
}, { passive: true });

/* ===================== ripple (MD3) ===================== */
const RIPPLE = ".btn, .nav, .cat, .seg button, .sg, .ctx-chip, .icon-btn, .acts button, .pal li";
document.addEventListener("pointerdown", e => {
  const el = e.target.closest && e.target.closest(RIPPLE);
  if (!el || el.disabled) return;
  const r = el.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  const size = 2 * Math.hypot(Math.max(x, r.width - x), Math.max(y, r.height - y));
  const wave = h("span", "ripple");
  wave.style.cssText = `width:${size}px;height:${size}px;left:${x - size / 2}px;top:${y - size / 2}px`;
  el.classList.add("rippled"); el.appendChild(wave);
  wave.addEventListener("animationend", () => wave.remove());
  setTimeout(() => wave.remove(), 900);          // окно могло быть на паузе, и animationend не придёт
}, { passive: true });

/* ===================== тосты ===================== */
function toast(text, level = "info", title) {
  const t = h("div", `toast ${level}`);
  const names = { info: S ? S.name : "Zeta", ok: "Готово", warn: "Внимание", err: "Ошибка" };
  t.innerHTML = `<b>${esc(title && title !== "Zeta" ? title : names[level] || names.info)}</b>${esc(text)}<div class="bar"></div>`;
  $("#toasts").appendChild(t);
  t.style.setProperty("--t", "3600ms");
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 400); }, 3600);
}

/* ===================== палитра команд (Ctrl+K) ===================== */
const pal = $("#pal"), palIn = $("#palIn"), palList = $("#palList");
let palItems = [], palSel = 0;
const phHtml = s => esc(s).replace(/\{(\w+)(?::\w+)?\}/g, (_, n) => `<em>‹${n}›</em>`);
function palSource() {
  const out = [];
  S.plugins.filter(p => p.enabled).forEach(p => p.commands.forEach(c => out.push({
    icon: p.icon, phrase: c.phrases[0], all: c.phrases, plugin: p.title, desc: c.description || "",
    hay: (c.phrases.join(" ") + " " + p.title + " " + (c.description || "")).toLowerCase(), slots: /\{/.test(c.phrases[0]),
  })));
  return out;
}
function renderPal() {
  const words = palIn.value.toLowerCase().split(/\s+/).filter(Boolean);
  palItems = palSource().filter(i => words.every(w => i.hay.includes(w))).slice(0, 40);
  palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  palList.innerHTML = "";
  if (!palItems.length) { palList.appendChild(h("div", "pal-empty", "Ничего не найдено")); return; }
  palItems.forEach((it, i) => {
    const li = h("li", i === palSel ? "on" : "", `<span class="ic">${esc(it.icon)}</span><div><b>${phHtml(it.phrase)}</b><small>${esc(it.plugin)}${it.desc ? " · " + esc(it.desc) : ""}</small></div><span class="go">${it.slots ? "подставить" : "выполнить"}</span>`);
    li.onclick = () => palChoose(it); li.onmouseenter = () => { palSel = i; $$("li", palList).forEach((x, j) => x.classList.toggle("on", j === i)); };
    palList.appendChild(li);
  });
}
function palChoose(it) {
  closePal();
  if (!it.slots) { go("chat"); api("/api/submit", { text: it.phrase }); return; }
  go("chat"); const inp = $("#input"); inp.value = it.phrase.split("{")[0]; setTimeout(() => { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }, 350);
}
function openPal() { pal.classList.add("show"); palIn.value = ""; palSel = 0; renderPal(); palIn.focus(); }
function closePal() { pal.classList.remove("show"); }
palIn.oninput = () => { palSel = 0; renderPal(); };
palIn.onkeydown = e => {
  if (e.key === "ArrowDown") { e.preventDefault(); palSel = Math.min(palItems.length - 1, palSel + 1); renderPal(); $(".on", palList)?.scrollIntoView({ block: "nearest" }); }
  else if (e.key === "ArrowUp") { e.preventDefault(); palSel = Math.max(0, palSel - 1); renderPal(); $(".on", palList)?.scrollIntoView({ block: "nearest" }); }
  else if (e.key === "Enter" && palItems[palSel]) palChoose(palItems[palSel]);
};
pal.addEventListener("mousedown", e => { if (e.target === pal) closePal(); });
$("#palBtn").onclick = openPal;
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.classList.contains("show") ? closePal() : openPal(); return; }
  if (e.key === "Escape") {
    if (pal.classList.contains("show")) closePal();
    else if ($("#modal").classList.contains("show")) $("#modal").classList.remove("show");
    else if (speaking) api("/api/tts/stop");
    else if (document.activeElement === $("#input")) $("#input").value = "";
    return;
  }
  if (e.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) { e.preventDefault(); go("chat"); $("#input").focus(); }
});

/* ===================== плагины ===================== */
function renderPlugins() {
  const cats = ["Все", ...new Set(S.plugins.map(p => p.category))];
  const box = $("#plCats"); box.innerHTML = "";
  cats.forEach(c => {
    const n = c === "Все" ? S.plugins.length : S.plugins.filter(p => p.category === c).length;
    const b = h("button", "cat" + (c === plCat ? " on" : ""), `${esc(c)} <small style="opacity:.6">${n}</small>`);
    b.onclick = () => { plCat = c; renderPlugins(); };
    box.appendChild(b);
  });
  const active = S.plugins.filter(p => p.enabled).reduce((a, p) => a + p.commands.length, 0);
  $("#plugSub").textContent = `Плагинов: ${S.plugins.length} · активных команд: ${active}`;
  const q = plQuery.trim().toLowerCase();
  const list = S.plugins.filter(p => (plCat === "Все" || p.category === plCat) &&
    (!q || (p.title + " " + p.description + " " + p.category + " " + p.commands.map(c => c.phrases.join(" ") + c.description).join(" ")).toLowerCase().includes(q)));
  const errs = $("#plErrs");
  errs.innerHTML = (S.plugin_errors || []).length ? "<b>Не загрузились плагины:</b><br>" + S.plugin_errors.map(e => esc(e)).join("<br>") : "";
  const cards = $("#cards");
  const open = new Set($$(".card.open", cards).map(c => c.dataset.name));
  cards.innerHTML = "";
  if (!list.length) cards.appendChild(h("div", "empty", "Ничего не найдено"));
  const frag = document.createDocumentFragment();
  list.forEach((p, i) => frag.appendChild(cardEl(p, i, open.has(p.name))));
  cards.appendChild(frag);
  if (pendingFocus) {
    const el = $(`.card[data-name="${pendingFocus}"]`, cards);
    pendingFocus = null;
    if (el) { el.classList.add("open", "flash"); setTimeout(() => el.scrollIntoView({ behavior: "smooth", block: "center" }), 350); setTimeout(() => el.classList.remove("flash"), 2000); }
  }
}
function cardEl(p, i, open) {
  const el = h("article", `card spot${p.enabled ? "" : " off"}${open ? " open" : ""}`);
  el.dataset.name = p.name; el.style.setProperty("--i", Math.min(i, 14));
  const cmds = p.commands.map(c => `<div class="cmd">${c.phrases.slice(0, 3).map(x => `<span class="ph">${phHtml(x)}</span>`).join("")}` +
    `${c.examples ? `<span class="tag" title="Перефразировки для смыслового поиска">≈ ${c.examples}</span>` : ""}${c.meta ? '<span class="tag m">контекст</span>' : ""}` +
    `${c.description ? `<p>${esc(c.description)}</p>` : ""}</div>`).join("");
  el.innerHTML = `<div class="top"><div class="tile" style="--h:${CAT_HUE[p.category] ?? 230}">${esc(p.icon)}</div>` +
    `<div style="flex:1;min-width:0"><h3>${esc(p.title)}</h3><div class="meta">${esc(p.category)} · v${esc(p.version)} · ${esc(p.author)}</div></div><div class="ctl"></div></div>` +
    `<p class="desc">${esc(p.description)}</p><div class="foot"><span>${p.commands.length} команд</span><span class="more">Фразы ${ICON.chev}</span></div>` +
    `<div class="cmds"><div>${cmds}</div></div>`;
  if (!p.builtin) el.querySelector("h3").insertAdjacentHTML("beforeend", `<span class="mine">${p.kind === "json" ? "конструктор" : "Python"}</span>`);
  const ctl = $(".ctl", el);
  if (p.locked) ctl.appendChild(h("span", "lock", "базовый"));
  else {
    const s = sw(p.enabled, v => { p.enabled = v; el.classList.toggle("off", !v); api("/api/plugin", { name: p.name, enabled: v }); });
    s.onclick = e => { e.stopPropagation(); s._click(); };
    ctl.appendChild(s);
  }
  if (!p.builtin) {                      // свои плагины: изменить / в код / удалить
    const tools = h("div", "tools");
    const mk = (label, fn, cls = "ghost") => { const b = h("button", "btn " + cls, label); b.onclick = e => { e.stopPropagation(); fn(); }; return b; };
    if (p.kind === "json") {
      tools.append(mk("✎ Изменить", async () => { const r = await api("/api/plugin/spec", { name: p.name }); if (r.spec) openBuilder(r.spec, p.name); else toast(r.error || "Не получилось открыть", "err"); }),
        mk("</> В код", () => confirmDialog("Перевести в Python?", "Плагин станет обычным файлом .py — править его можно будет только в коде, конструктор для него отключится. JSON-копия уйдёт в plugins/.deleted.", "Перевести",
          async () => { const r = await api("/api/plugin/code", { name: p.name }); if (r.error) toast(r.error, "err"); })));
    } else tools.append(mk("</> Открыть код", () => api("/api/plugin/open", { name: p.name })));
    tools.append(mk("Удалить", () => confirmDialog(`Удалить «${p.title}»?`, "Файл плагина уйдёт в plugins/.deleted — его можно вернуть вручную.", "Удалить", () => api("/api/plugin/delete", { name: p.name })), "danger"));
    el.insertBefore(tools, el.querySelector(".cmds"));
  }
  if ((p.settings || []).length) {
    const need = p.settings.some(s => s.type === "secret" && !s.filled);
    const b = h("button", "btn sm " + (need ? "primary" : "ghost"), need ? "⚙ Добавить ключ" : "⚙ Настройки");
    b.onclick = e => { e.stopPropagation(); pluginSettings(p); };
    let tools = $(".tools", el);
    if (!tools) { tools = h("div", "tools"); el.insertBefore(tools, el.querySelector(".cmds")); }
    tools.prepend(b);
  }
  el.onclick = e => { if (!e.target.closest(".cmd, .tools")) el.classList.toggle("open"); };
  return el;
}
function pluginSettings(p) {
  const m = $("#modal"); m.innerHTML = "";
  const d = h("div", "dialog psettings");
  d.appendChild(h("h3", "", esc(p.title)));
  const fields = p.settings.map(s => {
    const box = h("div", "pset");
    let input;
    if (s.type === "bool") {
      input = sw(!!s.value, () => {});
      const line = h("div", "pset-line", `<span>${esc(s.title)}</span>`); line.appendChild(input); box.appendChild(line);
    } else {
      input = txt(s.type === "secret" ? "" : s.value, s.type === "secret" && s.filled ? "сохранён — оставьте пустым, чтобы не менять" : "");
      if (s.type === "secret") { input.type = "password"; input.autocomplete = "off"; }
      box.append(h("label", "", esc(s.title)), input);
    }
    if (s.help) box.appendChild(h("small", "", esc(s.help)));
    d.appendChild(box);
    return { s, input };
  });
  const close = () => { m.classList.remove("show"); m.innerHTML = ""; };
  const send = async values => { const r = await api("/api/plugin/settings", { name: p.name, values }); if (r.error) toast(r.error, "err"); else close(); };
  const btns = h("div", "btns"), no = h("button", "btn ghost", "Отмена"), ok = h("button", "btn primary", "Сохранить");
  no.onclick = close;
  ok.onclick = () => send(Object.fromEntries(fields.map(({ s, input }) => [s.key, s.type === "bool" ? input.getAttribute("aria-checked") === "true" : input.value])));
  const secrets = p.settings.filter(s => s.type === "secret" && s.filled);
  if (secrets.length) {
    const del = h("button", "btn danger", "Удалить ключ");
    del.onclick = () => send(Object.fromEntries(secrets.map(s => [s.key, null])));
    btns.appendChild(del);
  }
  btns.append(no, ok); d.appendChild(btns); m.appendChild(d); m.classList.add("show");
}
$("#plSearch").oninput = debounce(e => { plQuery = e.target.value; renderPlugins(); }, 90);
$("#plReload").onclick = () => api("/api/plugins/reload");
$("#plFolder").onclick = () => api("/api/open", { what: "plugins" });
$("#plNew").onclick = () => api("/api/plugins/new");
$("#plCreate").onclick = () => openBuilder();
let pendingFocus = null;
function focusPlugin(name) {
  pendingFocus = name; plCat = "Все"; plQuery = ""; $("#plSearch").value = "";
  go("plugins");
  setTimeout(renderPlugins, 120);
}

/* ===================== элементы настроек ===================== */
function sw(value, onChange) {
  const b = h("button", "sw", "<i></i>"); b.setAttribute("role", "switch"); b.setAttribute("aria-checked", !!value);
  b._click = () => { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", v); onChange(v); };
  b.onclick = b._click;
  return b;
}
/* options: ["a","b"] или [["a","Подпись"], …]; marks — значения, помеченные точкой (нужно скачать) */
function seg(options, value, onChange, marks = []) {
  const opts = options.map(o => Array.isArray(o) ? o : [o, o]);
  const el = h("div", "seg"); el.style.setProperty("--n", opts.length);
  const set = v => { el.style.setProperty("--i", opts.findIndex(o => o[0] === v)); $$("button", el).forEach(b => b.classList.toggle("on", b.dataset.v === v)); };
  opts.forEach(([v, label]) => {
    const b = h("button", "", esc(label) + (marks.includes(v) ? '<span class="mark" title="Нужно скачать"></span>' : "")); b.dataset.v = v;
    b.onclick = () => { set(v); onChange(v); }; el.appendChild(b);
  });
  set(value);
  return el;
}
async function setSetting(key, value, quiet) {
  const r = await api("/api/settings", { key, value });
  if (r && r.key) { S.settings[r.key] = r.value; if (!quiet) toast("Сохранено", "ok"); }
  else if (r && r.error) toast(r.error, "err");
  return r;
}
function row(title, sub, ...ctls) {
  const r = h("div", "row mrow");
  r.innerHTML = `<div><b>${esc(title)}</b>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`;
  const c = h("div", "ctl"); c.append(...ctls); r.appendChild(c);
  return r;
}
function card(title, ...rows) {
  const frag = document.createDocumentFragment();
  frag.appendChild(h("h4", "", esc(title)));
  const c = h("div", "sc"); c.append(...rows); frag.appendChild(c);
  return frag;
}
function txt(value, ph, w) { const i = h("input", "txt"); i.value = value || ""; i.placeholder = ph || ""; i.spellcheck = false; if (w) i.style.width = w; return i; }
function range(min, max, step, value, onInput, onChange) {
  const r = h("input", "range"); r.type = "range"; r.min = min; r.max = max; r.step = step; r.value = value;
  const paint = () => r.style.setProperty("--p", ((r.value - r.min) / (r.max - r.min) * 100) + "%"); paint();
  r.oninput = () => { paint(); onInput && onInput(parseFloat(r.value)); }; r.onchange = () => onChange(parseFloat(r.value));
  return r;
}

/* цвета */
const hex2rgb = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
function rgb2hex(r, g, b) { return "#" + [r, g, b].map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join(""); }
function hex2hsl(c) {
  let [r, g, b] = hex2rgb(c).map(v => v / 255); const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2; let hh = 0, s = 0;
  if (mx !== mn) { const d = mx - mn; s = l > .5 ? d / (2 - mx - mn) : d / (mx + mn); hh = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; hh *= 60; }
  return [hh, s, l];
}
function hsl2hex(hh, s, l) {
  hh = ((hh % 360) + 360) % 360; const f = n => { const k = (n + hh / 30) % 12, a = s * Math.min(l, 1 - l); return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return rgb2hex(f(0) * 255, f(8) * 255, f(4) * 255);
}
const harmony = c1 => { const [hh, s, l] = hex2hsl(c1); return [c1, hsl2hex(hh + 38, Math.min(1, s * 1.05), Math.min(.7, l + .04)), hsl2hex(hh - 55, s, Math.min(.72, l + .06))]; };

/* ===================== настройки ===================== */
function renderSettings() {
  const st = S.settings, tts = S.tts, rootEl = $("#sets"); rootEl.innerHTML = "";

  /* ---- ассистент ---- */
  const nameIn = txt(st.assistant_name, "Имя ассистента", "200px");
  const aliasIn = txt((st.assistant_aliases || []).join(", "), "через запятую", "250px");
  const prev = h("div", "preview");
  const upd = () => { const n = (nameIn.value.trim() || "Zeta"); prev.innerHTML = `Обращение: <b>«${esc(n)}, который час»</b>` + (aliasIn.value.trim() ? ` · также: ${esc(aliasIn.value)}` : ""); };
  const apply = h("button", "btn primary sm", "Применить");
  const doApply = async () => {
    await setSetting("assistant_aliases", aliasIn.value, true);
    const r = await setSetting("assistant_name", nameIn.value);
    if (r && r.value) { nameIn.value = r.value; S.name = r.value; applyName(); upd(); }
  };
  apply.onclick = doApply; nameIn.onkeydown = aliasIn.onkeydown = e => { if (e.key === "Enter") doApply(); };
  nameIn.oninput = aliasIn.oninput = upd; upd();
  const r2b = h("div", "row"); r2b.appendChild(prev);
  rootEl.appendChild(card("Ассистент",
    row("Имя ассистента", "Так к нему обращаются голосом и так он подписан в интерфейсе", nameIn, apply),
    row("Как ещё может распознаться имя", "Распознаватель речи иногда пишет имя иначе — перечисли варианты", aliasIn), r2b));

  /* ---- оформление ---- */
  const swatches = h("div", "swatches"), editor = h("div", "custom" + (st.accent === "custom" ? " show" : ""));
  const cols = () => st.accent_colors || PRESETS.violet;
  const mkSwatch = (key, colors) => {
    const b = h("button", "swatch" + (st.accent === key ? " on" : "") + (key === "custom" ? " cust" : "")); b.title = key === "custom" ? "Свои цвета" : key;
    if (colors) { b.style.background = `linear-gradient(135deg,${colors[0]},${colors[1]})`; b.style.setProperty("--sw", colors[0]); }
    b.onclick = async () => {
      $$(".swatch", swatches).forEach(x => x.classList.toggle("on", x === b));
      st.accent = key; editor.classList.toggle("show", key === "custom");
      await setSetting("accent", key); applyAppearance(); if (key === "custom") syncEditor();
    };
    return b;
  };
  Object.entries(PRESETS).forEach(([k, c]) => swatches.appendChild(mkSwatch(k, c)));
  swatches.appendChild(mkSwatch("custom", null));
  const pickers = [["Основной", 0], ["Второй", 1], ["Акцент", 2]].map(([label, i]) => {
    const wrapEl = h("div", "cc"), color = h("input"), hx = h("input", "txt");
    color.type = "color"; hx.maxLength = 7; hx.spellcheck = false;
    wrapEl.append(h("label", "", label), (() => { const p = h("div", "pick"); p.append(color, hx); return p; })());
    return { wrapEl, color, hx, i };
  });
  const cprev = h("div", "cprev");
  const saveColors = debounce(() => setSetting("accent_colors", pickers.map(p => p.color.value)), 450);
  function syncEditor() { cols().forEach((c, i) => { pickers[i].color.value = c; pickers[i].hx.value = c; }); cprev.style.cssText = `--p1:${cols()[0]};--p2:${cols()[1]};--p3:${cols()[2]}`; }
  function colorsChanged(i, value) {
    const next = [...cols()]; next[i] = value; st.accent_colors = next; st.accent = "custom";
    applyAppearance(); syncEditor(); saveColors();
  }
  pickers.forEach(p => {
    p.color.oninput = () => colorsChanged(p.i, p.color.value);
    p.hx.oninput = () => { if (/^#[0-9a-fA-F]{6}$/.test(p.hx.value)) colorsChanged(p.i, p.hx.value.toLowerCase()); };
    editor.appendChild(p.wrapEl);
  });
  const auto = h("button", "btn ghost sm", "✨ Подобрать пару");
  auto.onclick = () => { st.accent_colors = harmony(pickers[0].color.value); st.accent = "custom"; applyAppearance(); syncEditor(); saveColors(); };
  editor.append(cprev, auto); syncEditor();
  rootEl.appendChild(card("Оформление",
    row("Тема", "Авто — как в Windows", seg([["dark", "Тёмная"], ["light", "Светлая"], ["auto", "Авто"]], st.theme, v => { setSetting("theme", v); st.theme = v; applyAppearance(); })),
    row("Цвет", "Готовые схемы или свои три цвета — меняет подсветку, сферу и фон", swatches),
    editor,
    row("Эффекты", "Лёгкие — без размытия стекла: быстрее на слабых ПК и экономит батарею",
      seg([["full", "Полные"], ["lite", "Лёгкие"]], st.effects, v => { setSetting("effects", v); st.effects = v; applyAppearance(); }))));

  /* ---- озвучка ---- */
  const installed = Object.fromEntries(tts.voices.map(v => [v.id, v.installed]));
  const voiceSeg = seg(tts.voices.map(v => [v.id, v.title]), st.tts_voice, v => setSetting("tts_voice", v), tts.voices.filter(v => !v.installed).map(v => v.id));
  const spd = h("span", "lbl", "×" + (+st.tts_speed).toFixed(2));
  const speedR = range(0.7, 1.4, 0.05, st.tts_speed, v => spd.textContent = "×" + v.toFixed(2), v => setSetting("tts_speed", v));
  const test = h("button", "btn ghost sm", "▶ Проба голоса"); test.onclick = () => api("/api/tts/preview");
  const modeNote = { off: "Ассистент молчит, только пишет.", voice: "Отвечает вслух только на команды, сказанные голосом.", replies: "Читает вслух ответы на все команды.",
    all: "Читает вообще всё: ответы, пояснения «поняла как…», уведомления, ошибки и системные сообщения." };
  const sub = h("small", "", modeNote[st.tts_mode]);
  const modeRow = row("Озвучка", "", seg(MODE_LABELS, st.tts_mode, v => { setSetting("tts_mode", v); sub.textContent = modeNote[v]; }));
  $("div", modeRow).appendChild(sub);
  rootEl.appendChild(card("Озвучка ассистента",
    modeRow,
    row("Тип голоса", tts.package ? "Нейросеть звучит как живая речь и работает офлайн; «Системный» — простой голос Windows" : "Для нейросетевого голоса нужен пакет sherpa-onnx (в готовой сборке он уже есть)",
      seg([["natural", "Нейросеть"], ["system", "Системный"]], st.tts_engine, v => setSetting("tts_engine", v))),
    row("Голос", "Точка — голос ещё не скачан (≈64 МБ, скачается по клику)", voiceSeg),
    row("Скорость речи", "", spd, speedR),
    pronRow(st),
    row("Проверить звук", `Сейчас играет: ${tts.engine === "natural" ? "нейросеть" : tts.engine === "system" ? "голос Windows" : "озвучка выключена"}`, test)));

  /* ---- распознавание речи ---- */
  const vosk = txt(st.vosk_model, "models/…", "260px");
  vosk.onchange = () => setSetting("vosk_model", vosk.value);
  const mics = h("select", "txt"); mics.style.width = "330px";
  [{ id: "", title: "По умолчанию (как в Windows)" }, ...(S.voice?.mics || [])].forEach(m => {
    const o = h("option", "", esc(m.title)); o.value = m.id; mics.appendChild(o);
  });
  mics.value = st.mic_device || ""; mics.onchange = () => { st.mic_device = mics.value; setSetting("mic_device", mics.value); };
  rootEl.appendChild(card("Распознавание речи",
    row("Микрофон", "Какое устройство и через какой драйвер слушать. Лучший вариант подбирает tools/mic_setup.py", mics),
    row("Обработка звука", "Обычно лучше «Нет»; меняйте, только если замер показал пользу",
      seg([["none", "Нет"], ["highpass", "Срез гула"], ["normalize", "Громкость"]], st.mic_filter, v => { st.mic_filter = v; setSetting("mic_filter", v); })),
    row("Движок", "GigaAM — самый точный на русском и быстрый; Vosk и Whisper — запасные", seg([["gigaam", "GigaAM"], ["vosk", "Vosk"], ["whisper", "Whisper"]], st.speech_backend, async v => { await setSetting("speech_backend", v); updateHint(); })),
    row("Удерживать и говорить", "Держи клавишу, говори, отпусти — команда выполнится сразу. Работает из любого окна (GigaAM)",
      seg(Object.entries(PTT_LABELS), st.ptt_key, async v => { await setSetting("ptt_key", v); st.ptt_key = v; updateHint(); })),
    row("Микрофон наготове", "Поток открыт заранее, поэтому первый слог не теряется. Звук никуда не сохраняется; Windows будет показывать значок микрофона",
      sw(st.mic_warm, v => setSetting("mic_warm", v))),
    row("Размер модели Whisper", "Больше — точнее и медленнее", seg(["tiny", "base", "small"], st.whisper_model, v => setSetting("whisper_model", v))),
    row("Папка модели Vosk", "Путь относительно папки приложения", vosk),
    row("Реагировать только на обращение", "В голосовом режиме игнорировать фразы без имени ассистента", sw(st.wake_required, v => setSetting("wake_required", v)))));

  /* ---- понимание ---- */
  const rng = range(0.84, 0.94, 0.005, st.semantic_threshold, null, v => setSetting("semantic_threshold", v));
  const clr = h("button", "btn ghost sm", "Очистить"); clr.onclick = () => api("/api/context/clear");
  rootEl.appendChild(card("Понимание",
    row("Смысловой поиск", "Если шаблон не подошёл — искать команду по смыслу (e5-small)", sw(st.semantic, v => setSetting("semantic", v))),
    row("Несколько команд в одном сообщении", "«Открой блокнот и включи музыку, потом поставь таймер на 5 минут» — выполнится по порядку", sw(st.multi, v => setSetting("multi", v))),
    row("Строгость смыслового поиска", "Строже — меньше случайных срабатываний, но меньше перефразировок", h("span", "lbl", "мягче"), rng, h("span", "lbl", "строже")),
    row("Помнить контекст диалога", "«Повтори», «а на 10 минут?», «закрой его»", clr, sw(st.context, v => setSetting("context", v)))));

  /* ---- модели ---- */
  const mrows = S.models.map(m => {
    const status = h("span", "st" + (m.installed ? " ok" : ""), m.installed ? "✓ установлена" : `${m.size_mb} МБ`);
    const b = h("button", "btn ghost sm", "Скачать"); b.onclick = () => askDownload([{ id: m.id, title: m.title, size_mb: m.size_mb }], "", false);
    const r = row(m.title, `${m.size_mb} МБ`, ...(m.installed ? [status] : [status, b])); r.dataset.model = m.id; return r;
  });
  rootEl.appendChild(card("Модели", ...mrows));

  /* ---- система ---- */
  const open = w => () => api("/api/open", { what: w });
  const b1 = h("button", "btn ghost sm", "Папка плагинов"), b2 = h("button", "btn ghost sm", "Папка данных"), b3 = h("button", "btn danger sm", "Выйти");
  b1.onclick = open("plugins"); b2.onclick = open("data"); b3.onclick = () => api("/api/shutdown");
  rootEl.appendChild(card("Система",
    row("Запускать вместе с Windows", "Ассистент будет открываться при входе в систему", sw(S.autostart, v => setSetting("autostart", v))),
    row(`${S.name} ${S.version}`, `Ctrl+K — палитра команд · ${S.hotkey.toUpperCase()} — микрофон из любого окна · Esc — остановить озвучку`, b1, b2, b3)));
}

/* ===================== словарь произношений ===================== */
function pronRow(st) {
  const ta = h("textarea", "txt"); ta.spellcheck = false; ta.placeholder = "GPT = джи пи ти\nZeta = зэта";
  ta.value = Object.entries(st.pronunciations || {}).map(([k, v]) => `${k} = ${v}`).join("\n");
  ta.onchange = () => setSetting("pronunciations", ta.value);
  const r = row("Произношение слов", "Как озвучивать трудные слова и имена: по строке «слово = как говорить». Работает только в голосе, текст в чате не меняется", ta);
  return r;
}

/* ===================== память ===================== */
function confirmDialog(title, text, okLabel, onOk) {
  const m = $("#modal"); m.innerHTML = "";
  const d = h("div", "dialog"); d.innerHTML = `<h3>${esc(title)}</h3><p>${esc(text)}</p><div class="btns"></div>`;
  const no = h("button", "btn ghost", "Отмена"), ok = h("button", "btn danger", okLabel);
  no.onclick = () => m.classList.remove("show"); ok.onclick = () => { m.classList.remove("show"); onOk(); };
  $(".btns", d).append(no, ok); m.appendChild(d); m.classList.add("show");
}
const KIND = { fact: ["•", "Факт"], like: ["♥", "Нравится"], dislike: ["✕", "Не нравится"] };
const PROFILE = [["name", "Имя", "Как к тебе обращаться"], ["city", "Город", "Где ты живёшь"], ["birthday", "День рождения", "Например: 5 мая"], ["age", "Возраст", "Число"]];
let memQuery = "", memKind = "fact";
function renderMemory() {
  const m = S.memory, body = $("#memBody");
  $("#memSwitch").setAttribute("aria-checked", !!m.enabled);
  $("#memSub").textContent = m.enabled ? `Профиль и ${m.facts.length} ${m.facts.length === 1 ? "факт" : "фактов"} · помню даже после перезапуска` : "Память выключена — ассистент ничего не запоминает";
  const focused = body.contains(document.activeElement) ? document.activeElement : null;
  if (!body.dataset.built) {
    body.dataset.built = 1;
    const prof = h("div", "pf");
    PROFILE.forEach(([key, label, ph]) => {
      const w = h("div", "", `<label>${esc(label)}</label>`); const i = h("input", "txt"); i.placeholder = ph; i.dataset.key = key; i.spellcheck = false;
      const save = () => api("/api/memory/profile", { key, value: i.value.trim() });
      i.onchange = save; i.onkeydown = e => { if (e.key === "Enter") { save(); i.blur(); } };
      w.appendChild(i); prof.appendChild(w);
    });
    const addIn = h("input", "txt"); addIn.placeholder = "Запомнить: например, «ключи в синей сумке»"; addIn.id = "memAdd";
    const kindSeg = seg(Object.entries(KIND).map(([k, v]) => [k, v[1]]), memKind, v => memKind = v);
    const addBtn = h("button", "btn primary sm", "Запомнить");
    const add = async () => { const t = addIn.value.trim(); if (!t) return; await api("/api/memory/add", { text: t, kind: memKind }); addIn.value = ""; };
    addBtn.onclick = add; addIn.onkeydown = e => { if (e.key === "Enter") add(); };
    const addRow = h("div", "addrow"); addRow.append(addIn, kindSeg, addBtn);
    const search = h("input", "txt"); search.placeholder = "Поиск по памяти"; search.style.cssText = "width:100%;margin:14px 0 0";
    search.oninput = debounce(() => { memQuery = search.value.toLowerCase(); renderFacts(); }, 90);
    const factsBox = h("div", "facts"); factsBox.id = "memFacts";
    const factsCard = h("div", "sc"); const searchWrap = h("div", "", ""); searchWrap.style.cssText = "padding:0 20px 14px"; searchWrap.appendChild(search);
    factsCard.append(addRow, searchWrap, factsBox);
    const warn = h("div", "off-note", "Память выключена: команды «запомни», «меня зовут…» не работают. Включи переключатель вверху."); warn.id = "memOff";
    body.append(h("h4", "", "Профиль"), (() => { const c = h("div", "sc"); c.append(warn, prof); return c; })(), h("h4", "", "Что я помню"), factsCard);
  }
  $("#memOff").style.display = m.enabled ? "none" : "block";
  $$("#memBody .pf input").forEach(i => { if (i !== focused) i.value = m.profile[i.dataset.key] || ""; });
  renderFacts();
}
function renderFacts() {
  const box = $("#memFacts"); if (!box) return;
  const facts = S.memory.facts.filter(f => !memQuery || f.text.toLowerCase().includes(memQuery));
  box.innerHTML = "";
  if (!facts.length) {
    box.appendChild(h("div", "hintbox", S.memory.facts.length ? "Ничего не найдено" :
      "Пока пусто. Расскажи о себе голосом или текстом:<br><em>меня зовут Иван</em> <em>я живу в Казани</em> <em>я люблю чай</em> <em>запомни, что ключи в синей сумке</em>"));
    return;
  }
  facts.forEach((f, i) => {
    const [ic] = KIND[f.kind] || KIND.fact;
    const el = h("div", "fact", `<span class="fk ${esc(f.kind)}">${ic}</span><span class="t"></span><small>${new Date(f.ts * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "short" })}</small>`);
    el.style.animationDelay = Math.min(i, 10) * 25 + "ms";
    $(".t", el).textContent = f.text;
    const del = h("button", "icon-btn del", '<svg class="i" viewBox="0 0 24 24"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'); del.title = "Забыть";
    del.onclick = () => api("/api/memory/delete", { id: f.id });
    el.appendChild(del); box.appendChild(el);
  });
}
$("#memSwitch").onclick = () => { const on = $("#memSwitch").getAttribute("aria-checked") !== "true"; $("#memSwitch").setAttribute("aria-checked", on); setSetting("memory", on); };
$("#memClear").onclick = () => confirmDialog("Стереть всю память?", "Ассистент забудет твоё имя, профиль и все запомненные факты. Это нельзя отменить.", "Стереть", () => api("/api/memory/clear"));

/* ===================== модели: диалог и загрузка ===================== */
function askDownload(items, then, remember) {
  const ids = items.map(i => i.id), total = items.reduce((a, i) => a + i.size_mb, 0);
  const m = $("#modal"); m.innerHTML = "";
  const d = h("div", "dialog");
  d.innerHTML = `<h3>Нужны модели</h3><p>Для работы не хватает файлов. Скачивание идёт из интернета, дальше всё работает офлайн.</p>` +
    `<ul>${items.map(i => `<li>${esc(i.title)}<span>${i.size_mb} МБ</span></li>`).join("")}</ul><div class="btns"></div>`;
  const no = h("button", "btn ghost", "Не сейчас"), yes = h("button", "btn primary", `Скачать · ${total} МБ`);
  const close = () => m.classList.remove("show");
  no.onclick = () => { close(); if (remember) api("/api/download/decline", { ids }); else toast("Можно позже: Настройки → Модели", "info"); };
  yes.onclick = () => { close(); api("/api/download", { ids, then: then || "" }); };
  $(".btns", d).append(no, yes);
  m.appendChild(d); m.classList.add("show");
}
function showDownload(ev) {
  const el = $("#dl");
  if (!el.dataset.built) {
    el.innerHTML = `<div class="orb thinking" style="--s:34px"></div><div class="info"><b></b><div class="pbar"><i></i></div></div><button class="btn ghost xs">Отмена</button>`;
    $("button", el).onclick = () => api("/api/download/cancel");
    el.dataset.built = 1;
  }
  const bar = $(".pbar", el);
  if (ev.total) { bar.classList.remove("ind"); bar.style.setProperty("--p", (ev.done / ev.total * 100).toFixed(1) + "%"); $("b", el).textContent = `Скачиваю: ${ev.title} — ${(ev.done / 1e6).toFixed(0)} из ${(ev.total / 1e6).toFixed(0)} МБ`; }
  else { bar.classList.add("ind"); $("b", el).textContent = `Скачиваю: ${ev.title}…`; }
  el.classList.add("show");
}
function downloadDone(ev) {
  $("#dl").classList.remove("show");
  S.models = ev.models; if (ev.tts) S.tts = ev.tts;
  if (ev.error) toast(ev.error, "err", "Загрузка"); else toast("Модели скачаны", "ok");
  renderSettings();
}

/* ===================== старт ===================== */
document.addEventListener("DOMContentLoaded", boot);          // все скрипты (apps.js, builder.js) к этому моменту уже выполнены
