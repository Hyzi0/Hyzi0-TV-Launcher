"use strict";
// Hyzi0 Plex — interfejs w stylu Plex HTPC, obsługa wyłącznie strzałki / OK / Wstecz / Menu.

const $ = (s, e = document) => e.querySelector(s);
const $$ = (s, e = document) => [...e.querySelectorAll(s)];
const view = $("#view"), railEl = $("#rail"), modalEl = $("#modal");

// ---------- pomocnicze ----------
async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.status);
  return d;
}
function img(u, w, h, png) { if (u && (u.startsWith("/dl/") || u.startsWith("/mdl/"))) return u; return u ? `/img?u=${encodeURIComponent(u)}&w=${w}&h=${h}${png ? "&png=1" : ""}` : ""; }
function el(tag, cls, html) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function mins(ms) {
  const m = Math.round((ms || 0) / 60000);
  if (m >= 60) return m % 60 ? `${Math.floor(m / 60)} godz. ${m % 60} min` : `${m / 60} godz.`;
  return `${m} min`;
}
function hms(ms) {
  const s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(ss).padStart(2, "0");
}
function endsAt(ms) {
  const d = new Date(Date.now() + ms);
  return d.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
}
let toastT;
function toast(msg, ms = 3000) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), ms);
}
function tickClock() { $("#clock").textContent = new Date().toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" }); }
setInterval(tickClock, 5000); tickClock();

// ---------- tło: grafika + kolory UltraBlur (jak w nowym Pleksie) ----------
const BD = { art: [...$$(".artl")], ub: [...$$(".ubl")], ac: 0, uc: 0, curArt: null, curUb: null, t: 0 };
function ubGrad(b) {
  if (!b || b.some(x => !x)) return "";
  const [tl, tr, br, bl] = b.map(c => "#" + c);
  return `radial-gradient(ellipse 80% 90% at 0% 0%, ${tl} 0%, transparent 100%),
    radial-gradient(ellipse 80% 90% at 100% 0%, ${tr} 0%, transparent 100%),
    radial-gradient(ellipse 80% 90% at 100% 100%, ${br} 0%, transparent 100%),
    radial-gradient(ellipse 80% 90% at 0% 100%, ${bl} 0%, transparent 100%)`;
}
function backdrop(art, blur, now) {
  clearTimeout(BD.t);
  const go = () => {
    const ug = ubGrad(blur);
    if (ug !== BD.curUb) {
      BD.curUb = ug;
      const nx = BD.ub[1 - BD.uc];
      nx.style.backgroundImage = ug || "none";
      nx.classList.add("on"); BD.ub[BD.uc].classList.remove("on"); BD.uc = 1 - BD.uc;
    }
    const key = art || "";
    if (key === BD.curArt) return;
    BD.curArt = key;
    if (!art) { BD.art.forEach(l => l.classList.remove("on")); return; }
    const url = img(art, 1920, 1080), im = new Image();
    im.onload = () => {
      if (BD.curArt !== key) return;
      const nx = BD.art[1 - BD.ac];
      nx.style.backgroundImage = `url("${url}")`;
      nx.classList.add("on"); BD.art[BD.ac].classList.remove("on"); BD.ac = 1 - BD.ac;
    };
    im.src = url;
  };
  if (now) go(); else BD.t = setTimeout(go, 220);
}

// ---------- rząd elementów do zaznaczania ----------
class Row {
  constructor(o) {
    Object.assign(this, { items: [], i: 0, kind: "cards", title: "", cls: "", align: false, scroll: true, key: null }, o);
    this.key = this.key || this.title || this.kind;
  }
  build() {
    this.el = el("section", `row ${this.kind} ${this.cls}`);
    if (this.title) this.el.appendChild(el("h2", "rt", esc(this.title)));
    this.track = el("div", "track");
    this.el.appendChild(this.track);
    this.fill();
    return this.el;
  }
  fill() {
    this.track.innerHTML = "";
    this.els = this.items.map((it, i) => { const e = this.render(it, i); e.classList.add("fx"); this.track.appendChild(e); return e; });
    if (this.i >= this.items.length) this.i = Math.max(0, this.items.length - 1);
    this.x = 0; this.track.style.transform = "";
  }
  setItems(items, i = 0) { this.items = items; this.i = i; this.fill(); }
  cur() { return this.items[this.i]; }
  fe() { return this.els && this.els[this.i]; }
  layout() {
    if (!this.scroll || !this.els || !this.els.length) return;
    const e = this.els[this.i], pad = this.els[0].offsetLeft;
    const max = Math.max(0, this.track.scrollWidth - this.el.clientWidth);
    // jak w Pleksie: zaznaczony element trzyma się lewej krawędzi, dopóki rząd ma co przewijać
    const x = Math.max(0, Math.min(e.offsetLeft - pad, max));
    if (x !== this.x) { this.x = x; this.track.style.transform = `translateX(${-x}px)`; }
  }
}

// ---------- ekran ----------
class Screen {
  constructor(o) { Object.assign(this, { rows: [], r: 0, mode: "page", rail: true, y: 0, topRows: 1 }, o); }
  async load() { }
  build() { return el("div"); }
  mount(keep) {
    view.innerHTML = "";
    this.root = this.build();
    this.root.classList.add("screen", "mode-" + this.mode);
    view.appendChild(this.root);
    this.scroller = $(".scroller", this.root) || this.root;
    this.y = 0;
    if (keep) this.restore(keep);
    if (!this.rows[this.r] || !this.rows[this.r].items.length) this.r = this.firstRow();
    this.rows.forEach(r => r.layout());
    this.focus();
    if (this.afterMount) this.afterMount();
  }
  stash() { return { r: this.rows[this.r]?.key, rows: Object.fromEntries(this.rows.map(r => [r.key, r.cur()?.id ?? r.i])), idx: Object.fromEntries(this.rows.map(r => [r.key, r.i])) }; }
  restore(k) {
    const ri = this.rows.findIndex(r => r.key === k.r);
    if (ri >= 0) this.r = ri;
    for (const r of this.rows) {
      const id = k.rows[r.key];
      let i = r.items.findIndex(it => it && it.id != null && it.id === id);
      if (i < 0 && k.idx[r.key] != null) i = Math.min(k.idx[r.key], r.items.length - 1);
      if (i >= 0) r.i = i;
    }
  }
  firstRow() { return Math.max(0, this.rows.findIndex(r => r.items.length)); }
  row() { return this.rows[this.r]; }
  cur() { return this.row()?.cur(); }
  focus() {
    $$(".focus").forEach(e => e.classList.remove("focus"));
    if (nav.inRail) return railFocus();
    const row = this.row();
    this.rows.forEach((rw, k) => rw.el && rw.el.classList.toggle("active", k === this.r));
    if (!row) return;
    const fe = row.fe();
    if (fe) fe.classList.add("focus");
    row.layout();
    this.vscroll();
    this.hydrate();
    if (this.onFocus) this.onFocus(row.cur(), row);
  }
  vscroll() {
    const row = this.row();
    if (!row || !row.el || this.scroller === this.root && this.mode !== "hero") return;
    const rTop = row.el.getBoundingClientRect().top - this.scroller.getBoundingClientRect().top;
    const h = row.el.offsetHeight, vh = window.innerHeight;
    let y = this.y;
    if (this.mode === "hero") {
      y = rTop;  // aktywny rząd zawsze w tym samym miejscu pod nagłówkiem
      this.rows.forEach((rw, k) => rw.el && rw.el.classList.toggle("gone", k < this.r));
    } else {
      if (this.r < this.topRows) y = 0;
      else if (row.kind === "grid") y = Math.max(0, this.scroller.offsetTop + rTop - 230);
      else {
        const base = this.scroller.offsetTop;
        if (base + rTop - y + h > vh - 50) y = base + rTop + h - (vh - 50);
        if (base + rTop - y < 150) y = Math.max(0, base + rTop - 150);
      }
    }
    if (y !== this.y) { this.y = y; this.scroller.style.transform = `translateY(${-y}px)`; }
  }
  hydrate() {
    for (let k = Math.max(0, this.r - 2); k <= Math.min(this.rows.length - 1, this.r + 4); k++) {
      const rw = this.rows[k]; if (!rw.els) continue;
      const ci = rw.i || 0;
      for (let j = Math.max(0, ci - 4); j <= Math.min(rw.els.length - 1, ci + 12); j++) loadImgs(rw.els[j]);
    }
  }
  move(dir) {
    const row = this.row();
    if (!row) return;
    if (dir === "left") {
      if (row.i > 0) { row.i--; this.focus(); }
      else if (this.rail) openRail();
      return;
    }
    if (dir === "right") {
      if (row.i < row.items.length - 1) { row.i++; this.focus(); }
      return;
    }
    const d = dir === "up" ? -1 : 1;
    let r = this.r;
    do { r += d; } while (r >= 0 && r < this.rows.length && !this.rows[r].items.length);
    if (r < 0 || r >= this.rows.length) {
      if (dir === "up" && this.onTop) this.onTop();
      return;
    }
    const to = this.rows[r];
    if (to.align || row.align) {
      // ta sama kolumna (siatka, klawiatura, przyciski): najbliższy element w poziomie
      const fe = row.fe(), cx = fe.getBoundingClientRect().left + fe.offsetWidth / 2;
      let best = 0, bd = Infinity;
      to.els.forEach((e, j) => { const b = e.getBoundingClientRect(); const dd = Math.abs(b.left + b.width / 2 - cx); if (dd < bd) { bd = dd; best = j; } });
      if (to.align && row.align) to.i = best;
      else if (to.align) to.i = best;
    }
    this.r = r;
    this.focus();
  }
  key(k) {
    const row = this.row();
    if (["up", "down", "left", "right"].includes(k)) return this.move(k);
    if (k === "ok" && row && row.cur() != null) {
      if (row.onSelect) return row.onSelect(row.cur(), row.i, row);
      return openItem(row.cur());
    }
    if (k === "play" && row && row.cur()) return quickPlay(row.cur());
    if (k === "menu" && row && row.cur()) return contextMenu(row.cur(), this);
    if (k === "pgdn" || k === "pgup") {
      for (let n = 0; n < 3; n++) this.move(k === "pgdn" ? "down" : "up");
    }
  }
}

function loadImgs(e) {
  for (const im of e.querySelectorAll("[data-src]")) {
    if (im.tagName === "IMG") im.src = im.dataset.src;
    else im.style.backgroundImage = `url("${im.dataset.src}")`;
    im.removeAttribute("data-src");
  }
}

// ---------- kafelki ----------
function imgBox(cls, src) { const d = el("div", "img " + cls); if (src) d.dataset.src = src; return d; }
function progress(it) {
  if (!it.offset || !it.duration) return null;
  const b = el("div", "prog"), f = el("i"); f.style.width = Math.min(100, 100 * it.offset / it.duration) + "%"; b.appendChild(f); return b;
}
function markers(im, it) {
  if (it.type === "show" || it.type === "season") { if (it.unwatched > 0) im.appendChild(el("div", "count", String(it.unwatched))); }
  else if (it.type !== "collection" && it.type !== "extra" && it.type !== "remote" && !it.watched && !it.offset) im.appendChild(el("div", "tri"));
  if (it.inLib) im.insertAdjacentHTML("beforeend", `<div class="libb">${icon("check")}Masz</div>`);
  const p = progress(it); if (p) im.appendChild(p);
  if ((it.dl && it.dl.status === "done") || (it.offline && it.status === "done")) im.insertAdjacentHTML("beforeend", `<div class="dlb">${icon("downloaded")}</div>`);
}
function gb(b) { return (b / 1e9).toFixed(b >= 1e10 ? 0 : 1).replace(".", ",") + " GB"; }
function dlLine(e) {
  if (e.status === "queued") return "W kolejce · " + (e.lite ? "wersja lekka, ok. " : "") + gb(e.size);
  if (e.status === "downloading" && e.conv != null) return `Serwer konwertuje do 1080p · ${Math.floor(e.conv)}%`;
  if (e.status === "error") return "Błąd: " + (e.error || "") ;
  const pct = e.size ? Math.floor(100 * e.got / e.size) : 0;
  return `Pobieranie ${pct}% · ${gb(e.got)} z ${gb(e.size)}` + (e.speed ? ` · ${(e.speed / 1e6).toFixed(1).replace(".", ",")} MB/s` : "");
}
function dlCard(e) {
  const c = el("div", "card wide dlcard"); c.dataset.dl = e.id;
  const im = imgBox("", img(e.thumb || e.art, 400, 225));
  const b = el("div", "prog"), f = el("i"); f.style.width = (e.size ? 100 * e.got / e.size : 0) + "%"; b.appendChild(f); im.appendChild(b);
  c.append(im, el("div", "t", esc(e.type === "episode" ? `${e.title} · S${e.parentIndex}·O${e.index}` : e.title)), el("div", "s", esc(dlLine(e))));
  return c;
}
function epDlCard(e) {
  const c = el("div", "card wide ep");
  const im = imgBox("", img(e.thumb, 400, 225));
  markers(im, e);
  c.append(im, el("div", "t", esc(`${e.index}. ${e.epTitle}`)), el("div", "s", esc(`Sezon ${e.parentIndex} · ${mins(e.duration)}` + (e.offset ? " · pozostało " + mins(e.duration - e.offset) : ""))));
  return c;
}
function posterCard(it) {
  const c = el("div", "card poster");
  const im = imgBox("", img(it.poster || it.thumb, 240, 360));
  markers(im, it);
  c.append(im, el("div", "t", esc(it.title)), el("div", "s", esc(it.sub || "")));
  return c;
}
function wideCard(it) {
  const c = el("div", "card wide");
  const ep = it.type === "episode";
  const im = imgBox("", img(ep ? it.thumb : (it.art || it.thumb), 400, 225));
  markers(im, it);
  let sub = it.sub || "";
  if (!ep && it.offset && it.duration) sub = "Pozostało " + mins(it.duration - it.offset);
  if (ep) sub = it.sub.replace(/ — .*/, "") + (it.offset ? " · pozostało " + mins(it.duration - it.offset) : it.next ? " · następny odcinek" : "");
  c.append(im, el("div", "t", esc(it.title)), el("div", "s", esc(sub)));
  return c;
}
function epCard(it) {
  const c = el("div", "card wide ep");
  const im = imgBox("", img(it.thumb, 400, 225));
  markers(im, it);
  c.append(im, el("div", "t", esc(`${it.epNo}. ${it.title}`)), el("div", "s", esc(mins(it.duration) + (it.offset ? " · pozostało " + mins(it.duration - it.offset) : ""))));
  return c;
}
function personCard(p) {
  const c = el("div", "card person");
  const im = imgBox("round", p.photo ? img(p.photo, 200, 200) : "");
  if (!p.photo) im.textContent = (p.name || "?").split(" ").map(w => w[0]).slice(0, 2).join("");
  c.append(im, el("div", "t", esc(p.name)), el("div", "s", esc(p.role)));
  return c;
}
function btnEl(b) {
  const e = el("div", "btn" + (b.primary ? " primary" : "") + (b.label ? "" : " round"), `${b.icon ? icon(b.icon) : ""}${b.label ? `<span>${esc(b.label)}</span>` : ""}`);
  if (b.tip) e.appendChild(el("div", "tip", esc(b.tip)));
  return e;
}
function cardFor(row) { return row.wide ? wideCard : posterCard; }

// ---------- nawigacja główna (pasek po lewej) ----------
const CECHY = window.CECHY || {};   // różnice między urządzeniami: platforma.js
const nav = { stack: [], inRail: false, railI: 1, railItems: [], modal: null, busy: false };
function scr() { return nav.stack[nav.stack.length - 1]; }
function buildRail(d, offline) {
  if (!offline) nav.navData = d;
  nav.railItems = offline ? [
    { icon: "download", label: "Pobrane", go: () => setRoot(null) },
    ...(MUS.st.active ? [{ icon: "eq", label: "Teraz gra", np: true, go: () => openNP() }] : []),
    { icon: "cloudoff", label: "Połącz ponownie", go: () => { nav.stack.length = 0; start(); } },
    { icon: "exit", label: "Zamknij", go: confirmQuit, bottom: true },
  ] : [
    { icon: "search", label: "Szukaj", go: () => setRoot(searchScreen()) },
    { icon: "home", label: "Strona główna", go: () => setRoot(null) },
    ...d.sections.map(s => ({ icon: { movie: "movie", show: "show", artist: "music" }[s.type] || "show", label: s.title, sec: s.id,
      go: () => setRoot(s.type === "artist" ? musicScreen(s) : sectionScreen(s)) })),
    { icon: "download", label: "Pobrane", go: () => setRoot(downloadsScreen()) },
    ...(MUS.st.active ? [{ icon: "eq", label: "Teraz gra", np: true, go: () => openNP() }] : []),
    { icon: "exit", label: "Zamknij", go: confirmQuit, bottom: true },
  ];
  railEl.innerHTML = `<div class="logo">${PLEX_STRZALKA}${PLEX_LOGO}</div>`;
  const list = el("div", "rlist"); railEl.appendChild(list);
  nav.rhl = el("div", "rhl"); list.appendChild(nav.rhl);
  if (!document.getElementById("dim")) document.body.appendChild(Object.assign(document.createElement("div"), { id: "dim" }));
  nav.railItems.forEach(it => {
    const e = el("div", "ritem" + (it.bottom ? " bottom" : ""), `${icon(it.icon)}<span>${esc(it.label)}</span>`);
    it.el = e; list.appendChild(e);
  });
  railActive();
}
function railActive() {
  const s = scr(); const key = s ? (s.railKey ?? "home") : "home";
  nav.railItems.forEach((it, i) => {
    const k = it.np ? "np" : it.sec ? "sec" + it.sec : it.icon === "search" ? "search" : it.icon === "home" ? "home" : it.icon === "download" ? "downloads" : "-";
    it.el && it.el.classList.toggle("cur", k === key);
    if (k === key && !nav.inRail) nav.railI = i;
  });
}
function openRail() {
  nav.inRail = true; document.body.classList.add("rail-open"); railActive();
  if (nav.rhl) { nav.rhl.style.transition = "none"; railFocus(); void nav.rhl.offsetTop; nav.rhl.style.transition = ""; } else railFocus();
}
function closeRail() { nav.rhl && nav.rhl.classList.remove("on"); nav.inRail = false; document.body.classList.remove("rail-open"); scr() && scr().focus(); }
function railFocus() {
  $$(".focus").forEach(e => e.classList.remove("focus"));
  const it = nav.railItems[nav.railI]; it && it.el.classList.add("focus");
  if (nav.rhl && it) { nav.rhl.style.transform = `translateY(${it.el.offsetTop}px)`; nav.rhl.classList.add("on"); }
}
function railKey(k) {
  if (k === "up") nav.railI = Math.max(0, nav.railI - 1);
  else if (k === "down") nav.railI = Math.min(nav.railItems.length - 1, nav.railI + 1);
  else if (k === "right") return closeRail();
  else if (k === "ok") { const it = nav.railItems[nav.railI]; nav.rhl && nav.rhl.classList.remove("on"); nav.inRail = false; document.body.classList.remove("rail-open"); return it.go(); }
  else if (k === "back") return confirmQuit();
  railFocus();
}
function setRoot(s) {
  nav.stack.length = 1;   // zostaje ekran główny
  if (s) push(s); else { const h = nav.stack[0]; refresh(h); railActive(); }
}

// ---------- stos ekranów ----------
function showLoading() { view.innerHTML = '<div class="center"><div class="spinner"></div></div>'; }
function showError(s, msg) {
  view.innerHTML = `<div class="center"><h2>Nie udało się wczytać</h2><p>${esc(msg)}</p><p class="dim">OK = spróbuj ponownie · Wstecz = cofnij</p></div>`;
  s.failed = true;
}
async function open(s, keep) {
  showLoading();
  try { await s.load(); s.failed = false; if (scr() !== s) return; s.mount(keep); }
  catch (e) { if (scr() === s) showError(s, e.message); }
  railActive();
}
function push(s) {
  if (s.railKey == null && scr() && !scr().np) s.railKey = scr().railKey;   // szczegóły: w pasku zostaje sekcja, z której przyszliśmy
  nav.stack.push(s); open(s);
}
function back() {
  if (nav.modal) return closeModal();
  if (scr() && scr().login) { clearInterval(scr().poll); return api("/api/quit", {}).catch(() => {}); }   // przed zalogowaniem: wyjdź
  if (nav.stack.length <= 1) return nav.inRail ? confirmQuit() : openRail();
  nav.stack.pop();
  const s = scr();
  if (s.root && !s.failed) { view.innerHTML = ""; view.appendChild(s.root); s.y = -1; s.y = 0; s.scroller.style.transform = ""; s.focus(); s.restoreBg && s.restoreBg(); refresh(s, true); }
  else open(s);
  railActive();
}
async function refresh(s, quiet) {
  // ponowne wczytanie danych (postęp, obejrzane) z zachowaniem zaznaczenia
  const keep = s.root ? s.stash() : null;
  if (!quiet) showLoading();
  try {
    await s.load();
    if (scr() === s) s.mount(keep);
  } catch (e) { if (!quiet && scr() === s) showError(s, e.message); }
}

// ---------- okna dialogowe ----------
function openModal(o) {
  nav.modal = Object.assign({ i: Math.max(0, o.items.findIndex(x => x.selected)) }, o);
  const m = nav.modal;
  modalEl.innerHTML = "";
  const box = el("div", "sheet" + (o.cls ? " " + o.cls : ""));
  if (o.title) box.appendChild(el("h2", "", esc(o.title)));
  if (o.text) box.appendChild(el("p", "", esc(o.text)));
  const list = el("div", "mlist");
  m.els = o.items.map(it => {
    const e = el("div", "mitem" + (it.selected ? " sel" : ""), `<span class="chk">${it.selected ? icon("check") : ""}</span><span class="ml"><b>${esc(it.label)}</b>${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</span>`);
    list.appendChild(e); return e;
  });
  box.appendChild(list);
  modalEl.appendChild(box);
  modalEl.classList.add("show");
  m.list = list;
  modalFocus();
}
function modalFocus() {
  const m = nav.modal;
  m.els.forEach((e, i) => e.classList.toggle("focus", i === m.i));
  const e = m.els[m.i];
  if (e) { const top = e.offsetTop - m.list.clientHeight / 2 + e.offsetHeight / 2; m.list.scrollTop = Math.max(0, top); }
}
function closeModal() { nav.modal = null; modalEl.classList.remove("show"); modalEl.innerHTML = ""; }
function modalKey(k) {
  const m = nav.modal;
  if (k === "up") m.i = Math.max(0, m.i - 1);
  else if (k === "down") m.i = Math.min(m.items.length - 1, m.i + 1);
  else if (k === "back" || k === "menu") return closeModal();
  else if (k === "ok") { const it = m.items[m.i]; closeModal(); return it.act && it.act(); }
  modalFocus();
}
function confirmQuit() {
  openModal({ title: "Zamknąć Plex?", cls: "small", items: [
    { label: "Zamknij", act: () => api("/api/quit", {}).catch(() => {}) },
    { label: "Anuluj", act: () => { } }], i: 0 });
}

// ---------- akcje ----------
function openItem(it) {
  if (!it) return;
  if (it.act) return it.act();
  if (isMusic(it)) return openMusic(it);
  if (it.type === "person") return push(personScreen(it));
  if (it.type === "remote") return push(remoteScreen(it.id));
  switch (it.type) {
    case "show": return push(showScreen(it.id));
    case "season": return push(showScreen(it.show, it.id));
    case "movie": case "episode": return push(itemScreen(it.id));
    case "collection": return push(collectionScreen(it));
    case "extra": case "clip": return play(it.id, 0, { extra: true });
  }
}
function quickPlay(it) {
  if (isMusic(it)) return it.type === "track" ? openMusic(it) : musicPlay(ctxOf(it));
  if (it.type === "movie" || it.type === "episode") return play(it.id, it.offset || 0);
  if (it.type === "extra" || it.type === "clip") return play(it.id, 0, { extra: true });
  openItem(it);
}
let loadingT;
async function play(id, offset, opts = {}) {
  if (nav.busy) return; nav.busy = true;
  document.body.classList.add("starting");
  clearTimeout(loadingT); loadingT = setTimeout(() => document.body.classList.remove("starting"), 15000);
  pad.blockUntil = Date.now() + 10000;   // mpv startuje kilka sekund
  try {
    if (opts.local) await api("/api/offline/play", { id, offset });
    else await api("/api/play", { id, offset, shuffle: !!opts.shuffle, extra: !!opts.extra });
  }
  catch (e) { document.body.classList.remove("starting"); toast("Błąd odtwarzania: " + e.message, 6000); }
  finally { setTimeout(() => nav.busy = false, 3000); }
}
async function setWatched(it, w, s) {
  try {
    await api("/api/watched", { id: it.id, watched: w });
    toast(w ? "Oznaczono jako obejrzane" : "Oznaczono jako nieobejrzane");
    refresh(s || scr(), true);
  } catch (e) { toast("Błąd: " + e.message); }
}
function contextMenu(it, s) {
  if (!it || !it.id || it.type === "person") return;
  if (isMusic(it)) return musicMenu(it);
  const items = [];
  if (it.type === "movie" || it.type === "episode") {
    items.push({ label: it.offset ? "Wznów od " + hms(it.offset) : "Odtwórz", act: () => play(it.id, it.offset || 0) });
    if (it.offset) items.push({ label: "Odtwórz od początku", act: () => play(it.id, 0) });
  }
  if (["movie", "episode", "show", "season"].includes(it.type)) {
    items.push(it.watched ? { label: "Oznacz jako nieobejrzane", act: () => setWatched(it, false, s) }
      : { label: "Oznacz jako obejrzane", act: () => setWatched(it, true, s) });
  }
  if (it.type === "episode" && it.show) {
    items.push({ label: "Przejdź do serialu", act: () => push(showScreen(it.show)) });
    if (it.season) items.push({ label: "Przejdź do sezonu", act: () => push(showScreen(it.show, it.season)) });
  }
  if ((it.type === "movie" || it.type === "episode") && !nav.offline) {
    if (it.dl && it.dl.status === "done") items.push({ label: "Usuń z pobranych", act: () => delDownload(it.id, s) });
    else if (!it.dl) items.push({ label: "Pobierz na dysk", act: () => startDownload(it.id, s) });
  }
  if (["movie", "episode", "show"].includes(it.type)) items.push({ label: "Szczegóły", act: () => openItem(it) });
  if (!items.length) return;
  openModal({ title: it.title + (it.type === "episode" && it.epTitle ? " — " + it.epTitle : ""), items, i: 0 });
}
function streamPicker(kind, d, onDone, onAdded) {
  const list = kind === "audio" ? d.audio : d.subs;
  const items = list.map(s => ({ label: s.title, sub: s.detail || "", selected: s.selected, act: async () => {
    try {
      await api("/api/streams", kind === "audio" ? { part: d.part, audio: s.id } : { part: d.part, sub: s.id });
      list.forEach(x => x.selected = x === s);
      onDone && onDone();
    } catch (e) { toast("Błąd: " + e.message); }
  } }));
  if (kind === "subs") items.push({ label: "Szukaj napisów online…", sub: "OpenSubtitles — także w innych językach", act: () => subSearch(d, onAdded) });
  openModal({ title: kind === "audio" ? "Ścieżka dźwiękowa" : "Napisy", items });
}
const SUB_LANGS = [["pl", "Polski"], ["en", "Angielski"], ["de", "Niemiecki"], ["fr", "Francuski"], ["es", "Hiszpański"],
  ["it", "Włoski"], ["cs", "Czeski"], ["uk", "Ukraiński"], ["ru", "Rosyjski"], ["pt", "Portugalski"]];
function subSearch(d, done) {
  openModal({ title: "Szukaj napisów — język", items: SUB_LANGS.map(([code, name]) => ({ label: name, act: async () => {
    toast("Szukam napisów…", 10000);
    try {
      const r = await api(`/api/subsearch?id=${encodeURIComponent(d.id)}&lang=${code}`);
      if (!r.results.length) return toast("Brak napisów w tym języku", 4000);
      toast("Znaleziono: " + r.results.length, 1500);
      openModal({ title: "Napisy: " + name, text: "Twój plik: " + r.file, items: r.results.map(x => ({
        label: x.title, sub: `${x.provider}${x.score ? " · ocena " + x.score : ""}${x.good ? " · ★ pasuje do pliku" : ""}`,
        act: async () => {
          toast("Pobieram napisy…", 20000);
          try { const n = await api("/api/subdownload", { id: d.id, key: x.key }); toast("Dodano i wybrano: " + n.title, 4000); done && done(); }
          catch (e) { toast("Błąd: " + e.message, 6000); }
        } })) });
    } catch (e) { toast("Błąd: " + e.message, 6000); }
  } })) });
}
async function startDownload(id, s) {
  const go = async lite => {
    try { const e = await api("/api/download", { id, lite }); toast(`Dodano do pobierania · ${lite ? "ok. " : ""}${gb(e.size)}`, 4000); refresh(s || scr(), true); }
    catch (e) { toast("Nie można pobrać: " + e.message, 7000); }
  };
  let o = null;
  try { o = await api("/api/dlopts?id=" + id); } catch (e) { /* bez wyboru */ }
  if (!o || !o.liteOk) return go(false);
  openModal({ title: "Pobierz — jakość", items: [
    { label: "Oryginał", sub: `${gb(o.orig)} · ${(o.res || "").toUpperCase()}${o.hdr ? " · " + o.hdr : ""}`, act: () => go(false) },
    { label: "Wersja lekka 1080p", sub: `ok. ${gb(o.lite)} · bez HDR · serwer najpierw konwertuje`, act: () => go(true) },
    { label: "Anuluj" }] });
}
async function delDownload(id, s) {
  try { await api("/api/download/delete", { id }); toast("Usunięto z pobranych"); refresh(s || scr(), true); }
  catch (e) { toast("Błąd: " + e.message); }
}
function dlButton(d, s) {
  const st = d.dl;
  if (!st) return { id: "dl", icon: "download", tip: "Pobierz na dysk", act: () => startDownload(d.id, s) };
  if (st.status === "done") return { id: "dl", icon: "downloaded", tip: "Pobrane — gra z dysku", act: () => openModal({ title: "Pobrane na dysk", items: [
    { label: "Usuń z pobranych", act: () => delDownload(d.id, s) }, { label: "Anuluj" }] }) };
  const pct = st.size ? Math.floor(100 * st.got / st.size) : 0;
  return { id: "dl", icon: "download", tip: st.status === "error" ? "Błąd pobierania" : st.status === "queued" ? "W kolejce do pobrania" : `Pobieranie ${pct}%`,
    act: () => openModal({ title: "Pobieranie", items: [{ label: "Anuluj pobieranie", act: () => delDownload(d.id, s) }, { label: "Zamknij" }] }) };
}

// ---------- nagłówek „hero" ----------
function heroHTML(it, opts = {}) {
  const meta = [];
  if (it.type === "episode") meta.push(esc(it.sub.replace(" — ", " · ")));
  if (it.year && it.type !== "episode") meta.push(it.year);
  if (it.duration && it.type !== "show") meta.push(mins(it.duration));
  if (it.type === "show" && it.seasons) meta.push(it.seasons + (it.seasons === 1 ? " sezon" : it.seasons < 5 ? " sezony" : " sezonów"));
  if (it.cr) meta.push(`<span class="cr">${esc(it.cr)}</span>`);
  if (it.rating) meta.push(`${icon("star", "st")} ${Number(it.rating).toFixed(1)}`);
  const logo = it.logo ? `<img class="hlogo" src="${img(it.logo, 640, 240, 1)}" alt="">` : `<h1 class="htitle">${esc(it.title)}</h1>`;
  const g = (it.genres || []).length ? `<div class="hgen">${esc(it.genres.join(" · "))}</div>` : "";
  let prog = "";
  if (it.offset && it.duration) prog = `<div class="hprog"><div class="prog"><i style="width:${Math.min(100, 100 * it.offset / it.duration)}%"></i></div><span>Pozostało ${mins(it.duration - it.offset)}</span></div>`;
  return `<div class="hlogo-wrap">${logo}</div><div class="hmeta">${meta.join('<span class="dot">·</span>')}</div>${g}${prog}
    <p class="hsum">${esc(it.summary || "")}</p>`;
}

// ---------- ekran główny ----------
function homeScreen() {
  const s = new Screen({ mode: "hero", railKey: "home" });
  s.load = async () => { s.data = await api("/api/home"); };
  s.build = () => {
    const root = el("div");
    s.hero = el("div", "hero"); root.appendChild(s.hero);
    const sc = el("div", "scroller rows-hero"); root.appendChild(sc);
    s.rows = s.data.rows.map(r => new Row({ title: r.title, items: r.items, wide: r.wide, cls: r.wide ? "wide" : "", render: cardFor(r) }));
    s.rows.forEach(r => sc.appendChild(r.build()));
    if (!s.rows.length) sc.appendChild(el("div", "center", "<p>Brak pozycji do wyświetlenia</p>"));
    return root;
  };
  let ht;
  s.onFocus = it => {
    if (!it) return;
    backdrop(it.art, it.blur);
    clearTimeout(ht);
    ht = setTimeout(() => { s.hero.innerHTML = heroHTML(it); s.hero.classList.remove("fade"); void s.hero.offsetWidth; s.hero.classList.add("fade"); }, 120);
  };
  s.restoreBg = () => { const it = s.cur(); it && backdrop(it.art, it.blur, true); };
  return s;
}

// ---------- biblioteka ----------
const GRID_COLS = 7;
function gridRows(items, extra = {}) {
  const rows = [];
  for (let i = 0; i < items.length; i += GRID_COLS)
    rows.push(new Row(Object.assign({ key: "g" + i, items: items.slice(i, i + GRID_COLS), kind: "grid", align: true, scroll: false, render: posterCard }, extra)));
  return rows;
}
function sectionScreen(sec) {
  const s = new Screen({ mode: "page", railKey: "sec" + sec.id, topRows: 3 });
  s.tab = s.tab || 1;   // 0 Polecane, 1 Biblioteka, 2 Kolekcje
  s.sort = 0; s.unw = false;
  const tabs = ["Polecane", "Biblioteka", "Kolekcje"];
  s.load = async () => {
    if (s.tab === 0) { s.data = await api("/api/recommended?id=" + sec.id); s.mode = "hero"; }
    else if (s.tab === 1) {
      const so = (s.data && s.data.sorts) || [["titleSort", "Tytuł"]];
      s.data = await api(`/api/section?id=${sec.id}&sort=${encodeURIComponent(so[s.sort][0])}&unwatched=${s.unw ? 1 : 0}`);
      s.mode = "page";
    } else { s.data = Object.assign(s.data || {}, await api("/api/collections?id=" + sec.id)); s.mode = "page"; }
  };
  const switchTab = async t => {
    if (t === s.tab) return;
    s.tab = t; s.r = 0;
    s.data = s.tab === 1 ? null : s.data;
    await open(s);
  };
  s.build = () => {
    const root = el("div");
    const head = el("div", "lhead");
    head.appendChild(el("h1", "", esc(sec.title)));
    const tabRow = new Row({ key: "tabs", kind: "tabs", items: tabs.map((t, i) => ({ id: "t" + i, label: t })), i: s.tab, align: true, scroll: false,
      render: (t, i) => el("div", "tab" + (i === s.tab ? " on" : ""), esc(t.label)), onSelect: (t, i) => switchTab(i) });
    head.appendChild(tabRow.build());
    s.rows = [tabRow];
    if (s.tab === 0) {
      root.appendChild(head);
      s.hero = el("div", "hero small"); root.appendChild(s.hero);
      const sc = el("div", "scroller rows-hero"); root.appendChild(sc);
      for (const r of s.data.rows) { const row = new Row({ title: r.title, items: r.items, wide: r.wide, cls: r.wide ? "wide" : "", render: cardFor(r) }); s.rows.push(row); sc.appendChild(row.build()); }
    } else {
      const sc = el("div", "scroller grid-wrap"); root.appendChild(sc);
      sc.appendChild(head);
      if (s.tab === 1) {
        const so = s.data.sorts;
        const tools = new Row({ key: "tools", kind: "btns", align: true, scroll: false, items: [
          { id: "sort", icon: "sort", label: "Sortuj: " + so[s.sort][1] },
          { id: "unw", icon: "filter", label: s.unw ? "Tylko nieobejrzane" : "Wszystkie" }],
          render: btnEl,
          onSelect: b => {
            if (b.id === "sort") openModal({ title: "Sortowanie", items: so.map((x, i) => ({ label: x[1], selected: i === s.sort, act: () => { s.sort = i; s.r = 1; open(s); } })) });
            else { s.unw = !s.unw; s.r = 1; open(s); }
          } });
        const bar = tools.build(); bar.appendChild(el("div", "count-lbl", `${s.data.grid.length} pozycji`));
        sc.appendChild(bar); s.rows.push(tools);
      }
      const list = s.data.grid;
      if (!list.length) sc.appendChild(el("div", "center", "<p>Brak pozycji</p>"));
      for (const row of gridRows(list)) { s.rows.push(row); sc.appendChild(row.build()); }
    }
    return root;
  };
  s.onFocus = (it, row) => {
    if (s.tab === 0) {
      if (row.key === "tabs") return;
      backdrop(it && it.art, it && it.blur);
      if (it && s.hero) { s.hero.innerHTML = heroHTML(it); }
    } else if (row.kind === "tabs") backdrop(null, null);
    document.body.classList.toggle("hero-hidden", s.tab === 0 && row.key === "tabs");
  };
  s.afterMount = () => { if (s.tab === 0 && s.rows[1]) { const it = s.rows[1].cur(); if (it && s.hero) s.hero.innerHTML = heroHTML(it); } };
  s.onTop = () => { };
  return s;
}
function collectionScreen(c) {
  const s = new Screen({ mode: "page", topRows: 1 });
  s.load = async () => { s.data = await api("/api/collection?id=" + c.id); };
  s.build = () => {
    const root = el("div");
    const sc = el("div", "scroller grid-wrap"); root.appendChild(sc);
    sc.appendChild(el("div", "lhead", `<h1>${esc(s.data.title)}</h1>`));
    s.rows = gridRows(s.data.grid); s.rows.forEach(r => sc.appendChild(r.build()));
    backdrop(s.data.art, null, true);
    return root;
  };
  return s;
}

// ---------- szczegóły filmu / odcinka ----------
function detailHead(d, extra = "") {
  const meta = [];
  if (d.type === "episode") meta.push(esc(d.seasonTitle + " · Odcinek " + d.index));
  if (d.year) meta.push(d.year);
  if (d.duration && d.type !== "show") meta.push(mins(d.duration));
  if (d.type === "show") meta.push(d.seasons + (d.seasons === 1 ? " sezon" : d.seasons < 5 ? " sezony" : " sezonów"));
  if (d.cr) meta.push(`<span class="cr">${esc(d.cr)}</span>`);
  for (const r of d.ratings || []) meta.push(`<span class="rt-src">${esc(r.src)}</span> ${esc(r.v)}`);
  const logo = d.logo ? `<img class="hlogo big" src="${img(d.logo, 720, 280, 1)}" alt="">` : `<h1 class="htitle big">${esc(d.title)}</h1>`;
  const badges = (d.badges || []).map(b => `<span class="badge">${esc(b)}</span>`).join("");
  return `<div class="hlogo-wrap">${logo}</div>
    ${d.type === "episode" ? `<h2 class="eptitle">${esc(d.epTitle)}</h2>` : ""}
    <div class="hmeta">${meta.join('<span class="dot">·</span>')}</div>
    ${(d.genres || []).length ? `<div class="hgen">${esc(d.genres.join(" · "))}</div>` : ""}
    ${badges ? `<div class="badges">${badges}</div>` : ""}
    <div class="btn-slot"></div>
    ${extra}
    ${d.tagline ? `<p class="tagline">${esc(d.tagline)}</p>` : ""}
    <p class="hsum long">${esc(d.summary || "")}</p>`;
}
function itemScreen(id) {
  const s = new Screen({ mode: "page", topRows: 1 });
  s.load = async () => { s.data = await api("/api/item?id=" + encodeURIComponent(id)); };
  s.build = () => {
    const d = s.data;
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const left = d.duration ? d.duration - (d.offset || 0) : 0;
    const crew = [];
    if (d.directors && d.directors.length) crew.push(`<span>Reżyseria</span> ${esc(d.directors.join(", "))}`);
    if (d.writers && d.writers.length) crew.push(`<span>Scenariusz</span> ${esc(d.writers.join(", "))}`);
    const extraInfo = (left ? `<div class="ends">${d.offset ? "Pozostało " + mins(left) + " · " : ""}Koniec o ${endsAt(left)}</div>` : "") +
      (d.offset && d.duration ? `<div class="hprog"><div class="prog"><i style="width:${Math.min(100, 100 * d.offset / d.duration)}%"></i></div></div>` : "");
    const head = el("div", "dhead", detailHead(d, extraInfo) + (crew.length ? `<div class="crew">${crew.join("<br>")}</div>` : ""));
    sc.appendChild(head);
    const curA = () => (d.audio.find(a => a.selected) || {}).title || "—";
    const curS = () => (d.subs.find(a => a.selected) || {}).title || "Brak";
    const btns = [];
    const local = d.dl && d.dl.status === "done";
    const lo = { local };
    if (d.offset) {
      btns.push({ id: "resume", icon: "play", label: local ? "Wznów z dysku" : "Wznów", primary: true, act: () => play(d.id, d.offset, lo) });
      btns.push({ id: "restart", icon: "restart", tip: "Od początku", act: () => play(d.id, 0, lo) });
    } else btns.push({ id: "play", icon: "play", label: local ? "Odtwórz z dysku" : "Odtwórz", primary: true, act: () => play(d.id, 0, lo) });
    if (d.trailer) btns.push({ id: "trailer", icon: "trailer", tip: "Zwiastun", act: () => play(d.trailer, 0, { extra: true }) });
    btns.push({ id: "watched", icon: d.watched ? "check" : "uncheck", tip: d.watched ? "Obejrzane" : "Oznacz jako obejrzane", act: () => setWatched(d, !d.watched, s) });
    if (d.audio.length > 1) btns.push({ id: "audio", icon: "audio", tip: "Dźwięk: " + curA(), act: () => streamPicker("audio", d, () => refreshBtns()) });
    btns.push({ id: "subs", icon: "subs", tip: "Napisy: " + curS(), act: () => streamPicker("subs", d, () => refreshBtns(), () => refresh(s, true)) });
    btns.push(dlButton(d, s));
    if (d.type === "episode") btns.push({ id: "show", icon: "show", tip: "Przejdź do serialu", act: () => push(showScreen(d.show, d.season)) });
    const brow = new Row({ key: "btns", kind: "btns", items: btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    $(".btn-slot", head).appendChild(brow.build());
    const streamsInfo = el("div", "streams");
    const refreshBtns = () => {
      streamsInfo.innerHTML = `${icon("audio")} ${esc(curA())}<span class="dot">·</span>${icon("subs")} ${esc(curS())}`;
      btns.forEach((b, i) => { if (b.id === "audio") b.tip = "Dźwięk: " + curA(); if (b.id === "subs") b.tip = "Napisy: " + curS(); const t = brow.els[i].querySelector(".tip"); if (t) t.textContent = b.tip || ""; });
    };
    $(".btn-slot", head).after(streamsInfo); refreshBtns();
    s.rows = [brow];
    const add = r => { s.rows.push(r); sc.appendChild(r.build()); };
    if (d.episodes && d.episodes.length > 1) {
      const i = Math.max(0, d.episodes.findIndex(e => e.id === d.id));
      add(new Row({ key: "eps", title: d.seasonTitle, items: d.episodes, i, cls: "wide", render: epCard, onSelect: e => e.id === d.id ? play(d.id, d.offset || 0) : push(itemScreen(e.id)) }));
    }
    if (d.people.length) add(new Row({ key: "cast", title: "Obsada i ekipa", items: d.people, kind: "people", render: personCard, onSelect: p => push(personScreen(p)) }));
    if (d.extras.length) add(new Row({ key: "extras", title: "Dodatki", items: d.extras, cls: "wide", render: wideCard }));
    for (const r of d.related) add(new Row({ key: "rel" + r.title, title: r.title, items: r.items, render: posterCard }));
    backdrop(d.art, d.blur, true);
    return root;
  };
  s.restoreBg = () => backdrop(s.data.art, s.data.blur, true);
  return s;
}

// ---------- serial ----------
function showScreen(id, seasonId) {
  const s = new Screen({ mode: "page", topRows: 1 });
  s.load = async () => {
    s.data = await api("/api/show?id=" + encodeURIComponent(id));
    const d = s.data;
    const want = s.seasonSel || seasonId || (d.next && d.next.season) || (d.seasonList[0] && d.seasonList[0].id);
    s.seasonSel = want;
    s.eps = want ? (await api("/api/season?id=" + want)).items : [];
  };
  s.build = () => {
    const d = s.data;
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const stat = d.unwatched > 0 ? `<div class="ends">${d.leafCount} odc. · ${d.unwatched} nieobejrzanych</div>` : `<div class="ends">${d.leafCount} odc. · wszystkie obejrzane</div>`;
    const head = el("div", "dhead", detailHead(d, stat));
    sc.appendChild(head);
    const btns = [];
    if (d.next) btns.push({ id: "play", icon: "play", primary: true, label: (d.next.offset ? "Wznów " : "Odtwórz ") + d.next.label, act: () => play(d.next.id, d.next.offset) });
    btns.push({ id: "shuffle", icon: "shuffle", tip: "Losowo", act: () => play(d.id, 0, { shuffle: true }) });
    if (d.trailer) btns.push({ id: "trailer", icon: "trailer", tip: "Zwiastun", act: () => play(d.trailer, 0, { extra: true }) });
    btns.push({ id: "watched", icon: d.unwatched ? "uncheck" : "check", tip: d.unwatched ? "Oznacz serial jako obejrzany" : "Oznacz jako nieobejrzany", act: () => setWatched(d, !!d.unwatched, s) });
    btns.push({ id: "dl", icon: "download", tip: "Pobierz sezon", act: async () => {
      const se = d.seasonList.find(x => x.id === s.seasonSel) || d.seasonList[0];
      if (!se) return;
      const go = async (unw, lite) => {
        toast("Dodaję do pobierania…", 8000);
        try { const r = await api("/api/download", { season: se.id, unwatched: unw, lite }); toast(`Dodano ${r.count} odc. do pobierania`, 4000); refresh(s, true); }
        catch (e) { toast("Nie można pobrać: " + e.message, 7000); }
      };
      let o = null;
      try { o = await api("/api/dlopts?id=" + se.id); } catch (e) { /* bez wyboru */ }
      const items = [
        { label: "Nieobejrzane odcinki", sub: se.unwatched + " odc." + (o ? " · ok. " + gb(o.orig * se.unwatched) : ""), act: () => go(true, false) },
        { label: "Cały sezon", sub: se.count + " odc." + (o ? " · ok. " + gb(o.orig * se.count) : ""), act: () => go(false, false) }];
      if (o && o.liteOk) items.push(
        { label: "Nieobejrzane — wersja lekka 1080p", sub: "ok. " + gb(o.lite * se.unwatched) + " · bez HDR", act: () => go(true, true) },
        { label: "Cały sezon — wersja lekka 1080p", sub: "ok. " + gb(o.lite * se.count) + " · bez HDR", act: () => go(false, true) });
      items.push({ label: "Anuluj" });
      openModal({ title: "Pobierz: " + se.title, items });
    } });
    const brow = new Row({ key: "btns", kind: "btns", items: btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    $(".btn-slot", head).appendChild(brow.build());
    s.rows = [brow];
    const add = r => { s.rows.push(r); sc.appendChild(r.build()); };
    if (d.seasonList.length > 1) {
      const si = Math.max(0, d.seasonList.findIndex(x => x.id === s.seasonSel));
      const seasons = d.seasonList.map(x => ({ id: x.id, type: "season", title: x.title, sub: x.count + " odc.", poster: x.poster, unwatched: x.unwatched, show: d.id, watched: x.unwatched === 0 }));
      const srow = new Row({ key: "seasons", title: "Sezony", items: seasons, i: si, kind: "seasons", render: posterCard,
        onSelect: () => { s.r = s.rows.indexOf(epRow); s.focus(); } });
      add(srow);
      s.onFocus = (it, row) => {
        if (row !== srow || !it || it.id === s.seasonSel) return;
        clearTimeout(s.st);
        s.st = setTimeout(async () => {
          s.seasonSel = it.id;
          try {
            const e = await api("/api/season?id=" + it.id);
            if (s.seasonSel !== it.id) return;
            s.eps = e.items; epRow.title = it.title;
            epRow.el.querySelector(".rt").textContent = it.title;
            epRow.setItems(e.items, firstUnwatched(e.items)); s.hydrate();
          } catch (err) { toast("Błąd: " + err.message); }
        }, 350);
      };
    }
    const seasonTitle = (d.seasonList.find(x => x.id === s.seasonSel) || {}).title || "Odcinki";
    const epRow = new Row({ key: "eps", title: seasonTitle, items: s.eps, i: firstUnwatched(s.eps), cls: "wide", render: epCard, onSelect: e => push(itemScreen(e.id)) });
    add(epRow);
    if (d.people.length) add(new Row({ key: "cast", title: "Obsada", items: d.people, kind: "people", render: personCard, onSelect: p => push(personScreen(p)) }));
    if (d.extras.length) add(new Row({ key: "extras", title: "Dodatki", items: d.extras, cls: "wide", render: wideCard }));
    for (const r of d.related) add(new Row({ key: "rel" + r.title, title: r.title, items: r.items, render: posterCard }));
    backdrop(d.art, d.blur, true);
    return root;
  };
  s.restoreBg = () => backdrop(s.data.art, s.data.blur, true);
  return s;
}
function firstUnwatched(eps) { const i = eps.findIndex(e => !e.watched); return i < 0 ? 0 : i; }

// ---------- wyszukiwanie ----------
function searchScreen() {
  const s = new Screen({ mode: "page", railKey: "search", topRows: 4 });
  s.q = "";
  let timer;
  const L1 = [..."abcdefghijklmnopqrstuvwxyz"];
  const L2 = [..."ąćęłńóśźż1234567890"];
  const type = ch => { s.q += ch; refresh_(); };
  const keyRow = (k, chars) => new Row({ key: k, kind: "keys", align: true, scroll: false, items: chars.map(c => ({ id: c, label: c })),
    render: c => el("div", "key", esc(c.label)), onSelect: c => type(c.label) });
  const ctl = new Row({ key: "ctl", kind: "keys", align: true, scroll: false, items: [
    { id: "sp", label: "Spacja", icon: "space", act: () => type(" ") },
    { id: "bs", label: "Usuń", icon: "backspace", act: () => { s.q = s.q.slice(0, -1); refresh_(); } },
    { id: "cl", label: "Wyczyść", icon: "clear", act: () => { s.q = ""; refresh_(); } }],
    render: c => el("div", "key wide", `${icon(c.icon)}<span>${esc(c.label)}</span>`), onSelect: c => c.act() });
  const r1 = keyRow("k1", L1), r2 = keyRow("k2", L2);
  s.results = [];
  s.load = async () => { };
  function refresh_() {
    s.box.innerHTML = s.q ? esc(s.q) + '<span class="caret"></span>' : '<span class="ph">Wpisz tytuł…</span><span class="caret"></span>';
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try { s.results = s.q.trim() ? (await api("/api/search?q=" + encodeURIComponent(s.q))).rows : []; } catch (e) { s.results = []; }
      const keep = s.stash(); s.mount(keep);
    }, 400);
  }
  s.build = () => {
    const root = el("div");
    const sc = el("div", "scroller search"); root.appendChild(sc);
    s.box = s.box || el("div", "sbox");
    sc.appendChild(s.box);
    if (!s.box.innerHTML) s.box.innerHTML = '<span class="ph">Wpisz tytuł…</span><span class="caret"></span>';
    s.rows = [r1, r2, ctl];
    [r1, r2, ctl].forEach(r => sc.appendChild(r.build()));
    for (const r of s.results) { const row = new Row({ key: "res" + r.title, title: r.title, items: r.items, wide: r.wide, cls: r.wide ? "wide" : "", render: r.music ? squareCard : cardFor(r) }); s.rows.push(row); sc.appendChild(row.build()); }
    if (s.q.trim() && !s.results.length) sc.appendChild(el("div", "nores", "Brak wyników"));
    backdrop(null, null, true);
    return root;
  };
  s.typeChar = ch => type(ch.toLowerCase());
  s.backspace = () => { s.q = s.q.slice(0, -1); refresh_(); };
  return s;
}

// ---------- osoba (aktor / reżyser) ----------
function personScreen(p) {
  const s = new Screen({ mode: "page", topRows: 1 });
  s.load = async () => { s.data = await api(`/api/person?id=${encodeURIComponent(p.id || "")}&key=${encodeURIComponent(p.key || "")}&name=${encodeURIComponent(p.name || "")}`); };
  s.build = () => {
    const d = s.data, w = d.wiki;
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const ph = d.photo || p.photo;
    const initials = (d.name || "?").split(" ").map(x => x[0]).slice(0, 2).join("");
    const head = el("div", "phead", `<div class="pphoto"${ph ? ` style="background-image:url('${img(ph, 500, 500)}')"` : ""}>${ph ? "" : esc(initials)}</div>
      <div class="pinfo"><h1>${esc(d.name)}</h1>${w && w.desc ? `<div class="pdesc">${esc(w.desc)}</div>` : ""}
      ${d.born ? `<div class="hgen">ur. ${esc(d.born)}${d.place ? ", " + esc(d.place) : ""}${d.died ? ` · zm. ${esc(d.died)}` : ""}</div>` : ""}
      ${p.role ? `<div class="hgen">W tym tytule: ${esc(p.role)}</div>` : ""}
      ${w ? `<p class="pbio">${esc(w.bio)}</p><div class="psrc">Źródło: ${w.lang === "plex" ? "Plex" : "Wikipedia" + (w.lang === "en" ? " (angielska)" : "")}</div>` : `<p class="pbio dim">Brak biografii w Wikipedii.</p>`}</div>`);
    sc.appendChild(head);
    s.rows = [];
    for (const r of d.rows) { const row = new Row({ key: r.title, title: r.title, items: r.items, render: posterCard }); s.rows.push(row); sc.appendChild(row.build()); }
    if (!d.rows.length) sc.appendChild(el("div", "nores", "Brak innych tytułów z tą osobą"));
    backdrop(null, null, true);
    return root;
  };
  s.onFocus = it => { if (it) backdrop(it.art || null, null); };
  return s;
}

// ---------- tytuł spoza biblioteki (Plex Discover) ----------
function remoteScreen(id) {
  const s = new Screen({ mode: "page", topRows: 1 });
  s.load = async () => { s.data = await api("/api/remote?id=" + encodeURIComponent(id)); };
  s.build = () => {
    const d = s.data;
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const hd = { type: "remote", title: d.title, year: d.year, duration: d.kind === "movie" ? d.duration : 0, cr: d.content,
      ratings: d.rating ? [{ src: "★", v: String(d.rating).replace(".", ",") }] : [], genres: d.genres,
      badges: [d.kind === "show" ? "Serial" : "Film", d.local ? "W Twojej bibliotece" : "Nie ma w Twojej bibliotece"],
      tagline: d.orig ? "Tytuł oryginalny: " + d.orig : "", summary: d.summary };
    const head = el("div", "dhead", detailHead(hd));
    sc.appendChild(head);
    const btns = d.local
      ? [{ id: "open", icon: "play", label: "Otwórz w bibliotece", primary: true, act: () => openItem(d.local) }]
      : [{ id: "info", icon: "cloudoff", label: "Brak w bibliotece", act: () => toast("Tego tytułu nie ma na Twoim serwerze Plex", 3000) }];
    const brow = new Row({ key: "btns", kind: "btns", items: btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    $(".btn-slot", head).appendChild(brow.build());
    s.rows = [brow];
    if (d.people.length) { const r = new Row({ key: "cast", title: "Obsada i ekipa", items: d.people, kind: "people", render: personCard, onSelect: p => push(personScreen(p)) }); s.rows.push(r); sc.appendChild(r.build()); }
    backdrop(d.art, null, true);
    return root;
  };
  s.restoreBg = () => backdrop(s.data.art, null, true);
  return s;
}

// ---------- muzyka ----------
const MUS = { st: { active: false }, curId: null, qsig: "" };
const isMusic = it => it && ["artist", "album", "track", "playlist"].includes(it.type);
function squareCard(it) {
  const c = el("div", "card sq");
  const round = it.type === "artist";
  const im = imgBox(round ? "round" : "", it.poster ? img(it.poster, 300, 300) : "");
  if (!it.poster) im.innerHTML = icon(round ? "person" : "music");
  if (it.qi != null && MUS.st.pos === it.qi) im.insertAdjacentHTML("beforeend", `<div class="nowb">${icon("eq")}</div>`);
  c.append(im, el("div", "t", esc(it.title)), el("div", "s", esc(it.sub != null ? it.sub : it.artist || "")));
  return c;
}
function trackLine(t, opts = {}) {
  const e = el("div", "tline" + (MUS.st.cur && MUS.st.cur.id === t.id ? " playing" : ""));
  e.dataset.tid = t.id;
  const sub = opts.artist ? `<small>${esc(t.artist)}${t.album ? " · " + esc(t.album) : ""}</small>` : "";
  e.innerHTML = `<span class="n">${opts.artist ? opts.no : (t.index || "")}</span>${icon("eq", "pl")}<span class="tt"><b>${esc(t.title)}</b>${sub}</span>` +
    (!opts.artist && t.artist && opts.albumArtist && t.artist !== opts.albumArtist ? `<span class="ta">${esc(t.artist)}</span>` : "") +
    `<span class="d">${hms(t.duration || 0)}</span>`;
  return e;
}
function markPlaying() {
  const id = MUS.st.cur && MUS.st.cur.id;
  $$(".tline").forEach(e => e.classList.toggle("playing", e.dataset.tid === id));
}
async function musicPlay(body, openNow = true) {
  if (nav.busy) return; nav.busy = true;
  try {
    const r = await api("/api/music/play", body);
    if (body.mode === "append") toast(`Dodano do kolejki (${r.added})`);
    else if (body.mode === "next") toast("Zagra jako następny");
    await musicPoll(true);
    if (openNow && !body.mode) openNP();
  } catch (e) { toast("Błąd odtwarzania: " + e.message, 6000); }
  finally { setTimeout(() => nav.busy = false, 800); }
}
function sleepMenu() {
  const names = ["Wyłączony", "15 min", "30 min", "45 min", "1 godz.", "1,5 godz.", "Po tym utworze"];
  const cur = MUS.st && MUS.st.sleep;
  openModal({ title: "Wyłącznik czasowy", cls: "small", items: names.map((label, i) => ({ label,
    sub: i === 0 && cur ? "Teraz: " + (cur === "po tym" ? "po tym utworze" : "za " + cur) : "",
    act: () => musicCtl("sleep", i).then(() => toast(i ? "Wyłącznik: " + label.toLowerCase() : "Wyłącznik wyłączony")) })) });
}
function musicCtl(cmd, arg) { return api("/api/music/ctl", { cmd, arg }).then(() => musicPoll(true)).catch(e => toast("Błąd: " + e.message)); }
const ctxOf = it => it.type === "track" ? { kind: "track", id: it.id } : { kind: it.type, id: it.id };
function musicMenu(it, ctx) {
  const items = [];
  if (it.type === "track") {
    if (ctx) items.push({ label: "Odtwórz od tego utworu", act: () => musicPlay({ kind: ctx.kind, id: ctx.id, startId: it.id }) });
    else items.push({ label: "Odtwórz", act: () => musicPlay({ kind: "track", id: it.id }) });
  } else {
    items.push({ label: "Odtwórz", act: () => musicPlay(ctxOf(it)) });
    items.push({ label: "Losowo", act: () => musicPlay(Object.assign(ctxOf(it), { shuffle: true })) });
  }
  if (MUS.st.active) {
    items.push({ label: "Odtwórz jako następny", act: () => musicPlay(Object.assign(ctxOf(it), { mode: "next" })) });
    items.push({ label: "Dodaj do kolejki", act: () => musicPlay(Object.assign(ctxOf(it), { mode: "append" })) });
  }
  const albumId = it.albumId || (it.type === "track" ? it.album : null), artistId = it.artistId || it.artist;
  if (albumId && it.type === "track" && !(ctx && ctx.kind === "album")) items.push({ label: "Przejdź do albumu", act: () => push(albumScreen(albumId)) });
  if (artistId && it.type !== "artist" && it.type !== "playlist") items.push({ label: "Przejdź do wykonawcy", act: () => push(artistScreen(artistId)) });
  openModal({ title: it.title, items, i: 0 });
}
function mdlBtn(kind, d, s) {
  const st = d.mdl, what = { album: "album", artist: "wykonawcę", playlist: "playlistę" }[kind];
  const dl = async () => {
    try { const r = await api("/api/mdl", { kind, id: d.id }); toast(`Pobieranie: ${r.count} utw.${r.size ? " · " + gb(r.size) : ""}`, 4000); refresh(s, true); }
    catch (e) { toast("Nie można pobrać: " + e.message, 6000); }
  };
  if (!CECHY.pobieranieMuzyki) return null;
  if (!st) return { id: "dl", icon: "download", tip: "Pobierz " + what, act: dl };
  const done = st.have >= st.total;
  return { id: "dl", icon: done ? "downloaded" : "download", tip: done ? `Pobrane (${st.total} utw.)` : `Pobieranie ${st.have} z ${st.total}`,
    act: () => openModal({ title: d.title, text: done ? `Pobrane na kartę · ${st.total} utw. · ${gb(st.size)}` : `Pobrano ${st.have} z ${st.total} utworów`, items: [
      ...(done ? [] : [{ label: "Wznów / odśwież", act: dl }]),
      ...(kind !== "album" ? [{ label: "Dociągnij nowe utwory", act: dl }] : []),
      { label: "Usuń z pobranych", act: async () => { await api("/api/mdl/delete", { kind, id: d.id }); toast("Usunięto z pobranych"); refresh(s, true); } },
      { label: "Zamknij" }] }) };
}
function openMusic(it) {
  switch (it.type) {
    case "artist": return push(artistScreen(it.id));
    case "album": return push(albumScreen(it.id));
    case "playlist": return push(playlistScreen(it.id));
    case "track": return musicPlay(it.album ? { kind: "album", id: it.album, startId: it.id } : { kind: "track", id: it.id });
  }
}

function musicScreen(sec) {
  const s = new Screen({ mode: "page", railKey: "sec" + sec.id, topRows: 3, music: true });
  s.tab = 0; s.sort = 0;
  const tabs = ["Polecane", "Wykonawcy", "Albumy", "Playlisty"], kinds = [null, "artists", "albums", "playlists"];
  s.load = async () => {
    if (s.tab === 0) s.data = await api("/api/music/home?id=" + sec.id);
    else {
      const so = (s.sorts || [["titleSort"]])[s.sort][0];
      s.data = await api(`/api/music/grid?id=${sec.id}&kind=${kinds[s.tab]}&sort=${encodeURIComponent(s.tab === 2 ? so : "titleSort")}`);
      if (s.data.sorts) s.sorts = s.data.sorts;
    }
  };
  s.build = () => {
    const root = el("div");
    const sc = el("div", "scroller grid-wrap"); root.appendChild(sc);
    const head = el("div", "lhead");
    head.appendChild(el("h1", "", esc(sec.title)));
    const tabRow = new Row({ key: "tabs", kind: "tabs", items: tabs.map((t, i) => ({ id: "t" + i, label: t })), i: s.tab, align: true, scroll: false,
      render: (t, i) => el("div", "tab" + (i === s.tab ? " on" : ""), esc(t.label)),
      onSelect: (t, i) => { if (i !== s.tab) { s.tab = i; s.r = 0; open(s); } } });
    head.appendChild(tabRow.build());
    sc.appendChild(head);
    s.rows = [tabRow];
    if (s.tab === 0) {
      for (const r of s.data.rows) { const row = new Row({ title: r.title, items: r.items, render: squareCard }); s.rows.push(row); sc.appendChild(row.build()); }
      if (!s.data.rows.length) sc.appendChild(el("div", "nores", "Brak propozycji — zacznij czegoś słuchać"));
    } else {
      if (s.tab === 2 && s.sorts) {
        const tools = new Row({ key: "tools", kind: "btns", align: true, scroll: false, items: [{ id: "sort", icon: "sort", label: "Sortuj: " + s.sorts[s.sort][1] }],
          render: btnEl, onSelect: () => openModal({ title: "Sortowanie", items: s.sorts.map((x, i) => ({ label: x[1], selected: i === s.sort, act: () => { s.sort = i; s.r = 1; open(s); } })) }) });
        const bar = tools.build(); bar.appendChild(el("div", "count-lbl", `${s.data.grid.length} albumów`));
        sc.appendChild(bar); s.rows.push(tools);
      }
      if (!s.data.grid.length) sc.appendChild(el("div", "center", "<p>Brak pozycji</p>"));
      for (const row of gridRows(s.data.grid, { render: squareCard })) { s.rows.push(row); sc.appendChild(row.build()); }
    }
    return root;
  };
  s.onFocus = (it, row) => { if (row.kind === "tabs" || row.kind === "btns") backdrop(null, null); else backdrop(it && it.art, null); };
  return s;
}

function artistScreen(id) {
  const s = new Screen({ mode: "page", topRows: 1, music: true });
  s.load = async () => { s.data = await api("/api/music/artist?id=" + encodeURIComponent(id)); };
  s.build = () => {
    const d = s.data;
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const meta = [];
    if (d.albums.length) meta.push(d.albums.length + (d.albums.length === 1 ? " album" : d.albums.length < 5 ? " albumy" : " albumów"));
    if (d.country) meta.push(esc(d.country));
    const head = el("div", "dhead artist", `<div class="hlogo-wrap"><h1 class="htitle big">${esc(d.title)}</h1></div>
      <div class="hmeta">${meta.join('<span class="dot">·</span>')}</div>
      ${(d.genres || []).length ? `<div class="hgen">${esc(d.genres.join(" · "))}</div>` : ""}
      <div class="btn-slot"></div><p class="hsum long">${esc(d.summary || "")}</p>`);
    sc.appendChild(head);
    const btns = [
      { id: "play", icon: "play", label: "Odtwórz", primary: true, act: () => musicPlay({ kind: "artist", id: d.id }) },
      { id: "shuffle", icon: "shuffle", tip: "Losowo", act: () => musicPlay({ kind: "artist", id: d.id, shuffle: true }) },
      ...(CECHY.pobieranieMuzyki ? [mdlBtn("artist", d, s)] : []),
      { id: "more", icon: "more", tip: "Więcej", act: () => musicMenu(d) }];
    const brow = new Row({ key: "btns", kind: "btns", items: btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    $(".btn-slot", head).appendChild(brow.build());
    s.rows = [brow];
    const add = r => { s.rows.push(r); sc.appendChild(r.build()); };
    if (d.albums.length) add(new Row({ key: "albums", title: "Albumy", items: d.albums.map(a => Object.assign({}, a, { sub: String(a.year || "") })), render: squareCard }));
    for (const r of d.related) add(new Row({ key: "rel" + r.title, title: r.title, items: r.items, render: squareCard }));
    backdrop(d.art, null, true);
    return root;
  };
  s.restoreBg = () => backdrop(s.data.art, null, true);
  return s;
}

function trackListScreen(kind, id) {
  const s = new Screen({ mode: "page", topRows: 1, music: true });
  s.load = async () => { s.data = await api(`/api/music/${kind}?id=` + encodeURIComponent(id)); };
  s.build = () => {
    const d = s.data, pl = kind === "playlist";
    const root = el("div");
    const sc = el("div", "scroller detail"); root.appendChild(sc);
    const n = pl ? d.count : d.tracks.length;
    const meta = [];
    if (!pl && d.year) meta.push(d.year);
    meta.push(n + (n === 1 ? " utwór" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? " utwory" : " utworów"));
    meta.push(mins(d.total));
    const head = el("div", "ahead", `<div class="acover"${d.poster ? ` style="background-image:url('${img(d.poster, 600, 600)}')"` : ""}>${d.poster ? "" : icon("music")}</div>
      <div class="ainfo"><h1>${esc(d.title)}</h1>${pl ? "" : `<div class="aart">${esc(d.artistTitle)}</div>`}
      <div class="hmeta">${meta.map(esc).join('<span class="dot">·</span>')}</div>
      ${(d.genres || []).length ? `<div class="hgen">${esc(d.genres.join(" · "))}</div>` : ""}
      <div class="btn-slot"></div>
      ${pl && d.count > d.tracks.length ? `<div class="ends">Lista pokazuje ${d.tracks.length} z ${d.count} — „Odtwórz” i „Losowo” grają całość</div>` : ""}
      ${d.summary ? `<p class="hsum">${esc(d.summary)}</p>` : ""}</div>`);
    sc.appendChild(head);
    const ctx = { kind, id: d.id };
    const btns = [
      { id: "play", icon: "play", label: "Odtwórz", primary: true, act: () => musicPlay(ctx) },
      { id: "shuffle", icon: "shuffle", tip: "Losowo", act: () => musicPlay(Object.assign({ shuffle: true }, ctx)) }];
    if (!pl && d.artist) btns.push({ id: "artist", icon: "person", tip: "Wykonawca: " + d.artistTitle, act: () => push(artistScreen(d.artist)) });
    if (CECHY.pobieranieMuzyki) btns.push(mdlBtn(kind, d, s));
    btns.push({ id: "more", icon: "more", tip: "Więcej", act: () => musicMenu(Object.assign({}, d, { type: kind })) });
    const brow = new Row({ key: "btns", kind: "btns", items: btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    $(".btn-slot", head).appendChild(brow.build());
    s.rows = [brow];
    let disc = null;
    d.tracks.forEach((t, i) => {
      const title = !pl && d.discs > 1 && t.disc !== disc ? "Płyta " + t.disc : "";
      disc = t.disc;
      const tr = Object.assign({ type: "track" }, t);
      const row = new Row({ key: "t" + i, kind: "trk", title, items: [tr], scroll: false,
        render: x => trackLine(x, { artist: pl, no: i + 1, albumArtist: d.artistTitle }),
        onSelect: x => musicPlay({ kind, id: d.id, startId: x.id }) });
      s.rows.push(row); sc.appendChild(row.build());
    });
    backdrop(d.art, null, true);
    return root;
  };
  s.key = function (k) {
    const it = this.cur();
    if (k === "menu" && it && it.type === "track") return musicMenu(it, { kind, id: this.data.id });
    if (k === "play" && it && it.type === "track") return musicPlay({ kind, id: this.data.id, startId: it.id });
    return Screen.prototype.key.call(this, k);
  };
  s.restoreBg = () => backdrop(s.data.art, null, true);
  return s;
}
const albumScreen = id => trackListScreen("album", id);
const playlistScreen = id => trackListScreen("playlist", id);

// ----- Teraz gra -----
function nowPlayingScreen() {
  const s = new Screen({ mode: "page", railKey: "np", np: true });
  s.load = async () => { await musicPoll(true); if (!MUS.st.active) throw new Error("Muzyka nie gra"); };
  s.build = () => {
    const root = el("div", "np");
    s.cover = el("div", "cover"); root.appendChild(s.cover);
    const info = el("div", "info"); root.appendChild(info);
    s.info = el("div", "meta"); info.appendChild(s.info);
    const seek = new Row({ key: "seek", kind: "seekrow", items: [{ id: "seek" }], scroll: false,
      render: () => { s.bar = el("div", "seek", `<span class="ct">0:00</span><div class="bar"><i></i></div><span class="dt">0:00</span><div class="tip">◀ ▶ przewijanie 10 s</div>`); return s.bar; },
      onSelect: () => musicCtl("pause") });
    s.btns = [
      { id: "prev", icon: "prev", act: () => musicCtl("prev") },
      { id: "pause", icon: "pause", primary: true, act: () => musicCtl("pause") },
      { id: "next", icon: "next", act: () => musicCtl("next") },
      { id: "shuffle", icon: "shuffle", tip: "Losowo", act: () => musicCtl("shuffle") },
      { id: "repeat", icon: "repeat", tip: "Powtarzanie", act: () => musicCtl("repeat") },
      ...(CECHY.wylacznik ? [{ id: "sleep", icon: "sleep", tip: "Wyłącznik czasowy", act: () => sleepMenu() }] : []),
      { id: "album", icon: "music", tip: "Przejdź do albumu", act: () => MUS.st.cur && push(albumScreen(MUS.st.cur.albumId)) },
      { id: "stop", icon: "stop", tip: "Zatrzymaj muzykę", act: () => musicCtl("stop").then(() => back()) }];
    const brow = new Row({ key: "btns", kind: "btns", items: s.btns, scroll: false, render: btnEl, onSelect: b => b.act() });
    const slot = el("div", "btn-slot"); slot.appendChild(brow.build());
    const sw = el("div", "seek-slot"); sw.appendChild(seek.build());
    info.append(sw, slot);
    s.qrow = new Row({ key: "queue", title: "Następne", items: [], render: squareCard, cls: "queue",
      onSelect: q => musicCtl("jump", q.qi) });
    const qw = el("div", "qwrap"); qw.appendChild(s.qrow.build()); root.appendChild(qw);
    s.rows = [seek, brow, s.qrow];
    s.r = 1; brow.i = 1;
    s.update(true);
    return root;
  };
  s.update = full => {
    const st = MUS.st;
    if (!s.root && !full) return;
    if (!st.active) return;
    const c = st.cur || {};
    if (c.id !== s.cid || full) {
      s.cid = c.id;
      s.cover.style.backgroundImage = c.thumb ? `url("${img(c.thumb, 700, 700)}")` : "";
      s.info.innerHTML = `<h1>${esc(c.title || (st.idle ? "Koniec kolejki" : ""))}</h1><div class="ar">${esc(c.artist || "")}</div>
        <div class="al">${esc([c.album, c.year].filter(Boolean).join(" · "))}</div>${c.fmt ? `<div class="badges"><span class="badge">${esc(c.fmt)}</span></div>` : ""}`;
      backdrop(c.art, null, true);
    }
    const dur = (c.duration || 0) / 1000, t = Math.min(st.time || 0, dur || Infinity);
    if (s.bar) {
      s.bar.querySelector(".ct").textContent = hms(t * 1000);
      s.bar.querySelector(".dt").textContent = dur ? "-" + hms((dur - t) * 1000) : "";
      s.bar.querySelector(".bar i").style.width = (dur ? 100 * t / dur : 0) + "%";
    }
    // przyciski: stan pauzy, losowo, powtarzanie
    const set = (id, ic, on, tip) => {
      const i = s.btns.findIndex(b => b.id === id), b = s.btns[i], e = s.rows[1].els && s.rows[1].els[i];
      if (!e) return;
      if (b.icon !== ic) { b.icon = ic; e.querySelector("svg").outerHTML = icon(ic); }
      e.classList.toggle("on", !!on);
      if (tip) { b.tip = tip; const tp = e.querySelector(".tip"); if (tp) tp.textContent = tip; }
    };
    set("pause", st.paused || st.idle ? "play" : "pause");
    set("shuffle", "shuffle", st.shuffle, st.shuffle ? "Losowo: włączone" : "Losowo: wyłączone");
    set("repeat", st.repeat === "one" ? "repeatone" : "repeat", st.repeat !== "off",
      { off: "Powtarzanie: wyłączone", all: "Powtarzanie: cała kolejka", one: "Powtarzanie: ten utwór" }[st.repeat]);
    set("sleep", "sleep", !!st.sleep, st.sleep ? "Wyłącznik: " + (st.sleep === "po tym" ? "po tym utworze" : "za " + st.sleep) : "Wyłącznik czasowy");
    const q = (st.queue || []).filter(x => x.qi > st.pos);
    const sig = q.map(x => x.qi + ":" + x.id).join();
    if (sig !== MUS.qsig || full) {
      MUS.qsig = sig;
      const keep = s.rows[s.r] === s.qrow ? s.qrow.i : 0;
      s.qrow.setItems(q.map(x => Object.assign({}, x, { type: "track", poster: x.thumb, sub: x.artist })), Math.min(keep, Math.max(0, q.length - 1)));
      s.qrow.el.querySelector(".rt").textContent = q.length ? `Następne · ${st.count - st.pos - 1}` : "Kolejka pusta";
      if (s.root) { s.hydrate(); if (s.rows[s.r] === s.qrow) s.focus(); }
    }
  };
  s.key = function (k) {
    const row = this.row();
    if (k === "play") return musicCtl("pause");
    if (row && row.key === "seek" && (k === "left" || k === "right")) return musicCtl("seek", k === "left" ? -10 : 10);
    if (k === "menu" && row === s.qrow && row.cur()) return musicMenu(row.cur());
    if (k === "pgup" || k === "pgdn") return musicCtl(k === "pgup" ? "prev" : "next");
    return Screen.prototype.key.call(this, k);
  };
  s.afterMount = () => s.update(true);
  s.restoreBg = () => { s.cid = null; s.update(); };
  return s;
}
function openNP() {
  const s = scr();
  if (s && s.np) return;
  const i = nav.stack.findIndex(x => x.np);
  if (i > 0) nav.stack.splice(i, 1);
  push(nowPlayingScreen());
}
// stan odtwarzacza: co 1 s gdy gra, co 5 s gdy nie
let pollN = 0;
async function musicPoll(force) {
  const s = scr();
  try {
    const st = await api("/api/music/state" + (s && s.np ? "?queue=60" : ""));
    const was = MUS.st.active;
    MUS.st = st;
    if (was !== st.active) { if (nav.offline) buildRail({ sections: [] }, true); else if (nav.navData) buildRail(nav.navData); if (!st.active && s && s.np) back(); }
    const cid = st.cur && st.cur.id;
    if (cid !== MUS.curId) { MUS.curId = cid; markPlaying(); }
    if (s && s.np && s.root) s.update();
    miniUpdate();
  } catch (e) { /* serwer chwilowo niedostępny */ }
}
setInterval(() => { pollN++; if (MUS.st.active || pollN % 5 === 0) musicPoll(); }, 1000);
function miniUpdate() {
  const m = $("#mini"), st = MUS.st, s = scr();
  const show = st.active && st.cur && !(s && s.np);
  m.classList.toggle("show", !!show);
  if (!show) return;
  const c = st.cur, dur = (c.duration || 0) / 1000;
  if (m.dataset.id !== c.id) {
    m.dataset.id = c.id;
    m.innerHTML = `<div class="mc" style="background-image:url('${img(c.thumb, 150, 150)}')"></div><div class="mt"><b>${esc(c.title)}</b><small>${esc(c.artist)}</small><div class="mp"><i></i></div></div><span class="mi"></span>`;
  }
  $(".mp i", m).style.width = (dur ? 100 * Math.min(1, st.time / dur) : 0) + "%";
  $(".mi", m).innerHTML = icon(st.paused ? "pause" : "eq");
}

// ---------- logowanie ----------
function loginScreen() {
  const s = new Screen({ rail: false });
  s.login = true;
  s.load = async () => { s.code = (await api("/api/pin", {})).code; };
  s.build = () => {
    const root = el("div", "center login", `<div class="plexmark">${PLEX_LOGO}</div><p>Na telefonie lub komputerze wejdź na</p><p class="big">plex.tv/link</p>
      <p>i wpisz kod:</p><div class="code">${esc(s.code)}</div><p class="dim">Czekam na potwierdzenie…</p>`);
    s.rows = [];
    clearInterval(s.poll);
    s.poll = setInterval(async () => {
      try {
        const r = await api("/api/pin");
        if (r.ok) { clearInterval(s.poll); nav.stack.length = 0; start(); }
        else if (r.expired) { s.code = (await api("/api/pin", {})).code; $(".code", root).textContent = s.code; }
      } catch (e) { $(".dim", root).textContent = e.message; }   // np. konto bez serwera albo serwer wyłączony
    }, 2500);
    return root;
  };
  return s;
}

// ---------- pobrane (offline) ----------
function dlMenu(e, s) {
  if (e.status === "done") {
    const items = [];
    if (e.offset) items.push({ label: "Wznów od " + hms(e.offset), act: () => play(e.id, e.offset, { local: true }) });
    items.push({ label: e.offset ? "Od początku" : "Odtwórz", act: () => play(e.id, 0, { local: true }) });
    if (!nav.offline && e.type === "episode" && e.show) items.push({ label: "Przejdź do serialu", act: () => push(showScreen(e.show)) });
    items.push({ label: "Usuń z pobranych", sub: gb(e.size), act: () => delDownload(e.id, s) });
    if (CECHY.serialeNaBiezaco && e.type === "episode" && s && s.data) {
      const on = !!s.data.auto;
      items.push({ label: "Seriale na bieżąco: " + (on ? "włączone" : "wyłączone"),
        sub: on ? "Kolejne 2 odcinki pobierają się same, obejrzane są usuwane" : "Włącz, żeby kolejne odcinki pobierały się same",
        act: async () => { await api("/api/download/auto", { on: !on }); toast(on ? "Seriale na bieżąco wyłączone" : "Seriale na bieżąco włączone"); refresh(s, true); } });
    }
    return openModal({ title: e.title + (e.epTitle ? " — " + e.epTitle : ""), items, i: 0 });
  }
  const items = [];
  if (e.status === "error") items.push({ label: "Spróbuj ponownie", act: () => startDownload(e.id, s) });
  items.push({ label: "Anuluj i usuń", act: () => delDownload(e.id, s) }, { label: "Zamknij" });
  openModal({ title: e.title + (e.epTitle ? " — " + e.epTitle : ""), text: dlLine(e), items, i: 0 });
}
function mdlMenu(c, s) {
  if (c.shuffleAll) return musicPlay({ kind: "mdl", id: "all", shuffle: true });
  const items = [
    { label: "Odtwórz", act: () => musicPlay({ kind: "mdl", id: c.cid }) },
    { label: "Losowo", act: () => musicPlay({ kind: "mdl", id: c.cid, shuffle: true }) }];
  if (!nav.offline) items.push({ label: c.kind === "artist" ? "Przejdź do wykonawcy" : c.kind === "album" ? "Przejdź do albumu" : "Przejdź do playlisty",
    act: () => push(c.kind === "artist" ? artistScreen(c.mid) : c.kind === "album" ? albumScreen(c.mid) : playlistScreen(c.mid)) });
  items.push({ label: "Usuń z pobranych", sub: gb(c.size || 0), act: async () => { await api("/api/mdl/delete", { kind: c.kind, id: c.mid }); toast("Usunięto z pobranych"); refresh(s, true); } });
  openModal({ title: c.title, text: c.have < c.total ? `Pobrano ${c.have} z ${c.total} utworów` : "", items, i: 0 });
}
function downloadsScreen(offline) {
  const s = new Screen({ mode: "hero", railKey: "downloads" });
  s.load = async () => { s.data = await api("/api/downloads"); };
  s.build = () => {
    const root = el("div");
    s.hero = el("div", "hero"); root.appendChild(s.hero);
    root.appendChild(el("div", "dlinfo", `${icon(offline ? "cloudoff" : "download")}<span>Pobrane · wolne ${gb(s.data.free)}${s.data.auto ? " · seriale na bieżąco" : ""}${offline ? " · tryb offline" : ""}</span>`));
    const sc = el("div", "scroller rows-hero"); root.appendChild(sc);
    const all = s.data.items;
    const active = all.filter(e => e.status !== "done");
    const movies = all.filter(e => e.status === "done" && e.type === "movie");
    const shows = {};
    all.filter(e => e.status === "done" && e.type === "episode").forEach(e => { (shows[e.showTitle || e.title] = shows[e.showTitle || e.title] || []).push(e); });
    s.rows = [];
    const add = r => { s.rows.push(r); sc.appendChild(r.build()); };
    if (active.length) add(new Row({ key: "active", title: "Pobieranie", items: active, cls: "wide", render: dlCard, onSelect: e => dlMenu(e, s) }));
    if (movies.length) add(new Row({ key: "movies", title: "Filmy", items: movies, render: posterCard, onSelect: e => dlMenu(e, s) }));
    for (const [t, eps] of Object.entries(shows)) {
      eps.sort((a, b) => (a.parentIndex - b.parentIndex) || (a.index - b.index));
      add(new Row({ key: "show" + t, title: t, items: eps, cls: "wide", render: epDlCard, onSelect: e => dlMenu(e, s) }));
    }
    const mu = s.data.music || { colls: [] };
    if (mu.colls.length) {
      const items = mu.colls.map(c => Object.assign({ type: "mdl", id: c.cid, sub: c.have < c.total ? `${c.have} z ${c.total} utw.` : (c.sub || `${c.total} utw.`) }, c));
      if (mu.tracks > 1) items.unshift({ type: "mdl", id: "all", title: "Cała pobrana muzyka", sub: `${mu.tracks} utw. · losowo`, poster: null, shuffleAll: true });
      add(new Row({ key: "music", title: "Muzyka" + (mu.queued ? ` · pobieranie, zostało ${mu.queued} utw. (${gb(mu.left)})` : ""), items, render: squareCard, onSelect: c => mdlMenu(c, s) }));
    }
    s.sig = all.map(e => e.id + e.status).join() + "|" + mu.colls.map(c => c.cid + c.have).join() + mu.queued;
    if (!s.rows.length) {
      backdrop(null, null, true);
      root.appendChild(el("div", "center", `<h2>Nic jeszcze nie pobrano</h2><p>Na stronie filmu lub odcinka wybierz przycisk ${icon("download")} „Pobierz na dysk”.</p><p class="dim">${!CECHY.pobieranieMuzyki ? "Pobrany film gra z dysku w pełnej jakości, także bez internetu." : `Muzykę pobierzesz przyciskiem ${icon("download")} na albumie, wykonawcy lub playliście. Wszystko trafia na kartę SD i działa bez internetu.`}</p>`));
    }
    return root;
  };
  s.onFocus = it => {
    if (!it) return;
    if (it.type === "mdl") { backdrop(null, null); s.hero.innerHTML = `<div class="hinfo"><h1 class="htitle">${esc(it.title)}</h1><div class="hmeta">${esc(it.sub || "")}</div></div>`; return; }
    backdrop(it.art, it.blur); s.hero.innerHTML = heroHTML(it);
  };
  s.restoreBg = () => { const it = s.cur(); it && it.type !== "mdl" && backdrop(it.art, it.blur, true); };
  s.key = function (k) {
    if (k === "play" && this.cur() && this.cur().type === "mdl") return musicPlay({ kind: "mdl", id: this.cur().id, shuffle: !!this.cur().shuffleAll });
    if (k === "play" && this.cur() && this.cur().status === "done") return play(this.cur().id, this.cur().offset || 0, { local: true });
    if (k === "menu" && this.cur()) return dlMenu(this.cur(), this);
    return Screen.prototype.key.call(this, k);
  };
  return s;
}
// postęp pobierania na żywo
setInterval(async () => {
  const s = scr();
  if (!s || s.railKey !== "downloads" || !s.root || nav.modal || document.hidden) return;
  if (!s.data || !(s.data.items.some(e => e.status === "queued" || e.status === "downloading") || (s.data.music && s.data.music.queued))) return;
  try {
    const d = await api("/api/downloads");
    if (scr() !== s) return;
    const mu = d.music || { colls: [] };
    if (d.items.map(e => e.id + e.status).join() + "|" + mu.colls.map(c => c.cid + c.have).join() + mu.queued !== s.sig) return refresh(s, true);
    for (const e of d.items) {
      const c = s.root.querySelector(`[data-dl="${e.id}"]`);
      if (!c) continue;
      c.querySelector(".prog i").style.width = (e.conv != null ? e.conv : e.size ? 100 * e.got / e.size : 0) + "%";
      c.querySelector(".s").textContent = dlLine(e);
    }
  } catch (e) { /* chwilowo */ }
}, 2000);
function offlineMode() {
  nav.offline = true;
  document.body.classList.remove("no-rail");
  buildRail({ sections: [] }, true);
  nav.stack.length = 0;
  push(downloadsScreen(true));
  toast("Brak połączenia z serwerem Plex — tryb offline", 6000);
}

// ---------- klawisze ----------
const KEYMAP = {
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  Enter: "ok", NumpadEnter: "ok", " ": "play", MediaPlayPause: "play",
  Escape: "back", Backspace: "back", BrowserBack: "back", GoBack: "back",
  c: "menu", C: "menu", ContextMenu: "menu", PageUp: "pgup", PageDown: "pgdn",
};
let lastKey = 0;
function handleKey(k) {
  if (nav.modal) return modalKey(k);
  const s = scr();
  if (k === "back") return back();
  if (nav.inRail) return railKey(k);
  if (!s) return;
  if (s.failed && (k === "ok" || k === "play")) return open(s);
  s.key(k);
}
document.addEventListener("keydown", e => {
  const s = scr();
  // fizyczna klawiatura na ekranie wyszukiwania
  if (s && s.typeChar && !nav.modal && !nav.inRail) {
    if (e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.altKey) { e.preventDefault(); return s.typeChar(e.key); }
    if (e.key === "Backspace" && s.q) { e.preventDefault(); return s.backspace(); }
  }
  let k = KEYMAP[e.key] || (e.keyCode === 166 ? "back" : null);
  if (!k) return;
  e.preventDefault();
  const t = performance.now();
  if (e.repeat && t - lastKey < 70) return;   // przytrzymany klawisz: nie zapychaj kolejki
  lastKey = t;
  handleKey(k);
}, true);

// ---------- pad (Gamepad API, gdy pad-pilot go nie przejmuje) ----------
const PAD = { 12: "up", 13: "down", 14: "left", 15: "right", 0: "ok", 1: "back", 2: "play", 3: "menu", 4: "pgup", 5: "pgdn" };
const pad = { blockUntil: 0, playing: false, held: {} };
setInterval(async () => {
  try {
    const p = (await api("/api/playing")).playing;
    if (p) { pad.blockUntil = Infinity; document.body.classList.remove("starting"); }
    else if (pad.playing || pad.blockUntil === Infinity) pad.blockUntil = Date.now() + 1500;
    if (pad.playing && !p) { const s = scr(); if (s && !s.failed && s.root) setTimeout(() => refresh(s, true), 800); }
    pad.playing = p;
  } catch (e) { /* serwer chwilowo niedostępny */ }
}, 1000);
function padLoop(t) {
  if (document.hasFocus()) {
    for (const gp of navigator.getGamepads()) {
      if (!gp) continue;
      const act = {};
      for (const [b, k] of Object.entries(PAD)) if (gp.buttons[b] && gp.buttons[b].pressed) act[k] = true;
      const [ax, ay] = [gp.axes[0] || 0, gp.axes[1] || 0];
      if (ax < -0.6) act.left = true; if (ax > 0.6) act.right = true;
      if (ay < -0.6) act.up = true; if (ay > 0.6) act.down = true;
      const blocked = Date.now() < pad.blockUntil;
      for (const k of new Set(Object.values(PAD))) {
        const id = gp.index + k;
        if (act[k] && blocked) { pad.held[id] = { next: Infinity }; continue; }
        if (act[k]) {
          const h = pad.held[id];
          if (!h) { handleKey(k); pad.held[id] = { next: t + 380 }; }
          else if (t >= h.next && ["up", "down", "left", "right"].includes(k)) { handleKey(k); h.next = t + 110; }
        } else delete pad.held[id];
      }
    }
  }
  requestAnimationFrame(padLoop);
}
requestAnimationFrame(padLoop);

// po powrocie z odtwarzania (mpv zamknięte) zdejmij ekran ładowania
window.addEventListener("blur", () => { document.body.classList.remove("starting"); });
history.pushState(null, "", location.href);
window.addEventListener("popstate", () => { history.pushState(null, "", location.href); back(); });

// ---------- start ----------
async function start() {
  try {
    const st = await api("/api/status");
    if (!st.authed) { document.body.classList.add("no-rail"); return push(loginScreen()); }
    if (!st.online) return offlineMode();
    nav.offline = false;
    document.body.classList.remove("no-rail");
    buildRail(await api("/api/nav"));
    push(homeScreen());
  } catch (e) { view.innerHTML = `<div class="center"><h2>Brak połączenia</h2><p>${esc(e.message)}</p></div>`; setTimeout(start, 5000); }
}
start();
