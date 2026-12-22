"use strict";
const $ = (id) => document.getElementById(id);
// 文章はこの画面のメモリにだけ置く。閉じたら消える。
let state = null, confirmed = false, sent = [], final = "", turn = 0;

function el(tag, text, props) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  return Object.assign(e, props || {});
}
function fail(msg) { $("error").textContent = msg || ""; $("error").hidden = !msg; if (msg) $("error").scrollIntoView({ block: "nearest" }); }

async function call(path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  } catch { throw new Error("アプリが止まっているようです。黒い画面を閉じた場合は、もう一度起動してください。"); }
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
}

function lock() {
  confirmed = false; final = "";
  $("copy").disabled = true; $("ok").disabled = false;
  $("masked").classList.add("locked");
  $("copyNote").textContent = "「確認しました」を押すとコピーできます。";
}
function request() {
  return { text: state.text, off: [...state.off], add: state.add, choice: state.choice };
}
async function refresh() {
  lock(); fail("");
  const my = ++turn;
  $("ok").disabled = true; $("busy").textContent = "名前を探しています…";
  try {
    const r = await call("preview", request());
    if (my !== turn) return;
    show(r);
    $("ok").disabled = false;
  } catch (e) {
    if (my !== turn) return;
    $("review").hidden = $("result").hidden = true;
    fail(e.message);
  } finally { if (my === turn) $("busy").textContent = ""; }
}

function paint(box, text) {
  box.replaceChildren();
  for (const part of text.split(/(【(?:会社|人物|メール|電話)\d+】)/)) {
    if (/^【/.test(part) && /】$/.test(part)) box.append(el("mark", part)); else if (part) box.append(part);
  }
}
function chips(box, list, onClick) {
  box.replaceChildren(...list.map(([w, c]) => el("button", c ? `${w}（${c}回）` : w, { type: "button", onclick: () => onClick(w) })));
}

function show(r) {
  $("review").hidden = $("result").hidden = false;
  const unsure = r.rows.filter((x) => !x.sure && !x.off).length;
  $("summary").textContent = r.rows.length
    ? `${r.rows.filter((x) => !x.off).length}種類、${r.places}か所を隠しました。名前ではないものは、チェックを外してください。` + (unsure ? `色がついた${unsure}行は、自信がないものです。` : "")
    : "名前は見つかりませんでした。足りない名前があれば、下で足してください。";
  const ids = new Map(r.rows.filter((x) => x.id).map((x) => [x.name, x.id]));
  $("rows").replaceChildren(...r.rows.map((x) => {
    const tr = el("tr"); tr.className = (x.off ? "off " : "") + (x.sure ? "" : "unsure");
    const cb = el("input", null, { type: "checkbox", checked: !x.off, ariaLabel: `${x.name}を隠す` });
    cb.onchange = () => {
      if (cb.checked) state.off.delete(x.name);
      else { state.off.add(x.name); state.add = state.add.filter((a) => a.name !== x.name); }
      refresh();
    };
    const c1 = el("td"); c1.append(cb);
    const ctx = el("td", x.before); ctx.className = "ctx"; ctx.append(el("b", x.name), x.after);
    const to = el("td");
    if (x.known || x.off || !["人物", "会社"].includes(x.kind)) to.textContent = x.id || "隠さない";
    else {
      const s = el("select", null, { ariaLabel: `${x.name}の置き換え先` });
      const now = state.choice[x.name] || "";
      const head = x.same_as ? `${x.id}（${x.same_as}と同じ）` : x.id;
      s.append(new Option(head, now));
      for (const k of ["人物", "会社"]) if (!x.id.startsWith(k) || x.same_as) s.append(new Option(`別の${k}にする`, "new:" + k));
      for (const o of r.rows) if (o.name !== x.name && o.id && o.id !== x.id && ["人物", "会社"].includes(o.kind))
        s.append(new Option(`${o.name}と同じにする`, "as:" + (o.known ? o.id : o.name)));
      s.onchange = () => { state.choice[x.name] = s.value; refresh(); };
      to.append(s);
    }
    tr.append(c1, el("td", x.name, { className: "name" }), el("td", x.count), ctx, to);
    return tr;
  }));
  const addWord = (kind) => (w) => { state.off.delete(w); state.add.push({ name: w, kind }); refresh(); };
  $("looseBox").hidden = !r.loose.length; chips($("loose"), r.loose, addWord("会社"));
  $("ignoredBox").hidden = !r.ignored.length; chips($("ignored"), r.ignored, addWord("人物"));
  $("addNote").textContent = r.not_found.length ? `「${r.not_found.join("」「")}」は、この文章にありません。` : "";
  paint($("masked"), r.masked);
}

$("run").onclick = () => {
  const text = $("src").value;
  if (!text.trim()) return fail("文章を貼り付けてください。");
  state = { text, off: new Set(), add: [], choice: {} };
  $("review").hidden = $("result").hidden = true;
  refresh();
};
$("src").oninput = () => { if (state) { turn++; state = null; lock(); $("busy").textContent = ""; $("review").hidden = $("result").hidden = true; } };
$("addForm").onsubmit = (e) => {
  e.preventDefault();
  const name = $("addName").value.trim();
  if (!name || !state) return;
  state.off.delete(name);
  state.add = state.add.filter((a) => a.name !== name).concat({ name, kind: $("addKind").value });
  $("addName").value = "";
  refresh();
};
$("ok").onclick = async () => {
  const my = turn;
  $("ok").disabled = true; fail("");
  try {
    const r = await call("confirm", request());
    if (my !== turn) return;
    final = r.masked; sent = r.ids; confirmed = true;
    paint($("masked"), final);
    $("masked").classList.remove("locked");
    $("copy").disabled = false;
    $("copyNote").textContent = "コピーして、AIに渡せます。【会社1】などの書き方は変えないよう、AIに頼んでください。";
  } catch (e) { $("ok").disabled = false; fail(e.message); }
};
$("masked").addEventListener("copy", (e) => { if (!confirmed) e.preventDefault(); });
$("copy").onclick = async () => {
  if (!confirmed) return;
  try { await navigator.clipboard.writeText(final); $("copyNote").textContent = "コピーしました。"; }
  catch { $("copyNote").textContent = "自動でコピーできませんでした。上の文章を選んで、Ctrl+C でコピーしてください。"; }
};

$("undo").onclick = async () => {
  fail("");
  const text = $("reply").value;
  if (!text.trim()) return fail("AIの返事を貼り付けてください。");
  try {
    const r = await call("restore", { text, sent });
    const notes = [];
    if (r.unknown.length) notes.push(`登録にない番号なので、そのまま残しました: ${r.unknown.join("、")}`);
    if (r.bare.length) notes.push(`【】が消えていたので、そのまま残しました: ${r.bare.join("、")}`);
    if (r.missing.length) notes.push(`AIに渡したのに、返事に出てこない名前: ${r.missing.map(([i, n]) => `${n}（${i}）`).join("、")}`);
    $("notes").replaceChildren(...notes.map((n) => el("li", n)));
    $("restored").textContent = r.text;
    $("backResult").hidden = false;
    $("copyBackNote").textContent = "本当の名前が入っています。AIには渡さないでください。";
  } catch (e) { fail(e.message); }
};
$("reply").oninput = () => { $("backResult").hidden = true; };
$("copyBack").onclick = async () => {
  try { await navigator.clipboard.writeText($("restored").textContent); $("copyBackNote").textContent = "コピーしました。本当の名前が入っています。"; }
  catch { $("copyBackNote").textContent = "上の文章を選んで、Ctrl+C でコピーしてください。"; }
};

async function loadEntries() {
  try {
    const r = await call("entries");
    $("folder").textContent = r.folder;
    $("entries").replaceChildren(...r.entries.map((x) => {
      const tr = el("tr"), td = el("td");
      td.append(el("button", "削除", { onclick: async () => {
        if (!confirm(`「${x.name}」の登録を削除しますか？\n${x.id} が入った文章は、元に戻せなくなります。`)) return;
        try { await call("remove", { id: x.id }); loadEntries(); } catch (e) { fail(e.message); }
      } }));
      tr.append(el("td", x.id), el("td", x.name, { className: "name" }), el("td", x.aliases.join("、")), td);
      return tr;
    }));
    chips($("ignoreList"), r.ignore.map((w) => [w, 0]), async (w) => {
      try { await call("remove", { word: w }); loadEntries(); } catch (e) { fail(e.message); }
    });
  } catch (e) { fail(e.message); }
}
for (const b of document.querySelectorAll("nav button")) b.onclick = () => {
  fail("");
  for (const o of document.querySelectorAll("nav button")) o.toggleAttribute("aria-current", o === b);
  for (const m of document.querySelectorAll("main")) m.hidden = m.id !== b.dataset.page;
  if (b.dataset.page === "list") loadEntries();
};
