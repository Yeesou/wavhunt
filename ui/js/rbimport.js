/* Wavhunt : reprise de rekordbox. Aperçu de ce qui diffère entre l'export XML de ta collection rekordbox et Wavhunt
   (grilles, tonalités, repères, fichiers inconnus), cases à cocher, puis action confirmée (recalculée par le serveur). */
"use strict";

const rbiDlg = document.createElement("dialog");
rbiDlg.className = "dlg dlg-rbi";
rbiDlg.setAttribute("aria-labelledby", "rbiT");
document.body.appendChild(rbiDlg);
let RBI = null;  // {plan, accept: Set, busy}

const fmtGo = b => b >= 1e9 ? `${(b / 1e9).toFixed(1)} Go` : `${Math.max(1, Math.round(b / 1e6))} Mo`;
const rbiRole = it => it.role === "alt" ? " · autre version" : "";

function openRbImport() {
  RBI = {plan: null, accept: new Set(), busy: false, error: ""};
  rbiDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="rbiT">Reprendre de rekordbox</h2>
      <div class="dlg-file">Ce que tu as réglé dans rekordbox revient dans Wavhunt. Rien n'est appliqué avant ta confirmation.</div></div>
      <button class="btn-icon" data-rbi="close" aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <p class="rbi-help">Dans rekordbox : <b>Fichier › Exporter la collection au format xml</b>, dans le fichier ci-dessous. Ou active <b>Préférences › Avancé › Autres › XML Auto Export</b> : rekordbox l'écrit tout seul à la fermeture. Pas le <code>rekordbox.xml</code> de Wavhunt.</p>
    <form class="dlg-search" id="rbiForm"><input id="rbiPath" spellcheck="false" aria-label="Export XML de ta collection rekordbox" placeholder="Musique\\rekordbox-collection.xml">
      <button class="btn sm" type="submit">${ic("sync", "sm")}Relire</button></form>
    <div class="dlg-res" id="rbiRes" aria-live="polite"></div>
    <div class="dlg-foot rbi-foot"><span id="rbiSum" class="muted"></span><span class="grow"></span>
      <button class="btn sm" data-rbi="close">Fermer</button>
      <button class="btn btn-primary sm" data-rbi="apply" id="rbiApply" disabled>${ic("check", "sm")}Appliquer</button></div>`;
  rbiDlg.showModal();
  $("#rbiPath").value = LIB.rekordbox_collection || "";
  rbiLoad();
}

async function rbiLoad(path) {
  const st = RBI;
  st.plan = null; st.error = "";
  $("#rbiRes").innerHTML = `<p class="muted">Lecture de l'export rekordbox…</p>`;
  rbiSync();
  let plan = null, error = "";
  try { plan = await api("/api/rekordbox-import", {preview: true, ...(path ? {path} : {})}); }
  catch (e) { error = e.message; }
  if (RBI !== st) return;  // fenêtre fermée (ou rouverte) pendant la lecture
  st.plan = plan; st.error = error;
  if (plan) {
    st.accept = new Set([...plan.grids, ...plan.keys, ...plan.copy].filter(x => x.checked).map(x => x.id));
    $("#rbiPath").value = plan.export.path;
  }
  rbiRender();
}

function rbiRow(it, main, from, to, extra = "") {
  return `<label class="rbi-row"><input type="checkbox" data-rbi-id="${esc(it.id)}" ${RBI.accept.has(it.id) ? "checked" : ""}>
    <span class="grow"><b>${esc(main)}</b>${extra}<span class="rbi-ch"><span>${esc(from)}</span> → <span>${esc(to)}</span></span>
    ${it.why ? `<span class="warn rbi-why">${esc(it.why)} : non coché</span>` : ""}</span></label>`;
}
function rbiSec(title, items, html, note = "") {
  if (!items.length) return "";
  const all = items.every(x => RBI.accept.has(x.id));
  return `<section class="rbi-sec"><h3><label><input type="checkbox" data-rbi-all="${esc(title)}" ${all ? "checked" : ""}> ${esc(title)} <b>${items.length}</b></label></h3>
    ${note ? `<p class="muted rbi-note">${note}</p>` : ""}${html}</section>`;
}

function rbiRender() {
  const box = $("#rbiRes");
  if (RBI.error) { box.innerHTML = `<p class="bad">${esc(RBI.error)}</p>`; return rbiSync(); }
  const p = RBI.plan;
  if (!p) return;
  const c = p.counts, when = new Date(p.export.mtime * 1000);
  const head = `<p class="muted rbi-src">Export du ${when.toLocaleDateString("fr-FR")} à ${when.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"})} · rekordbox ${esc(p.export.version || "?")} · ${p.export.tracks} sons · ${c.identiques} déjà identiques à Wavhunt</p>`;
  const grids = rbiSec("Grilles et BPM", p.grids, p.grids.map(g => rbiRow(g, g.title, `Wavhunt : ${g.wavhunt}`, `rekordbox : ${g.rekordbox}`,
    ` <span class="faint">${esc(g.file_name)}${rbiRole(g)}</span>`)).join(""),
    "Cochées : la grille de rekordbox devient celle de Wavhunt, qui la renverra telle quelle (et le BPM du fichier suit). Non cochées : la raison est indiquée (grille calée à la main dans Wavhunt, ou qui ressemble à l'analyse de rekordbox plutôt qu'à ton réglage).");
  const keysHtml = rbiSec("Tonalités", p.keys, p.keys.map(k => rbiRow(k, k.title, `Wavhunt : ${fmtKeyTxt(k.wavhunt)}`, `rekordbox : ${fmtKeyTxt(k.rekordbox)}`,
    ` <span class="faint">${esc(k.file_name)}${rbiRole(k)}</span>`)).join(""),
    "Coche celles que tu as corrigées dans rekordbox : elles remplacent celle de Wavhunt (et le tag du fichier).");
  const copies = rbiSec("Fichiers inconnus de Wavhunt", p.copy, p.copy.map(f => rbiRow(f, [f.artist, f.title].filter(Boolean).join(" - ") || f.file_name,
    f.from, `copie dans ${p.tracks_dir.split(/[\\/]/).pop()}`, ` <span class="faint">${fmtGo(f.size)}</span>`)).join(""),
    `Copiés dans ton dossier de sons (l'original et rekordbox ne sont pas touchés), avec leur grille, tonalité et repères. Ils arrivent dans <b>Fichiers non liés</b>, avec le son qui leur ressemble : à toi de choisir.`);
  const info = [
    p.cues.length && `<b>${p.cues.length}</b> son(s) avec des repères (cues) qui ont changé : gardés, et renvoyés tels quels dans rekordbox.xml (un Import To Collection ne les efface pas)`,
    p.attach.length && `<b>${p.attach.length}</b> fichier(s) déjà dans <b>Fichiers non liés</b> : leurs réglages rekordbox les y attendent, avec leur titre pour trouver le bon son`,
  ].filter(Boolean);
  const skipped = [[c.ignores, "ignorés par toi (×)"], [c.telechargements, "dans tes Téléchargements (voir l'Inbox)"], [c.streaming, "en streaming (pas de fichier)"],
    [c.rekordbox, "du sampler de rekordbox"], [c.introuvables, "introuvables sur le disque"], [c.caches, "cachés ou non audio"], [c.aiff_orphelines, "copies AIFF orphelines"],
    [c.remplaces, "anciens fichiers remplacés par un meilleur (des doublons : retire-les de ta collection rekordbox)"]]
    .filter(([n]) => n).map(([n, l]) => `${n} ${l}`);
  const nothing = !p.grids.length && !p.keys.length && !p.copy.length && !info.length;
  box.innerHTML = head + (nothing ? `<p>${ic("check", "sm")} Rien à reprendre : Wavhunt a déjà tout ce que tu as réglé dans rekordbox.</p>` : "")
    + grids + keysHtml + copies
    + (info.length ? `<section class="rbi-sec"><h3>Gardé automatiquement</h3><ul class="rbi-list">${info.map(x => `<li>${x}</li>`).join("")}</ul></section>` : "")
    + (skipped.length ? `<p class="faint rbi-note">Pas touchés : ${skipped.join(" · ")}.</p>` : "");
  rbiSync();
}
const fmtKeyTxt = s => s || "aucune";

function rbiCounts() {
  const p = RBI.plan;
  if (!p) return null;
  const n = arr => arr.filter(x => RBI.accept.has(x.id));
  const copies = n(p.copy);
  return {grids: n(p.grids).length, keys: n(p.keys).length, copies: copies.length, size: copies.reduce((s, f) => s + f.size, 0),
          cues: p.cues.length, attach: p.attach.length};
}
function rbiSync() {
  const k = rbiCounts(), btn = $("#rbiApply");
  if (!btn) return;
  const any = k && (k.grids || k.keys || k.copies || k.cues || k.attach);
  btn.disabled = !any || RBI.busy;
  $("#rbiSum").textContent = !k ? "" : any
    ? [k.grids && `${k.grids} grille(s)`, k.keys && `${k.keys} tonalité(s)`, k.cues && `repères de ${k.cues} son(s)`,
       k.copies && `${k.copies} fichier(s) à copier (${fmtGo(k.size)})`, k.attach && `${k.attach} fichier(s) non lié(s)`].filter(Boolean).join(" · ")
    : "Rien de coché";
}

async function rbiApply() {
  const k = rbiCounts();
  const lines = [k.grids && `• reprendre ${k.grids} grille(s) (le BPM est réécrit dans les fichiers)`,
    k.keys && `• reprendre ${k.keys} tonalité(s) (réécrites dans les fichiers)`,
    k.cues && `• garder les repères de ${k.cues} son(s)`,
    k.copies && `• copier ${k.copies} fichier(s) (${fmtGo(k.size)}) dans ${RBI.plan.tracks_dir}`,
    k.attach && `• préparer ${k.attach} fichier(s) non lié(s)`].filter(Boolean);
  if (!confirm(`Reprendre de rekordbox :\n\n${lines.join("\n")}\n\nLes tags réécrits ne reviennent pas en arrière tout seuls (tu pourras recaler une grille ou corriger une tonalité). Les originaux copiés ne sont pas touchés, rien n'est supprimé.\n\nContinuer ?`)) return;
  const st = RBI;
  st.busy = true; rbiSync();
  $("#rbiApply").innerHTML = `${ic("sync", "sm")}En cours…`;
  try {
    // le fichier lu dans l'aperçu (pas le champ, qu'on a pu modifier sans relire) et sa date : le serveur refuse
    // d'appliquer un autre export ou un export réécrit depuis
    const r = await api("/api/rekordbox-import", {preview: false, path: st.plan.export.path, mtime: st.plan.export.mtime, accept: [...st.accept]});
    const d = r.done;
    toast(`Reprise de rekordbox : ${[d.grilles && `${d.grilles} grille(s)`, d.tonalites && `${d.tonalites} tonalité(s)`, d.reperes && `repères de ${d.reperes} son(s)`,
      d.copies && `${d.copies} fichier(s) copié(s) → Fichiers non liés`, d.non_lies && `${d.non_lies} fichier(s) non lié(s) préparé(s)`].filter(Boolean).join(" · ") || "rien à faire"}`);
    if (r.errors.length) toast(`${r.errors.length} erreur(s) : ${r.errors.slice(0, 3).join(" · ")}${r.errors.length > 3 ? "…" : ""} (détail dans le Journal)`, true);
    if (RBI === st) { rbiDlg.close(); RBI = null; }
    await load();
    if (d.copies || d.non_lies) go("orphans");
  } catch (e) {
    toast(e.message, true);
    if (RBI === st) { st.busy = false; $("#rbiApply").innerHTML = `${ic("check", "sm")}Appliquer`; rbiSync(); }
  }
}

rbiDlg.addEventListener("click", e => {
  const b = e.target.closest("[data-rbi]");
  if (!b || !RBI) return;
  if (b.dataset.rbi === "close") { rbiDlg.close(); RBI = null; }
  else if (b.dataset.rbi === "apply") rbiApply();
});
rbiDlg.addEventListener("change", e => {
  if (!RBI?.plan) return;
  const id = e.target.dataset.rbiId, all = e.target.dataset.rbiAll;
  if (id) { e.target.checked ? RBI.accept.add(id) : RBI.accept.delete(id); rbiRender(); }
  if (all) {
    const p = RBI.plan, items = {"Grilles et BPM": p.grids, "Tonalités": p.keys, "Fichiers inconnus de Wavhunt": p.copy}[all] || [];
    items.forEach(x => e.target.checked ? RBI.accept.add(x.id) : RBI.accept.delete(x.id));
    rbiRender();
  }
});
rbiDlg.addEventListener("submit", e => { if (e.target.id === "rbiForm") { e.preventDefault(); rbiLoad($("#rbiPath").value.trim()); } });
rbiDlg.addEventListener("keydown", e => e.stopPropagation());  // Échap ne ferme pas la fiche derrière
rbiDlg.addEventListener("close", () => { RBI = null; });
$("#btnRbImport").addEventListener("click", openRbImport);
