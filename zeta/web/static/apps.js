"use strict";
/* Вкладка «Приложения и сайты»: что открывать по фразе «открой …». Хранится в config.json → apps. */
let appEditing = null;      // псевдоним, который сейчас редактируется

function appIcon(a) { return a.url ? "🌐" : /\.(exe|lnk|bat|cmd)$/i.test(a.target) ? "🚀" : "📄"; }

function renderApps() {
  const body = $("#appsBody");
  if (!body.dataset.built) {
    body.dataset.built = 1;
    const nameIn = h("input", "txt"), targetIn = h("input", "txt"), argsIn = h("input", "txt");
    nameIn.id = "aName"; targetIn.id = "aTarget"; argsIn.id = "aArgs";
    nameIn.placeholder = "фотошоп, photoshop"; targetIn.placeholder = "C:\\Program Files\\…\\app.exe или https://…"; argsIn.placeholder = "необязательно: --flag или путь к файлу";
    [nameIn, targetIn, argsIn].forEach(i => i.spellcheck = false);
    const pick = h("button", "btn ghost sm", "Обзор…"), scan = h("button", "btn ghost sm", "Из меню «Пуск»");
    pick.onclick = async () => {
      pick.disabled = true; pick.textContent = "Выбери файл…";
      const r = await api("/api/apps/pick"); pick.disabled = false; pick.textContent = "Обзор…";
      if (r.path) { targetIn.value = r.path; if (!nameIn.value.trim()) nameIn.value = r.path.split("\\").pop().replace(/\.[^.]+$/, "").toLowerCase(); }
    };
    scan.onclick = openAppPicker;
    const save = h("button", "btn primary", "Добавить"), cancel = h("button", "btn ghost", "Отмена"); save.id = "aSave"; cancel.id = "aCancel"; cancel.style.display = "none";
    const reset = () => { appEditing = null; nameIn.value = targetIn.value = argsIn.value = ""; save.textContent = "Добавить"; cancel.style.display = "none"; };
    save.onclick = async () => {
      const r = await api("/api/apps/set", { aliases: nameIn.value, target: targetIn.value, args: argsIn.value, old: appEditing });
      if (r.ok) reset(); else toast(r.error || "Не получилось сохранить", "err");
    };
    cancel.onclick = reset; body.reset = reset;
    [nameIn, targetIn, argsIn].forEach(i => i.onkeydown = e => { if (e.key === "Enter") save.click(); });
    const wrap = (label, ...els) => { const d = h("div", ""); d.appendChild(h("label", "", label)); const row = h("div", "with-btn"); row.append(...els); d.appendChild(row); return d; };
    const form = h("div", "form");
    const f1 = wrap("Что говорить (можно несколько названий через запятую)", nameIn); f1.classList.add("full");
    const f2 = wrap("Что открывать: программа, файл, папка или сайт", targetIn, pick, scan); f2.classList.add("full");
    form.append(f1, f2, wrap("Аргументы запуска", argsIn));
    const actions = h("div", "form-actions"); actions.append(save, cancel);
    const tip = h("div", "note", "Примеры: «открой фотошоп», «открой почту» (сайт), «закрой фотошоп» (для .exe). Падежи не страшны: «открой почту» и «открой почта» — одно и то же.");
    const listCard = h("div", "sc"); listCard.id = "appsList";
    body.append(h("h4", "", "Добавить"), (() => { const c = h("div", "sc"); c.append(form, actions, tip); return c; })(), h("h4", "", "Мои приложения и сайты"), listCard);
  }
  const list = $("#appsList"); list.innerHTML = "";
  const apps = S.apps || [];
  if (!apps.length) { list.appendChild(h("div", "hintbox", "Пока пусто. Добавь первое: нажми «Из меню Пуск» или «Обзор…».<br>Встроенные программы (блокнот, калькулятор, браузер и всё из меню «Пуск») ассистент находит и сам.")); return; }
  apps.forEach((a, i) => {
    const row = h("div", "arow"); row.style.animationDelay = Math.min(i, 10) * 30 + "ms";
    row.innerHTML = `<div class="aic">${appIcon(a)}</div><div class="ameta"><b></b><small></small></div><div class="abtn"></div>`;
    $("b", row).textContent = a.alias;
    const sm = $("small", row); sm.textContent = a.target + (a.args ? "  " + a.args : "") + (a.exists ? "" : "  — файл не найден"); if (!a.exists) sm.classList.add("bad");
    const ib = (svg, title, fn) => { const b = h("button", "icon-btn", `<svg class="i" viewBox="0 0 24 24">${svg}</svg>`); b.title = title; b.onclick = fn; return b; };
    $(".abtn", row).append(
      ib('<polygon points="6 4 20 12 6 20 6 4"/>', "Запустить сейчас", async () => { const r = await api("/api/apps/test", { alias: a.alias }); toast(r.ok ? "Запускаю" : (r.error || "Не вышло"), r.ok ? "ok" : "err"); }),
      ib('<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>', "Изменить", () => {
        appEditing = a.alias; $("#aName").value = a.alias; $("#aTarget").value = a.target; $("#aArgs").value = a.args;
        $("#aSave").textContent = "Сохранить"; $("#aCancel").style.display = ""; $("#aName").focus(); $("#view-apps .scroll").scrollTo({ top: 0, behavior: "smooth" });
      }),
      ib('<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>', "Удалить", () => confirmDialog(`Удалить «${a.alias}»?`, "Ассистент перестанет открывать это по фразе.", "Удалить", () => api("/api/apps/delete", { alias: a.alias }))),
    );
    list.appendChild(row);
  });
}

/* окно выбора из меню «Пуск» */
async function openAppPicker() {
  let pk = $("#appPicker");
  if (!pk) {
    pk = h("div", "picker"); pk.id = "appPicker";
    pk.innerHTML = `<div class="dialog"><h3>Программы из меню «Пуск»</h3><input class="txt" placeholder="Поиск по названию" style="width:100%;margin-top:12px"><div class="list"></div><div class="btns" style="margin-top:14px"></div></div>`;
    const close = h("button", "btn ghost", "Закрыть"); close.onclick = () => pk.classList.remove("show"); $(".btns", pk).appendChild(close);
    pk.addEventListener("mousedown", e => { if (e.target === pk) pk.classList.remove("show"); });
    document.body.appendChild(pk);
  }
  pk.classList.add("show");
  const list = $(".list", pk), input = $("input", pk); input.value = ""; input.focus();
  list.innerHTML = '<div class="hintbox">Загружаю…</div>';
  const r = await api("/api/apps/scan"); const all = r.apps || [];
  const draw = () => {
    const q = input.value.toLowerCase(); list.innerHTML = "";
    const items = all.filter(a => !q || a.name.toLowerCase().includes(q)).slice(0, 80);
    if (!items.length) list.innerHTML = '<div class="hintbox">Ничего не найдено</div>';
    items.forEach(a => {
      const it = h("div", "item", `<span></span><small></small>`); $("span", it).textContent = a.name; $("small", it).textContent = a.path;
      it.onclick = () => { $("#aName").value = a.name.toLowerCase(); $("#aTarget").value = a.path; pk.classList.remove("show"); $("#aName").focus(); };
      list.appendChild(it);
    });
  };
  input.oninput = debounce(draw, 80); draw();
}
