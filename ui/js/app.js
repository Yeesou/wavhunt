/* Wavhunt : navigation, actions, synchro, événements globaux et démarrage */
"use strict";

/* ── navigation entre vues ──────────────────────────────── */
function renderView() {
  $$(".view").forEach(el => el.hidden = el.id !== "tab-" + S.tab);
  markNav();
  if (S.tab === "inbox") renderInbox();
  if (S.tab === "orphans") renderOrphans(true);
  if (S.tab === "likes") renderLikes();
  if (S.tab === "log") refreshLog();
  if (S.tab === "settings") renderSettings();
  renderTodo();
  $("#q").placeholder = S.tab === "likes" ? "Rechercher dans tes likes…" : ["buy", "none"].includes(S.tab) ? "Rechercher dans la liste…" : "Rechercher un son, un artiste, un label…";
}
function go(tab, playlist) {
  S.tab = tab;
  if (playlist !== undefined) S.playlist = playlist;
  persist();
  closeSide();
  renderTracksHead(); renderRows(); renderView();
  window.scrollTo({top: 0});
}
function renderAll() {
  renderSide(); renderNotice(); renderTracksHead(); renderRows(); renderOrphans(); renderView();
  if (OPEN) renderDrawer(OPEN);
}
const openSide = () => { $("#side").classList.add("open"); $("#scrim").classList.add("on"); };
const closeSide = () => { $("#side").classList.remove("open"); $("#scrim").classList.remove("on"); };

/* ── actions ────────────────────────────────────────────── */
async function load() {
  LIB = await api("/api/library");
  BYID = new Map(LIB.tracks.map(t => [t.id, t]));
  applyTheme(LIB.config.ui_accent, LIB.config.ui_density);  // le réglage enregistré prime (appli et navigateur)
  renderAll();
  if (LIB.sync?.running) startPolling();
}
async function update(id, patch, msg) {
  try { await api("/api/track", {id, ...patch}); Object.assign(BYID.get(id), patch); renderSide(); renderTracksHead(); renderRows(); renderTodo(); if (msg) toast(msg); }
  catch (e) { toast(e.message, true); }
}
async function act(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(typeof okMsg === "function" ? okMsg(r) : okMsg); }
  catch (e) { toast(e.message, true); }
  INBOX = null;  // succès ou erreur : on recharge pour afficher l'état réel
  try { await load(); } catch {}
}
const confirmLq = lq => !lq || confirm("Ce fichier est en basse qualité (rip / mp3 < 256k). L'importer quand même dans ton dossier de sons ?");
const importMsg = r => "Importé → " + r.dest.split(/[\\/]/).pop();
async function playlistAction(body) {
  try {
    const r = await api("/api/playlists", {...body, download: $("#optDl").checked});
    toast(r.message + " · synchro en cours…");
    if (body.remove && S.playlist === body.slug) { S.playlist = null; persist(); }
    $("#plAdd").hidden = true; $("#plUrl").value = "";
    startPolling();
  } catch (e) { toast(e.message, true); }
}
async function refreshLog() {
  const s = await api("/api/status").catch(() => null);
  if (s) $("#log").textContent = s.log.join("\n") || "—";
  return s;
}
function setSyncing(on) {
  const b = $("#btnSync");
  b.disabled = on; b.classList.toggle("busy", on);
  $(".lbl", b).textContent = on ? "Synchro…" : "Synchroniser";
  if (!on) $("#syncLine").textContent = "";
}
function startPolling() {
  setSyncing(true);
  clearInterval(poll);
  poll = setInterval(async () => {
    const s = await refreshLog();
    if (!s) return;
    $("#syncLine").textContent = (s.log[s.log.length - 1] || "").replace(/^\[[\d:]+\]\s*/, "");
    if (!s.running) {
      clearInterval(poll); setSyncing(false); INBOX = null; await load();
      if (s.error) toast("Erreur de synchro : " + s.error, true);
      else if (s.summary) { const m = s.summary; toast(`Synchro OK · ${m.local}/${m.total} en local · ${m.added_ids.length} nouveau(x) · ${m.downloaded_ids.length} téléchargé(s)`); }
    }
  }, 1000);
}

/* ── événements ─────────────────────────────────────────── */
document.addEventListener("click", async e => {
  const el = e.target.closest("[data-pl-remove],#plNew,#plCancel,#menuBtn,#scrim,[data-status],[data-nav],[data-sort],[data-lsort],[data-tab],[data-play],[data-prev],[data-reveal],[data-link],[data-alt-link],[data-alt-main],[data-alt-remove],[data-want],[data-ignore],[data-copy],[data-import],[data-import-row],[data-det-import],[data-det-skip],[data-open],[data-close],[data-unlink],[data-find],[data-sc-orph],[data-sc-dl],[data-ign-file],[data-unign-file],[data-forget],#rows tr[data-id],#likesRows tr[data-id],#buyList tr[data-id],#noneList tr[data-id]");
  if (!el) return;
  const link = e.target.closest("a[href]");
  if (link && !link.hasAttribute("data-open") && !link.hasAttribute("data-reveal") && !link.hasAttribute("data-tab")) return;
  e.preventDefault();
  const d = el.dataset;
  if ("plRemove" in d) {
    e.stopPropagation();
    if (confirm(`Ne plus suivre « ${d.title} » ?\n\nAucun fichier n'est supprimé. Les sons qui ne sont dans aucune autre playlist passent en « retirés » (ou dans les likes à trier si tu les as likés).`)) playlistAction({remove: d.plRemove, slug: d.slug});
  } else if (el.id === "plNew") { $("#plAdd").hidden = false; $("#plUrl").focus();
  } else if (el.id === "plCancel") { $("#plAdd").hidden = true; $("#plUrl").value = "";
  } else if (el.id === "menuBtn") { openSide();
  } else if (el.id === "scrim") { closeSide();
  } else if ("status" in d) {
    S.statuses = !d.status ? [] : S.statuses.includes(d.status) ? S.statuses.filter(x => x !== d.status) : [...S.statuses, d.status];
    persist(); renderTracksHead(); renderRows();
  } else if ("nav" in d) { go("tracks", d.nav === "all" ? null : d.nav);
  } else if ("tab" in d) { go(d.tab);
  } else if ("sort" in d) {
    S.sort = S.sort.key === d.sort ? {key: d.sort, dir: -S.sort.dir} : {key: d.sort, dir: 1}; persist(); renderRows();
  } else if ("lsort" in d) {
    S.lsort = S.lsort.key === d.lsort ? {key: d.lsort, dir: -S.lsort.dir} : {key: d.lsort, dir: d.lsort === "liked" ? -1 : 1}; persist(); renderLikes();
  } else if ("play" in d) {
    const t = BYID.get(+d.play);
    if (PLAYING?.id === t.id && audio.src) audio.paused ? audio.play() : audio.pause(); else playTrack(t);
  } else if ("prev" in d) { play(d.prev, d.prev.split(/[\\/]/).pop(), "aperçu", "");
  } else if ("reveal" in d) { api("/api/reveal", {path: d.reveal}).catch(err => toast(err.message, true));
  } else if ("link" in d) { act(() => api("/api/link", {id: +d.id, path: d.link}), "Fichier lié");
  } else if ("altLink" in d) { act(() => api("/api/link", {id: +d.id, path: d.altLink, alt: true}), "Rattaché comme autre version");
  } else if ("altMain" in d) { act(() => api("/api/link", {id: +d.id, make_main: d.altMain}), "Version principale changée");
  } else if ("altRemove" in d) { act(() => api("/api/link", {id: +d.id, alt_remove: d.altRemove}), "Version retirée (fichier conservé)");
  } else if ("want" in d) { setWanted(+d.want, true);
  } else if ("ignore" in d) {
    const t = BYID.get(+d.ignore);
    update(t.id, {ignored: !t.ignored}, t.ignored ? `« ${t.title} » n'est plus ignoré` : `« ${t.title} » ignoré (décoche « cacher les ignorés » pour le revoir)`);
  } else if ("copy" in d) { copyTodo(d.copy);
  } else if ("import" in d) {
    if (confirmLq(d.lq)) act(() => api("/api/import", {id: +d.id, path: d.import, member: d.member || null}), importMsg);
  } else if ("importRow" in d) {
    const tr = el.closest("tr"), id = +$("[data-tpick]", tr).dataset.id;
    if (!id) return toast("Choisis d'abord le son correspondant", true);
    if (confirmLq(d.lq)) act(() => api("/api/import", {id, path: tr.dataset.file, member: tr.dataset.member || null}), importMsg);
  } else if ("detImport" in d) {
    const f = DETECTED.get(d.detImport);
    if (f && confirmLq(d.lq)) { DETECTED.delete(d.detImport); renderDetect(); act(() => api("/api/import", {id: f.suggestions[0].id, path: f.path, member: f.member || null}), importMsg); }
  } else if ("detSkip" in d) { DETECTED.delete(d.detSkip); renderDetect();
  } else if ("unlink" in d) {
    if (confirm("Délier ce fichier ? Il n'est pas supprimé, et ne sera plus associé automatiquement à ce son.")) act(() => api("/api/link", {id: +d.unlink, path: null}), "Fichier délié");
  } else if ("find" in d) { loadCandidates(+d.find);
  } else if ("scOrph" in d) { const f = LIB.orphans[+d.scOrph]; if (f) openScFind(f, "link");
  } else if ("scDl" in d) { const f = INBOX?.files.find(x => tpKey(x) === d.scDl); if (f) openScFind(f, "import");
  } else if ("ignFile" in d || "unignFile" in d) {
    const ignored = "ignFile" in d;
    try {
      const r = await api("/api/ignore-file", {key: ignored ? d.ignFile : d.unignFile, ignored});
      LIB.ignored_files = r.ignored_files;
      renderOrphans();
      toast(ignored ? "Fichier ignoré : il est dans « Fichiers ignorés », en bas de la page" : "Fichier remis dans la liste");
    } catch (err) { toast(err.message, true); }
  } else if ("forget" in d) {
    const t = BYID.get(+d.forget);
    if (t && confirm(`Retirer « ${t.title} » de ta liste ?\n\nLe fichier reste dans ton dossier de sons (il repasse dans « Fichiers non liés »).`)) {
      closeDrawer(); act(() => api("/api/track", {id: t.id, forget: true}), "Retiré de ta liste (fichier conservé)");
    }
  } else if ("open" in d) { go("tracks"); renderDrawer(+d.open);
  } else if ("close" in d) { closeDrawer();
  } else if (el.matches("tr[data-id]")) { renderDrawer(+el.dataset.id); }
});

document.addEventListener("submit", e => {
  if (e.target.id !== "plAdd") return;
  e.preventDefault();
  const url = $("#plUrl").value.trim();
  if (url) playlistAction({add: url});
});
document.addEventListener("keydown", e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if (e.key === "Escape") { if (OPEN) closeDrawer(); closeSide(); }
  if (e.key === "/" && !typing) { e.preventDefault(); $("#q").focus(); }
  if (e.key === " " && !typing && !/BUTTON|A/.test(document.activeElement?.tagName) && !$("#player").hidden) { e.preventDefault(); audio.paused ? audio.play() : audio.pause(); }
  if (e.key.toLowerCase() === "m" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) toggleMute();
  if (e.key === "Enter" && !typing && (e.target.matches?.("tr[data-id]") || e.target.matches?.(".pl-item"))) e.target.click();
});

let qTimer;
$("#q").addEventListener("input", e => {
  clearTimeout(qTimer);
  qTimer = setTimeout(() => { S.q = e.target.value.trim(); renderTracksHead(); renderRows(); renderTodo(); if (S.tab === "likes") renderLikes(); }, 120);
});
document.addEventListener("change", e => {
  if (e.target.matches("[data-hide-ign], #hideIgnored")) setHideIgnored(e.target.checked);
  if (e.target.matches(".todo-pl")) { S.todoPl = e.target.value; persist(); $$(".todo-pl").forEach(s => s.value = S.todoPl); renderTodo(); }
});
for (const k of ["hideRemoved", "onlyNew"]) {
  $("#" + k).checked = S[k];
  $("#" + k).addEventListener("change", e => { S[k] = e.target.checked; persist(); renderSide(); renderTracksHead(); renderRows(); });
}
$("#hideIgnored").checked = S.hideIgnored;
$("#likesFree").addEventListener("change", renderLikes);
$("#inboxLq").checked = store.get("inboxLq", false);
$("#inboxLq").addEventListener("change", e => { store.set("inboxLq", e.target.checked); renderInbox(); });
$("#btnInbox").addEventListener("click", () => renderInbox(true));
$("#btnSync").addEventListener("click", async () => {
  try { await api("/api/sync", {download: $("#optDl").checked}); startPolling(); } catch (e) { toast(e.message, true); }
});
$("#btnXml").addEventListener("click", () => api("/api/rekordbox", {}).then(r => toast("rekordbox.xml généré : " + r.path)).catch(e => toast(e.message, true)));
$("#btnCopy").addEventListener("click", async () => {
  const miss = sortBy(visible(), SORTS, S.sort).filter(t => t.status !== "local");
  const txt = miss.map(t => `${t.artist} - ${t.title}\t${STATUS[t.status].label}\t${t.acquire_url || t.url}`).join("\n");
  try { await navigator.clipboard.writeText(txt); toast(`${miss.length} son(s) manquant(s) copiés`); } catch { toast("Copie impossible", true); }
});
setInterval(checkNew, 4000);
document.addEventListener("visibilitychange", checkNew);
addEventListener("focus", checkNew);

load().catch(e => { $("#sub").textContent = "Erreur : " + e.message; });
api("/api/inbox").then(r => {
  INBOX = r; SINCE = r.now;
  const n = r.files.filter(f => f.suggestions.length && ($("#inboxLq").checked || !f.file?.lq)).length;
  $("#nInbox").textContent = n || "";
  $("#nInbox").classList.toggle("hot", n > 0);
}).catch(() => {});
