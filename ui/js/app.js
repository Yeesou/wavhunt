/* Wavhunt : navigation, actions, synchro, événements globaux et démarrage */
"use strict";

/* ── navigation entre vues ──────────────────────────────── */
function renderView() {
  $$(".view").forEach(el => el.hidden = el.id !== "tab-" + S.tab);
  markNav();
  if (S.tab === "inbox") renderInbox();
  if (S.tab === "orphans") renderOrphans(true);
  if (S.tab === "dups") renderDups(true);  // recalculé à chaque affichage : une liaison ailleurs a pu tout changer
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
const NOTICED = new Set();
async function load() {
  LIB = await api("/api/library");
  for (const n of LIB.notices || []) if (!NOTICED.has(n)) { NOTICED.add(n); toast(n, true, 20000); }
  BYID = new Map(LIB.tracks.map(t => [t.id, t]));
  applyTheme(LIB.config.ui_accent, LIB.config.ui_density);  // le réglage enregistré prime (appli et navigateur)
  renderAll();
  if (S.tab !== "dups") scheduleDupCount();  // compteur de la barre latérale, en tâche de fond
  if (LIB.sync?.running) startPolling();
  else if (LIB.keys?.running) watchKeys();
}
/* analyse de tonalité en tâche de fond : progression dans la barre du haut, résultats affichés au fil de l'eau */
let keysPoll = null;
function watchKeys() {
  if (keysPoll) return;
  let ticks = 0;
  keysPoll = setInterval(async () => {
    const s = await api("/api/status").catch(() => null);
    if (!s) return;
    const k = s.keys || {};
    if (!s.running) $("#syncLine").textContent = k.running ? `Tonalités et BPM : ${k.done}/${k.total}` : "";
    if (k.running) renderRb({...LIB.keys, ...k});
    if (!k.running || s.running) { clearInterval(keysPoll); keysPoll = null; if (!s.running) await load(); return; }
    if (++ticks % 5 === 0) await load();  // toutes les 15 s : les tonalités déjà trouvées apparaissent
  }, 3000);
}

/* ── bloc rekordbox (barre latérale) : analyse, tags, export, marche à suivre ── */
function renderRb(k = LIB?.keys) {
  const box = $("#rbStatus");
  if (!box || !k) return;
  const check = LIB.tracks.filter(needsCheck).length;
  let html;
  if (k.unavailable) html = `<div class="rb-line off" title="${esc(k.unavailable)}"><i class="dot"></i><span class="grow">Analyse indisponible</span></div>`;
  else if (!k.enabled) html = '<div class="rb-line off" title="Paramètres › rekordbox"><i class="dot"></i><span class="grow">Analyse désactivée</span></div>';
  else if (k.running) {
    const pct = k.total ? Math.round(k.done * 100 / k.total) : 0;
    html = `<div class="rb-line busy" title="${esc(k.current || "")}"><i class="dot"></i><span class="grow">Analyse <b>${k.done}/${k.total}</b></span></div>
      <div class="rb-bar" role="progressbar" aria-label="Analyse des tonalités et du BPM" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div>`;
  } else {
    const files = k.files || 0;
    html = `<div class="rb-line" title="Tonalité, BPM et grille de tes fichiers (analyse sur ton ordinateur)"><i class="dot"></i><span class="grow">Tonalités et BPM <b>${files - (k.pending || 0)}/${files}</b></span></div>`;
  }
  if (check && k.enabled && !k.running) html += `<button class="rb-check" data-check-only title="Tonalité incertaine ou kick pas assez régulier : à écouter">${check} à vérifier</button>`;
  box.innerHTML = html;
  renderAiff();
}
/* dossier AIFF : créé la première fois, puis seulement ce qui a changé ; « auto » = tenu à jour tout seul */
function renderAiff() {
  const a = LIB?.aiff, b = $("#btnAiff");
  if (!a || !b || b.disabled) return;
  $(".lbl", b).textContent = a.exists ? "Mettre à jour le dossier AIFF" : "Créer le dossier AIFF";
  $("#aiffNote").innerHTML = a.exists
    ? ` · <a href="#" data-reveal="${esc(a.dir)}" title="${esc(a.dir)}">dossier AIFF</a>${a.auto ? " (à jour tout seul)" : ""}` : "";
}
async function runAiff(el) {
  if (!LIB.aiff?.exists && !confirm(`Créer le dossier AIFF ?\n\n${LIB.aiff?.dir}\n\nChaque WAV y est copié en AIFF (exactement le même son, vérifié), les autres fichiers tels quels, avec leurs tags et leur cover. Tes fichiers d'origine ne bougent pas. Il prend autant de place que tes sons ; la première fois, compte une à deux minutes.`)) return;
  el.disabled = true;
  $(".lbl", el).textContent = LIB.aiff?.exists ? "Mise à jour…" : "Création…";
  try { await buildAiff(); }  // settings.js : appelle l'API, affiche le bilan et recharge
  finally { el.disabled = false; renderAiff(); }
}
async function writeTags(el) {
  if (!confirm("Compléter les tags de tes fichiers (WAV, AIFF, MP3, M4A) : titre, artiste, genre, label, tonalité, BPM et cover, seulement là où ils manquent ?\n\nLe son n'est pas modifié, les infos déjà présentes (cues Serato, BPM ou tonalité déjà écrits…) sont gardées, et un fichier qui a déjà tout ça n'est pas touché.")) return;
  if (el) el.disabled = true;
  toast("Écriture des tags… ça peut prendre une minute ou deux");
  try {
    const r = await api("/api/tags", {});
    toast(`Tags écrits dans ${r.ok} fichier${r.ok > 1 ? "s" : ""}` + (r.already ? ` · ${r.already} déjà complet${r.already > 1 ? "s" : ""}` : "")
      + (r.unsupported ? ` · ${r.unsupported} flac/m4a/… non géré${r.unsupported > 1 ? "s" : ""}` : ""));
    if (r.errors || r.odd) toast(`${r.errors + r.odd} fichier(s) pas modifiés (ouverts dans rekordbox ?) : voir le Journal, puis réessaie`, true);
    if (r.needs_mutagen) toast(`${r.needs_mutagen} fichier(s) déjà tagués (MP3…) n'ont pas pu être complétés : il manque le module mutagen. Lance « python -m pip install -r requirements.txt », relance l'app et reclique.`, true);
    await load();
  } catch (err) { toast(err.message, true); }
  if (el) el.disabled = false;
}
async function setNotation(n) {
  if (n === LIB.config.key_notation) return;
  try {
    SETTINGS = await api("/api/settings", {key_notation: n});
    LIB.config.key_notation = n;
    renderTracksHead(); renderRows(); if (OPEN) renderDrawer(OPEN);
  } catch (e) { toast(e.message, true); }
}
const rbDlg = document.createElement("dialog");
rbDlg.className = "dlg";
rbDlg.setAttribute("aria-labelledby", "rbDlgT");
document.body.appendChild(rbDlg);
function openRbHelp() {
  const check = LIB.tracks.filter(needsCheck).length;
  rbDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="rbDlgT">Importer dans rekordbox</h2>
      <div class="dlg-file">Les tonalités, BPM et grilles de Wavhunt à la place de l'analyse de rekordbox</div></div>
      <button class="btn-icon" data-dlg-close aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <ol class="rb-steps">
      <li><b>Préférences → Avancé → Base de données → rekordbox xml</b> : choisis ce fichier.
        <div class="path-ctl" style="margin-top:8px"><code class="path-show">${esc(LIB.xml_path)}</code><button class="btn sm" data-copy-xml>${ic("copy", "sm")}Copier</button></div></li>
      <li>Dans le nœud <b>rekordbox xml</b> (à gauche dans rekordbox), clic droit sur une playlist → <b>Import To Collection</b>. <b>Pas « Import Folder »</b> : une grille ne peut pas voyager dans un fichier audio, seulement dans rekordbox.xml. Un dossier importé arrive sans grille, et rekordbox est obligé de la calculer (c'est pour ça que BPM/Grid ne se décoche pas). Import To Collection remplace aussi les infos des sons déjà dans ta collection.</li>
      <li><b>Préférences → Analyse</b> : décoche <b>KEY</b> (et <b>BPM/Grid</b> si rekordbox te laisse faire), garde <b>Phrase</b>. Puis lance l'<b>analyse</b> de ces sons pour la forme d'onde et le phrasing.</li>
      <li>Vérifie sur deux ou trois sons (par exemple <i>Y Que Fue</i>, <i>How We Rave</i>) que la grille tombe sur le kick, et pas sur le contretemps. Si rekordbox l'a recalculée, réimporte depuis le XML : la grille de Wavhunt revient.</li>
      ${check ? `<li><b>${check} son${check > 1 ? "s" : ""} à vérifier</b> (marqués « ? ») : tonalité incertaine ou kick pas assez régulier. Pour ceux sans grille, laisse rekordbox analyser leur BPM/Grid. <button class="btn sm" data-check-only style="margin-top:6px">Voir la liste</button></li>` : ""}
    </ol>
    <p class="dlg-foot">Avec <b>Écrire les tags</b>, tonalité et BPM vont aussi dans les fichiers eux-mêmes (TKEY, TBPM), lus par rekordbox, Serato et Traktor. rekordbox.xml est réécrit après chaque synchro, import ou analyse.<br>
      Tes WAV s'affichent sans cover dans rekordbox ? <b>${LIB.aiff?.exists ? "Mets à jour" : "Crée"} le dossier AIFF</b> (même son, en AIFF, tes fichiers ne bougent pas) et importe-le à la place de ton dossier de sons${LIB.aiff?.auto ? " : rekordbox.xml pointe déjà vers ses copies" : ""}.</p>`;
  rbDlg.showModal();
}
rbDlg.addEventListener("click", async e => {
  if (e.target === rbDlg || e.target.closest("[data-dlg-close]")) return rbDlg.close();
  if (e.target.closest("[data-copy-xml]")) {
    try { await navigator.clipboard.writeText(LIB.xml_path); toast("Chemin copié : colle-le dans rekordbox"); }
    catch { prompt("Copie ce chemin :", LIB.xml_path); }
  }
});
function showToCheck() {
  rbDlg.close();
  S.onlyCheck = true; S.statuses = []; persist();
  go("tracks");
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
const importMsg = r => (r.copied ? "Copié (l'original n'est pas touché) → " : "Importé → ") + r.dest.split(/[\\/]/).pop();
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
  const el = e.target.closest("[data-pl-remove],#plNew,#plCancel,#menuBtn,#scrim,[data-status],[data-nav],[data-sort],[data-lsort],[data-tab],[data-play],[data-prev],[data-reveal],[data-link],[data-alt-link],[data-alt-main],[data-alt-remove],[data-want],[data-ignore],[data-copy],[data-import],[data-import-row],[data-det-import],[data-det-skip],[data-open],[data-close],[data-unlink],[data-find],[data-sc-orph],[data-sc-dl],[data-hsc-orph],[data-hsc-dl],[data-orph-del],#orphDupDel,#remixUnfile,[data-ign-file],[data-unign-file],[data-forget],[data-hsc-link],[data-hsc-remove],[data-key-use],[data-check-only],[data-grid],#rows tr[data-id],#likesRows tr[data-id],#buyList tr[data-id],#noneList tr[data-id]");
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
  } else if ("play" in d) {  // data-path : la version à écouter (sinon la principale)
    const t = BYID.get(+d.play), v = (t.versions || []).find(x => x.path === d.path);
    if (PLAYING?.id === t.id && PLAYING.path === (v ? v.path : t.local_path) && audio.src) audio.paused ? audio.play() : audio.pause(); else playTrack(t, true, v);
  } else if ("prev" in d) { play(d.prev, d.prev.split(/[\\/]/).pop(), "aperçu", "");
  } else if ("reveal" in d) { api("/api/reveal", {path: d.reveal}).catch(err => toast(err.message, true));
  } else if ("link" in d) { act(() => api("/api/link", {id: +d.id, path: d.link}), "Fichier lié");
  } else if ("altLink" in d) { act(() => api("/api/link", {id: +d.id, path: d.altLink, alt: true}), "Rattaché comme autre version");
  } else if ("altMain" in d) { act(() => api("/api/link", {id: +d.id, make_main: d.altMain}), "Version principale changée");
  } else if ("altRemove" in d) { notVersion(+d.id, d.altRemove);  // « Ce n'est pas une version… » (fiche, section Versions)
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
  } else if ("scOrph" in d) { const f = LIB.orphans[+d.scOrph]; if (f) openScFind(f, "link", f.rekordbox ? `${f.rekordbox.artist} ${f.rekordbox.title}`.trim() : undefined);
  } else if ("orphDel" in d) { const f = LIB.orphans[+d.orphDel]; if (f?.duplicate) deleteOrphDups([f], el);
  } else if (el.id === "orphDupDel") { deleteOrphDups(orphDups().map(([f]) => f), el);
  } else if (el.id === "remixUnfile") { unfileRemixes(el);
  } else if ("scDl" in d) { const f = INBOX?.files.find(x => tpKey(x) === d.scDl); if (f) openScFind(f, "import");
  } else if ("hscOrph" in d) { const f = LIB.orphans[+d.hscOrph]; if (f) openHorsSc(f, "link");
  } else if ("hscDl" in d) { const f = INBOX?.files.find(x => tpKey(x) === d.hscDl); if (f) openHorsSc(f, "import");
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
  } else if ("hscLink" in d) { const t = BYID.get(+d.hscLink); if (t) openScLink(t);
  } else if ("hscRemove" in d) { const t = BYID.get(+d.hscRemove); if (t) removeHorsSc(t);
  } else if ("keyUse" in d) { setKey(+d.id, d.keyUse, d.path || null);
  } else if ("grid" in d) { const t = BYID.get(+d.grid); if (t) openGrid(t, d.gridPath || null);
  } else if ("checkOnly" in d) { showToCheck();
  } else if ("open" in d) { go("tracks"); renderDrawer(+d.open);
  } else if ("close" in d) { closeDrawer();
  } else if (el.matches("tr[data-id]")) { renderDrawer(+el.dataset.id, el.dataset.path || null); }  // ligne d'une version : fiche sur elle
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
$("#btnTags").addEventListener("click", e => writeTags(e.currentTarget));
$("#btnAiff").addEventListener("click", e => runAiff(e.currentTarget));
for (const id of ["rbHelp", "rbHelpLink"]) $("#" + id).addEventListener("click", e => { e.preventDefault(); openRbHelp(); });
$("#keyNot").addEventListener("click", e => { const b = e.target.closest("[data-notation]"); if (b) setNotation(b.dataset.notation); });
$("#onlyCheck").addEventListener("change", e => { S.onlyCheck = e.target.checked; persist(); renderTracksHead(); renderRows(); });
$("#btnXml").addEventListener("click", () => api("/api/rekordbox", {}).then(r => toast("rekordbox.xml généré : " + r.path)).catch(e => toast(e.message, true)));
$("#btnCopy").addEventListener("click", async () => {
  const miss = missingTracks();
  const txt = miss.map(t => `${t.artist} - ${t.title}\t${STATUS[t.status].label}\t${t.acquire_url || t.page_url || ""}`).join("\n");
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
