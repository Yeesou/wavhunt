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
const LIKES = "__likes", MANUAL = "__manual";
const offPl = t => !!t.manual && !t.playlists.length;  // ajouté à la main, dans aucune playlist : tag « hors playlists »
const store = {
  get(k, d) { try { const v = localStorage.getItem("hq:" + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("hq:" + k, JSON.stringify(v)); } catch {} },
};
const S = Object.assign({sort: {key: "status", dir: 1}, lsort: {key: "liked", dir: -1}, statuses: [], playlist: null,
  todoPl: "", q: "", hideIgnored: true, hideRemoved: true, onlyNew: false, tab: "tracks"}, store.get("state", {}));
S.q = "";
if (!["tracks", "likes", "buy", "none", "inbox", "orphans", "log", "settings"].includes(S.tab)) S.tab = "tracks";
const persist = () => store.set("state", {sort: S.sort, lsort: S.lsort, statuses: S.statuses, playlist: S.playlist,
  todoPl: S.todoPl, hideIgnored: S.hideIgnored, hideRemoved: S.hideRemoved, tab: S.tab});

let LIB = null, BYID = new Map(), OPEN = null, INBOX = null, poll = null;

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
const thumb = t => t.cover_path ? media(t.cover_path) : (t.artwork_url || "").replace(/-t\d+x\d+\./, "-large.");
const bigCover = t => t.cover_path ? media(t.cover_path) : (t.artwork_url || "");
const fmtDur = s => { if (!s || !isFinite(s)) return "0:00"; s = Math.floor(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const fmtDate = d => d ? new Date(d).toLocaleDateString("fr-FR", {day: "2-digit", month: "short", year: "2-digit"}) : "—";
const fmtSize = b => b ? (b / 1048576).toFixed(b > 1e8 ? 0 : 1) + " Mo" : "";
const fmtNum = n => n == null ? "—" : n.toLocaleString("fr-FR");
const host = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
const norm = s => (s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const plTitle = slug => (LIB.playlists.find(p => p.slug === slug) || {}).title || slug;
const isNew = t => (LIB.last_sync?.added_ids || []).includes(t.id);
const ext = u => `target="_blank" rel="noopener" href="${esc(u)}"`;
const svcName = (t, url) => (t.stores || []).find(s => s.url === url)?.name || host(url);
const stPill = t => `<span class="st ${STATUS[t.status].cls}"><i class="led"></i>${STATUS[t.status].label}</span>`;
const matchQ = (t, q) => !q || norm(q).split(/\s+/).every(w => norm([t.name, t.artist, t.title, t.uploader, t.genre, t.label, t.notes, t.tags].join(" ")).includes(w));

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
const KIND_LABEL = {gate: "DL contre support", store: "achat WAV/AIFF", store_lossy: "achat mp3/aac", stream: "streaming"};
function storeLinks(t) {
  const list = (t.stores || []).filter(s => s.url !== t.acquire_url || (t.stores || []).length > 1);
  return list.length ? `<div class="stores">${list.map(s => `<a class="store k-${s.kind}" ${ext(s.url)}>${esc(s.name)}<small>${KIND_LABEL[s.kind] || ""}</small></a>`).join("")}</div>` : "";
}
function toast(msg, err = false) {
  const d = document.createElement("div");
  d.textContent = msg;
  if (err) d.className = "err";
  $("#toast").appendChild(d);
  setTimeout(() => d.remove(), err ? 7000 : 4200);
}
function empty(iconName, text) { return `<div class="empty">${ic(iconName)}${text}</div>`; }
