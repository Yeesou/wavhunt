/* Wavhunt : fenêtre « Trouver sur SoundCloud » (et « Lier à SoundCloud » pour un son hors SoundCloud) */
"use strict";

/* ── « Trouver sur SoundCloud » : un fichier local qui n'est dans aucune de tes playlists ──
   On cherche le son (ou on colle son lien), il est ajouté à ta liste « hors playlists » et le fichier est lié
   (dossier de sons) ou importé (Inbox). La synchro le garde à jour ; s'il entre dans une playlist, le tag part.
   ── « Lier à SoundCloud » : un son hors SoundCloud (mode "hsc-link") cherche ou colle le même lien, l'aperçu du
   serveur dit ce qui change et ce qui est gardé, puis la confirmation envoie l'action réelle. ── */
let SCF = null;  // {path, member, name, duration, file, mode, link?}
const scDlg = document.createElement("dialog");
scDlg.className = "dlg";
scDlg.setAttribute("aria-labelledby", "scDlgT");
document.body.appendChild(scDlg);
const fileQuery = name => name.replace(/\.[a-z0-9]{2,4}$/i, "").replace(/[_]+/g, " ").replace(/^\s*\d{1,3}\s*[-.)]\s*/, "")
  .replace(/\b(free\s*dl|free\s*download|master(ed)?|final|v\d+)\b/gi, " ").replace(/\s+/g, " ").trim();

function openScFind(f, mode, q) {
  SCF = {path: f.path, member: f.member || null, name: f.name, duration: f.duration || f.file?.duration, file: f.file, mode};
  scDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="scDlgT">Trouver sur SoundCloud</h2>
      <div class="dlg-file">${ic("disc", "sm")}<b>${esc(f.name)}</b>${fileBadge(f.file)}${SCF.duration ? `<span class="num">${fmtDur(SCF.duration)}</span>` : ""}</div></div>
      <button class="btn-icon" data-dlg-close aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <form class="dlg-search" id="scForm"><div class="tp">${ic("search", "sm")}<input id="scQ" class="tp-in" type="search" autocomplete="off" spellcheck="false"
      placeholder="Titre, artiste… ou colle le lien SoundCloud du son" aria-label="Recherche SoundCloud ou lien du son"></div>
      <button class="btn btn-primary sm" type="submit">Chercher</button></form>
    <div class="dlg-res" id="scRes" aria-live="polite"></div>
    <p class="dlg-foot">Le son choisi rejoint ta liste avec sa fiche et sa cover, et ${mode === "import" ? "le fichier est importé dans ton dossier de sons" : "ce fichier lui est lié"}.
      Tant qu'il n'est dans aucune de tes playlists, il porte le tag <span class="plt off">hors playlists</span> et va dans la playlist « hors playlists » de rekordbox.
      Ajoute-le à une de tes playlists sur SoundCloud : le tag disparaît à la synchro suivante.</p>`;
  $("#scQ").value = q || fileQuery(f.name);
  scDlg.showModal();
  $("#scQ").select();
  scSearch();
}
function openScLink(t) {
  SCF = {path: null, member: null, file: null, name: t.name, duration: 0, mode: "hsc-link", link: t};
  const nv = t.versions?.length || (t.local_path ? 1 : 0);
  const ver = nv ? `${nv} version${nv > 1 ? "s" : ""}` : "sans fichier";
  scDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="scDlgT">Lier à SoundCloud</h2>
      <div class="dlg-file">${ic("link", "sm")}<b>${esc(t.name)}</b><span>id ${t.id} · ${ver}</span></div></div>
      <button class="btn-icon" data-dlg-close aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <form class="dlg-search" id="scForm"><div class="tp">${ic("search", "sm")}<input id="scQ" class="tp-in" type="search" autocomplete="off" spellcheck="false"
      placeholder="Titre, artiste… ou colle le lien SoundCloud du son" aria-label="Recherche SoundCloud ou lien du son"></div>
      <button class="btn btn-primary sm" type="submit">Chercher</button></form>
    <div class="dlg-res" id="scRes" aria-live="polite"></div>
    <p class="dlg-foot">Choisis le son sur SoundCloud : il remplace la fiche <span class="plt hsc">hors SoundCloud</span> de « ${esc(t.name)} ».
      Un aperçu montre ce qui change et ce qui est gardé (fichiers, versions, noms de mix, grilles, tonalités et notes), puis te demande confirmation.
      S'il est déjà dans ta bibliothèque, les deux sons fusionnent. Aucun fichier n'est supprimé.</p>`;
  $("#scQ").value = `${t.artist || ""} ${t.title || ""}`.trim();
  scDlg.showModal();
  $("#scQ").select();
  scSearch();
}
let scTimer, scSeq = 0;
async function scSearch() {
  const q = $("#scQ").value.trim(), box = $("#scRes"), seq = ++scSeq;
  if (!q) { box.innerHTML = '<p class="muted">Tape quelques mots du titre ou colle le lien du son.</p>'; return; }
  box.innerHTML = '<p class="muted">Recherche sur SoundCloud…</p>';
  let r;
  try { r = await api("/api/sc-search?q=" + encodeURIComponent(q)); }
  catch (e) { if (seq === scSeq) box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
  if (seq !== scSeq) return;  // une recherche plus récente est partie entre-temps
  if (!r.results.length) { box.innerHTML = '<p class="muted">Aucun son trouvé. Essaie d\'autres mots, ou colle directement le lien SoundCloud du son.</p>'; return; }
  box.innerHTML = r.results.map(x => {
    const k = x.known, d = SCF.duration && x.duration ? x.duration - SCF.duration : null;
    const dur = d === null ? fmtDur(x.duration) : Math.abs(d) <= 3 ? `<span class="ok" title="Même durée que ton fichier">${fmtDur(x.duration)} ✓</span>`
      : `${fmtDur(x.duration)} <span class="faint" title="Écart avec ton fichier">(${d > 0 ? "+" : "−"}${fmtDur(Math.abs(d))})</span>`;
    const where = !k ? "" : k.playlists.length ? `<span class="plt">dans ${esc(k.playlists.map(plTitle).join(", "))}</span>`
      : k.manual ? '<span class="plt off">hors playlists</span>' : k.liked ? `<span class="plt like">♥ ${k.triage ? "like à trier" : "like"}</span>` : '<span class="plt">déjà connu</span>';
    return `<div class="sc-r">
      <img src="${esc(x.artwork || "")}" alt="" loading="lazy">
      <div class="grow"><div class="tt">${esc(x.title)}</div>
        <div class="ta">${esc(x.artist)}${x.uploader && !norm(x.artist).includes(norm(x.uploader)) ? ` · posté par ${esc(x.uploader)}` : ""}</div>
        <div class="sc-meta">${dur}<span>${fmtNum(x.plays)} écoutes</span>${where}${k?.local ? '<span class="plt">a déjà un fichier</span>' : ""}</div></div>
      <div class="end"><a class="btn-icon" ${ext(x.url)} title="Écouter sur SoundCloud" aria-label="Ouvrir sur SoundCloud">${ic("ext", "sm")}</a>
        <button class="btn btn-primary sm" data-adopt="${x.id}" data-local="${k?.local ? 1 : ""}" data-title="${esc(x.title)}">${SCF.mode === "hsc-link" ? "Lier…" : "Choisir"}</button></div></div>`;
  }).join("");
}
scDlg.addEventListener("submit", e => { if (e.target.id === "scForm") { e.preventDefault(); clearTimeout(scTimer); scSearch(); } });
scDlg.addEventListener("input", e => {
  if (e.target.id !== "scQ") return;
  clearTimeout(scTimer);
  scTimer = setTimeout(scSearch, /soundcloud\.com/i.test(e.target.value) ? 0 : 450);
});
scDlg.addEventListener("click", async e => {
  if (e.target === scDlg || e.target.closest("[data-dlg-close]")) return scDlg.close();  // clic sur le fond ou ×
  const b = e.target.closest("[data-adopt]");
  if (!b || !SCF) return;
  if (SCF.mode === "hsc-link") return hscLinkPick(b);
  if (b.dataset.local && !confirm(`« ${b.dataset.title} » a déjà un fichier dans ton dossier de sons.\n\nLe remplacer par ${SCF.name} ? L'ancien fichier n'est pas supprimé.`)) return;
  if (SCF.mode === "import" && !confirmLq(SCF.file?.lq)) return;
  const body = {id: +b.dataset.adopt, path: SCF.path, member: SCF.member, mode: SCF.mode};
  $$("[data-adopt]", scDlg).forEach(x => x.disabled = true);
  b.textContent = "Ajout…";
  try {
    const r = await api("/api/adopt", body);
    scDlg.close();
    toast(`« ${r.title} » ${r.in_playlists ? "" : "ajouté (hors playlists) et "}${SCF.mode === "import" ? "importé" : "lié"}`);
  } catch (err) {
    toast(err.message, true);
    $$("[data-adopt]", scDlg).forEach(x => x.disabled = false); b.textContent = "Choisir";
  }
  INBOX = null;
  try { await load(); } catch {}
});
/* « Lier à SoundCloud » : aperçu du serveur, puis confirmation, puis action réelle recalculée sous verrou. */
async function hscLinkPick(b) {
  const t = SCF.link, sid = +b.dataset.adopt;
  const restore = () => { $$("[data-adopt]", scDlg).forEach(x => x.disabled = false); b.textContent = "Lier…"; };
  $$("[data-adopt]", scDlg).forEach(x => x.disabled = true);
  b.textContent = "Aperçu…";
  let p;
  try { p = await api("/api/hors-sc-link", {id: t.id, sc_id: sid}); }
  catch (err) { toast(err.message, true); restore(); return; }
  const absent = p.case === "absent";
  const lines = [
    absent ? `Lier « ${p.from.name} » (id ${p.from.id}) à SoundCloud ?`
           : `Fusionner « ${p.from.name} » (id ${p.from.id}) dans « ${p.to.name} » (id ${p.to.id}) ?`,
    "",
    absent ? `Ce son SoundCloud (id ${p.to.id}) n'est pas dans ta bibliothèque : « ${p.from.name} » prend sa fiche et son id, et devient un son ajouté à la main${p.to.playlists?.length ? "" : " (hors playlists)"}.`
           : `Le son SoundCloud « ${p.to.name} » (id ${p.to.id}) est déjà dans ta bibliothèque : les deux fusionnent dans sa fiche, et « ${p.from.name} » quitte ta liste.`,
    "",
    "Ce qui change dans la fiche :",
    ...(p.changes || []).map(x => `• ${x}`),
  ];
  if (p.kept?.length) lines.push("", "Ce qui est gardé :", ...p.kept.map(x => `• ${x}`));
  lines.push("", "Aucun fichier n'est supprimé, mais cette liaison est irréversible : confirmer ?");
  if (!confirm(lines.join("\n"))) { restore(); return; }
  b.textContent = "Liaison…";
  try {
    const r = await api("/api/hors-sc-link", {id: t.id, sc_id: sid, preview: false});
    scDlg.close();
    toast(absent ? `« ${p.from.name} » lié à SoundCloud : « ${r.to.name} »`
                 : `« ${p.from.name} » fusionné dans « ${r.to.name} »`);
    INBOX = null;
    try { await load(); renderDrawer(r.to.id); } catch {}
  } catch (err) { toast(err.message, true); restore(); }
}
