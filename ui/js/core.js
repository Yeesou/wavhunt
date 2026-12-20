/* Wavhunt : outils communs, état de l'interface et appel de l'API locale.
   Les fichiers js/ sont des scripts classiques chargés dans l'ordre par index.html (defer) :
   ils partagent la même portée globale, et le démarrage se fait à la fin de app.js. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const ic = (name, cls = "") => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const STATUS = {
  local:       {label: "En local",          cls: "s-local"},
  sc_download: {label: "DL SoundCloud",     cls: "s-sc"},
  free_gate:   {label: "Free DL (support)", cls: "s-gate"},
  buy:         {label: "À acheter",         cls: "s-buy"},
  none:        {label: "Aucun DL",          cls: "s-none"},
};
const ORDER = Object.keys(STATUS);
const LIKES = "__likes", MANUAL = "__manual", HORS_SC = "__hsc";
const offPl = t => !!t.manual && !t.playlists.length;  // ajouté à la main, dans aucune playlist : tag « hors playlists »
const store = {
  get(k, d) { try { const v = localStorage.getItem("hq:" + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("hq:" + k, JSON.stringify(v)); } catch {} },
};
const S = Object.assign({sort: {key: "status", dir: 1}, lsort: {key: "liked", dir: -1}, statuses: [], playlist: null,
  todoPl: "", q: "", hideIgnored: true, hideRemoved: true, onlyNew: false, onlyCheck: false, tab: "tracks"}, store.get("state", {}));
S.q = "";
if (!["tracks", "likes", "buy", "none", "inbox", "orphans", "dups", "log", "settings"].includes(S.tab)) S.tab = "tracks";
const persist = () => store.set("state", {sort: S.sort, lsort: S.lsort, statuses: S.statuses, playlist: S.playlist,
  todoPl: S.todoPl, hideIgnored: S.hideIgnored, hideRemoved: S.hideRemoved, onlyCheck: S.onlyCheck, tab: S.tab});

let LIB = null, BYID = new Map(), OPEN = null, INBOX = null, poll = null;
let OPEN_V = null;  // fichier de la version ouverte dans la fiche (null : la version principale)

async function api(path, body) {
  const opt = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json", "X-HQ": "1"}, body: JSON.stringify(body)};
  let r;
  try { r = await fetch(path, opt); }
  catch { throw new Error("L'application n'a pas répondu : regarde le Journal, l'action a peut-être été faite en partie."); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

/* ── helpers ─────────────────────────────────────────────── */
const media = p => "/media?path=" + encodeURIComponent(p);
const remoteCover = (t, big = false) => big ? (t.artwork_url || "") : (t.artwork_url || "").replace(/-t\d+x\d+\./, "-large.");
const thumb = t => t.cover_path ? media(t.cover_path) : remoteCover(t);
const bigCover = t => t.cover_path ? media(t.cover_path) : remoteCover(t, true);
const BLANK_IMG = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
/* src d'une cover, avec l'artwork SoundCloud en secours si le fichier local a disparu */
const coverSrc = (t, big = false) => {
  const local = t.cover_path ? media(t.cover_path) : "", remote = remoteCover(t, big);
  return `src="${esc(local || remote || BLANK_IMG)}"${local && remote ? ` data-cover-fallback="${esc(remote)}"` : ""}`;
};
/* une image qui ne charge pas (cover supprimée, dossier changé…) : artwork SoundCloud, puis pixel transparent */
addEventListener("error", e => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  const fallback = img.dataset.coverFallback;
  if (fallback) { delete img.dataset.coverFallback; img.src = fallback; return; }
  if (img.getAttribute("src") !== BLANK_IMG) img.src = BLANK_IMG;
}, true);
const fmtDur = s => { if (!s || !isFinite(s)) return "0:00"; s = Math.floor(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const fmtDate = d => d ? new Date(d).toLocaleDateString("fr-FR", {day: "2-digit", month: "short", year: "2-digit"}) : "—";
const fmtSize = b => b ? (b / 1048576).toFixed(b > 1e8 ? 0 : 1) + " Mo" : "";
const fmtNum = n => n == null ? "—" : n.toLocaleString("fr-FR");
const host = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
const norm = s => (s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const plTitle = slug => (LIB.playlists.find(p => p.slug === slug) || {}).title || slug;
const isNew = t => (LIB.last_sync?.added_ids || []).includes(t.id);
const ext = u => `target="_blank" rel="noopener" href="${esc(u)}"`;
/* bouton ↗ d'une ligne : « Ouvrir sur SoundCloud » (ou `sc`), « Ouvrir la page d'origine » ; rien sans lien.
   t.page_url : la page du son, donnée par l'API (SoundCloud, ou lien d'origine d'un son hors SoundCloud) */
const pageLink = (t, sc = "Ouvrir sur SoundCloud") => {
  const u = t.page_url, label = t.hors_sc ? `Ouvrir la page d'origine (${host(u)})` : sc;
  return u ? `<a class="btn-icon" ${ext(u)} aria-label="${esc(label)}" title="${esc(label)}">${ic("ext")}</a>` : "";
};
const svcName = (t, url) => (t.stores || []).find(s => s.url === url)?.name || host(url);
const stPill = t => `<span class="st ${STATUS[t.status].cls}"><i class="led"></i>${STATUS[t.status].label}</span>`;
/* recherche dans un son ; avec une version (liste des sons) : son nom affiché et son mix à la place du titre (pas
   l'« Original Mix » par défaut, absent du nom du fichier et affiché nulle part), sa tonalité */
const matchQ = (t, q, v = null) => !q || norm(q).split(/\s+/).every(w => norm([t.name, t.artist, v ? `${v.name} ${v.mix_default ? "" : v.mix || ""}` : t.title, t.uploader, t.genre, t.label, t.notes, t.tags, keyWords(v || t)].join(" ")).includes(w));

/* ── tonalité (Camelot 1A-12A mineures, 1B-12B majeures ; même ordre que wavhunt/keydetect.py) ── */
const CAMELOT = [...Array(24)].map((_, i) => `${i % 12 + 1}${i < 12 ? "A" : "B"}`);
const KEY_CLASSIC = ["Abm", "Ebm", "Bbm", "Fm", "Cm", "Gm", "Dm", "Am", "Em", "Bm", "F#m", "C#m", "B", "F#", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E"];
const KEY_UNSURE = 0.4;  // en dessous : souvent faux (vérifié contre rekordbox sur une vraie bibliothèque)
const keyClassic = c => KEY_CLASSIC[CAMELOT.indexOf(c)] || "";
const keyOpen = c => `${(parseInt(c) + 4) % 12 + 1}${c.endsWith("A") ? "m" : "d"}`;
const fmtKey = (c, n = LIB?.config?.key_notation) => !c ? "" : n === "classic" ? keyClassic(c) : n === "openkey" ? keyOpen(c) : c;
const keyAll = c => c ? `${keyClassic(c)} · ${c} · ${keyOpen(c)}` : "";
const keyWords = t => t.key?.camelot ? `${t.key.camelot} ${keyClassic(t.key.camelot)}` : "";
const keyUnsure = k => !!k && k.src === "auto" && k.conf != null && k.conf < KEY_UNSURE;
// à vérifier à l'oreille : tonalité incertaine, ou kick pas assez régulier (rekordbox garde sa grille)
const needsCheck = t => !!t.local_path && !t.triage && !t.removed && (keyUnsure(t.key) || (!!t.grid && !t.grid.sure));
/* formatage BPM : une seule définition, dans grid-model.js (disponible seul dans node et dans la page) */
const fmtBpm = b => GridModel.fmtBpm(b);
/* BPM de la version `v` du son `t` (une ligne de la liste, son fichier est là) : un clic ouvre l'éditeur de grille, qui
   ne cale encore que le fichier principal (le BPM d'une autre version est seulement affiché) */
function bpmCell(t, v) {
  const g = v.grid, err = v.grid_error, edit = v.main;
  if (!g) {
    const waiting = !err && LIB.keys?.enabled && !LIB.keys.unavailable;
    if (err) return edit ? `<button class="bpm-btn faint" data-grid="${t.id}" title="${esc(err)} · clique pour caler la grille à la main">—</button>`
      : `<span class="faint" title="${esc(err)}">—</span>`;
    return `<span class="faint" title="${esc(waiting ? "Analyse en attente" : "")}">${waiting ? "…" : "—"}</span>`;
  }
  const tip = g.src === "manual" ? `${fmtBpm(g.bpm)} BPM · grille calée à la main`
    : g.src === "rekordbox" ? `${fmtBpm(g.bpm)} BPM · grille reprise de rekordbox${g.markers > 1 ? ` (${g.markers} marqueurs)` : ""}`
    : g.sure ? `${fmtBpm(g.bpm)} BPM · premier temps à ${(g.inizio * 1000).toFixed(0)} ms · grille calée sur le kick`
    : `${fmtBpm(g.bpm)} BPM · kick pas assez régulier : grille laissée à rekordbox`;
  const cls = `num${g.sure ? "" : " faint"}${g.src === "manual" || g.src === "rekordbox" ? " man" : ""}`;
  return edit ? `<button class="bpm-btn ${cls}" data-grid="${t.id}" title="${esc(tip)} · clique pour vérifier ou caler la grille">${fmtBpm(g.bpm)}${g.sure ? "" : "?"}</button>`
    : `<span class="bpm-val ${cls}" title="${esc(tip)}">${fmtBpm(g.bpm)}${g.sure ? "" : "?"}</span>`;
}
/* tonalité `k` d'un fichier qui est là (une version d'un son) ; sans tonalité : « … » si l'analyse est en attente */
function keyBadge(k, big = false) {
  if (!k || !k.camelot) {
    const waiting = !k && LIB.keys?.enabled && !LIB.keys.unavailable;
    return `<span class="faint" title="${esc(k?.error || (waiting ? "Analyse en attente" : ""))}">${waiting ? "…" : "—"}</span>`;
  }
  const unsure = keyUnsure(k);
  const tip = k.src === "manual" ? `Corrigée à la main${k.auto && k.auto !== k.camelot ? ` (analyse : ${fmtKey(k.auto)})` : ""}`
    : `${keyAll(k.camelot)} · confiance ${Math.round(k.conf * 100)} %${unsure ? ` : incertaine, vérifie à l'oreille (2e choix ${fmtKey(k.second)})` : ""}`;
  return `<span class="key${big ? " big" : ""}${unsure ? " unsure" : ""}${k.src === "manual" ? " manual" : ""}" style="--kh:${(parseInt(k.camelot) - 1) * 30}" title="${esc(tip)}"><i></i>${esc(fmtKey(k.camelot))}${unsure ? "?" : ""}</span>`;
}

function fileBadge(f) {
  if (!f || !f.ext) return '<span class="faint">—</span>';
  const name = (f.real_format || f.ext).toUpperCase() + (f.real_format ? "*" : "");
  let spec = "";
  if (f.lossless && f.bits) spec = `${f.bits}/${String(+(f.sample_rate / 1000).toFixed(1))}`;
  else if (f.kbps) spec = `${f.kbps}${f.kbps_estimated ? "~" : ""}k`;
  const cls = f.lq ? "q-lq" : f.lossless ? "q-hq" : "";
  const tip = f.rip ? ` title="Rip du stream SoundCloud (AAC déguisé en .${esc(f.ext)})"` : f.real_format ? ` title="AAC déguisé en .${esc(f.ext)}"` : f.kbps_estimated ? ' title="débit estimé"' : "";
  return `<span class="q ${cls}"${tip}>${esc(name)}${spec ? ` <b>${esc(spec)}</b>` : ""}${f.lq ? " · LQ" : ""}</span>`;
}
function actionLink(t) {
  if (t.status === "local") return "";
  if (t.status === "sc_download") return `<a class="act" ${ext(t.url)}>bouton Download ${ic("ext", "sm")}</a>`;
  if (t.status === "free_gate" && t.link_alive === false) return `<a class="act bad" ${ext(t.acquire_url)}>gate hors ligne ?</a>`;
  if (t.status === "none" && t.acquire_note) return `<span class="act">streaming seulement</span>`;
  if (t.acquire_url) return `<a class="act" ${ext(t.acquire_url)}>${esc(svcName(t, t.acquire_url))} ${ic("ext", "sm")}</a>`;
  return "";
}
const KIND_LABEL = {direct: "DL direct", gate: "DL contre support", store: "achat WAV/AIFF", store_lossy: "achat mp3/aac", stream: "streaming"};
function storeLinks(t) {
  const list = (t.stores || []).filter(s => s.url !== t.acquire_url || (t.stores || []).length > 1);
  return list.length ? `<div class="stores">${list.map(s => `<a class="store k-${s.kind}" ${ext(s.url)}>${esc(s.name)}<small>${KIND_LABEL[s.kind] || ""}${s.price ? ` · ${esc(s.price.text)}${s.price.what === "album" ? " l'album" : ""}` : ""}</small></a>`).join("")}</div>` : "";
}
/* prix lus sur la boutique (Bandcamp, Hardstyle.com, Hardtunes, iTunes ; pas Beatport, qui bloque) */
const mainStore = t => (t.stores || []).find(s => s.url === t.acquire_url);
const priceTag = p => !p ? "" : `<span class="price" title="${p.from ? "prix minimum demandé, tu peux payer plus" : "prix affiché par la boutique"}">${esc(p.text)}${p.what === "album" ? "<small> l'album</small>" : p.what === "sortie" ? "<small> la sortie</small>" : ""}</span>`;
function priceTotal(list) {  // un album partagé par plusieurs sons n'est compté qu'une fois
  const seen = new Map();
  for (const t of list) { const s = mainStore(t); if (s?.price && !s.price.free) seen.set(s.url, s.price); }
  const byCur = {};
  for (const p of seen.values()) byCur[p.currency || "?"] = (byCur[p.currency || "?"] || 0) + p.amount;
  const txt = Object.entries(byCur).map(([c, a]) => `${a.toFixed(2).replace(".", ",")} ${({EUR: "€", USD: "$", GBP: "£"})[c] || c}`).join(" + ");
  return {txt, items: seen.size, known: list.filter(t => mainStore(t)?.price).length};
}
function toast(msg, err = false, ms = 0) {
  const d = document.createElement("div");
  d.textContent = msg;
  if (err) d.className = "err";
  $("#toast").appendChild(d);
  setTimeout(() => d.remove(), ms || (err ? 7000 : 4200));
}
function empty(iconName, text) { return `<div class="empty">${ic(iconName)}${text}</div>`; }
