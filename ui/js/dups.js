/* Wavhunt : écran Doublons. Trois cas :
   - le même mix en double sur un son (« autres versions » de même durée) : mis de côté sur confirmation, le
     serveur recalcule la liste et ne touche qu'aux sons cochés et inchangés ; « Pas un doublon » est retenu ;
   - deux sons du même morceau (deux uploads SoundCloud, ou un son hors SoundCloud et un son SoundCloud), chacun
     avec son fichier : l'un peut prendre le fichier de l'autre ;
   - les anciens fichiers remplacés encore sur le disque : suppression confirmée, par le nettoyage sûr
     (/api/clean-orphans, seulement les fichiers listés et encore non liés). */
"use strict";

let DUPS = null, DUP_SEQ = 0, DUP_BUSY = false, dupTimer = null;
const DUP_OFF = new Set();  // groupes décochés (gardé tant que l'écran est ouvert)

async function loadDups() {
  const seq = ++DUP_SEQ;
  let d;
  try { d = await api("/api/dedupe-versions", {preview: true}); } catch (e) { d = {error: e.message}; }
  if (seq !== DUP_SEQ) return null;  // une recherche plus récente est partie entre-temps
  DUPS = d;
  updateDupBadge();
  return d;
}
const dupDeletable = () => (DUPS?.replaced || []).filter(r => r.state === "deletable");
function updateDupBadge() {
  const ok = DUPS && !DUPS.error, n = ok ? DUPS.groups.length + DUPS.twins.length + dupDeletable().length : 0;
  $("#nDups").textContent = n || "";
  $("#nDups").classList.toggle("hot", !!(ok && DUPS.groups.length));
}
/* après chaque rechargement de la bibliothèque : le compteur suit, sans ralentir l'action en cours */
function scheduleDupCount() { clearTimeout(dupTimer); dupTimer = setTimeout(() => { if (!DUP_BUSY) loadDups(); }, 1500); }

async function renderDups(refresh = false) {
  const box = $("#dupList");
  if (!DUPS || refresh) {
    if (!DUPS) box.innerHTML = empty("copy", "Recherche des doublons…");
    $("#btnDups").disabled = true;
    const d = await loadDups();
    $("#btnDups").disabled = false;
    if (!d) return;
  }
  if (S.tab !== "dups") return;
  if (DUPS.error) { box.innerHTML = empty("info", esc(DUPS.error)); return; }
  const none = !DUPS.groups.length && !DUPS.twins.length && !DUPS.replaced.length;
  box.innerHTML = none ? empty("check", "Aucun doublon : chaque son n'a qu'un fichier de chaque mix.")
    : dupGroupsHtml() + dupTwinsHtml() + dupReplacedHtml();
  dupSync();
}

/* ── une ligne de fichier ───────────────────────────────── */
function dupFile(f, role, extra = "") {
  return `<div class="dup-file"><span class="dup-role ${role.cls}">${esc(role.txt)}</span>
    <span class="grow dup-name">${esc(f.name)}</span>${fileBadge(f.file)}<span class="num faint">${fmtDur(f.duration)}</span>
    <span class="num faint dup-size">${fmtSize(f.size)}</span>
    <button class="btn-icon" data-prev="${esc(f.path)}" aria-label="Écouter ${esc(f.name)}" title="Écouter">${ic("play")}</button>
    <button class="btn-icon" data-reveal="${esc(f.path)}" aria-label="Afficher ${esc(f.name)} dans l'explorateur" title="Afficher dans l'explorateur">${ic("folder")}</button><span class="dup-x">${extra}</span></div>`;
}
const distinctBtn = (tid, path) => `<button class="btn sm" data-dup-distinct="${esc(path)}" data-id="${tid}" title="Même durée, mais un autre mix (VIP, edit…) : ne plus le proposer">Pas un doublon</button>`;

/* ── 1. même mix en double sur un son ───────────────────── */
/* corrections d'une version perdues avec son fichier (grille calée à la main, tonalité corrigée) */
function dupLostBits(l) {
  const bits = [];
  if (l?.grid) bits.push(`grille calée à la main (${l.grid.bpm} BPM)`);
  if (l?.key) bits.push(`tonalité corrigée (${fmtKey(l.key)})`);
  return bits.join(", ");
}
const dupLostNotes = g => g.gone.filter(f => dupLostBits(f.lost))
  .map(f => `• ${f.name} (${g.title}) : ${dupLostBits(f.lost)}`);
function dupGroupLostHtml(x) {
  const notes = x.gone.filter(f => dupLostBits(f.lost)).map(f => `${f.name} : ${dupLostBits(f.lost)}`);
  return notes.length ? `<p class="dup-note warn">Perdu avec le fichier mis de côté : ${esc(notes.join(" · "))}.</p>` : "";
}
function dupGroupsHtml() {
  const g = DUPS.groups;
  const head = `<div class="orph-h">Même mix en double sur un son<b>${g.length}</b></div>`;
  if (!g.length) return head + `<p class="muted orph-d">Aucun son n'a deux fichiers du même mix.</p>`;
  return head + `<p class="muted orph-d">Plusieurs fichiers de même durée (à 2 s près) sur un son : le même mix en double. On garde le fichier principal, ou le premier sans perte s'il est en MP3/M4A. Les autres sont <b>mis de côté</b> : aucun fichier supprimé, ils passent dans Fichiers non liés (tu pourras les supprimer plus bas). Une vraie autre version de même durée : <b>Pas un doublon</b>.</p>`
    + g.map(x => `<section class="dup-card${DUP_OFF.has(x.id) ? " off" : ""}">
      <label class="dup-h chk"><input type="checkbox" data-dup-group="${esc(x.id)}" ${DUP_OFF.has(x.id) ? "" : "checked"}>
        <span><a href="#" data-open="${x.track_id}">${esc(x.title)}</a>${x.swap ? ` <span class="faint">· le meilleur fichier devient le principal</span>` : ""}</span></label>
      ${dupFile(x.keep, {cls: "keep", txt: x.keep.was_main ? "gardé" : "gardé, devient le principal"}, x.keep.was_main ? "" : distinctBtn(x.track_id, x.keep.path))}
      ${x.gone.map(f => dupFile(f, {cls: "gone", txt: f.was_main ? "mis de côté (était le principal)" : "mis de côté"},
        f.was_main ? "" : distinctBtn(x.track_id, f.path))).join("")}
      ${dupGroupLostHtml(x)}
      ${DUP_GRID[x.grid] ? `<p class="dup-note${x.grid === "perdue" ? " warn" : ""}">${DUP_GRID[x.grid](x.keep.name)}</p>` : ""}
    </section>`).join("")
    + `<div class="dup-foot"><span class="muted" id="dupSum"></span><span class="grow"></span>
      <button class="btn btn-primary sm" id="dupApply">${ic("check", "sm")}Mettre de côté…</button></div>`;
}
// grille calée à la main sur l'ancien fichier principal : reportée (même mix, même calage vérifié) ou pas
const DUP_GRID = {
  suit: name => `Ta grille calée à la main suit ${esc(name)} (même calage vérifié).`,
  perdue: name => `Ta grille calée à la main ne peut pas suivre ${esc(name)} (calage différent, ou pas encore analysé, ou ${esc(name)} a déjà sa grille) : il faudra la recaler. Elle est oubliée avec l'ancien fichier.`,
};
const dupPicked = () => (DUPS?.groups || []).filter(x => !DUP_OFF.has(x.id));
function dupSync() {
  const btn = $("#dupApply");
  if (!btn) return;
  const g = dupPicked(), n = g.reduce((s, x) => s + x.gone.length, 0);
  btn.disabled = !n || DUP_BUSY;
  $("#dupSum").textContent = n ? `${n} fichier(s) de ${g.length} son(s) à mettre de côté` : "Rien de coché";
}

/* ── 2. deux sons du même morceau ─────────────────────── */
const dupRank = s => (s.file?.lossless ? 2e9 : 0) + (s.file?.lq ? 0 : 1e9) + (s.file?.kbps || 0) * 1e3 + (s.size || 0) / 1e6;
function dupTwinsHtml() {
  const tw = DUPS.twins;
  if (!tw.length) return "";
  const side = (s, o) => {
    const better = dupRank(o) > dupRank(s), equal = dupRank(o) === dupRank(s);
    const where = s.playlists.length ? s.playlists.map(plTitle).join(", ") : "dans aucune playlist";
    const take = better || equal  // prendre un moins bon fichier n'a pas de sens : pas de bouton
      ? `<button class="btn sm${better ? " btn-primary" : ""}" data-dup-take="${s.track_id}" data-path="${esc(o.path)}" data-from="${o.track_id}"
           title="Ce son prend le fichier de l'autre ; son fichier actuel est mis de côté">Prendre le ${esc((o.file?.ext || "fichier").toUpperCase())}</button>` : "";
    const meta = s.hors_sc ? '<span class="plt hsc">hors SoundCloud</span>' : `<span class="faint">· ${esc(s.uploader || "?")} · ${esc(where)}</span>`;
    return `<div class="dup-twin"><div class="dup-tw-h"><a href="#" data-open="${s.track_id}">${esc(s.title)}</a>
        ${meta}</div>
      ${dupFile(s, {cls: better ? "gone" : equal ? "" : "keep", txt: better ? "moins bon" : equal ? "même qualité" : "meilleur"}, take)}</div>`;
  };
  const hsc = tw.some(x => x.a.hors_sc || x.b.hors_sc);  // un son hors SoundCloud n'est pas un upload SoundCloud
  return `<div class="orph-h">Même morceau, deux sons${hsc ? "" : " SoundCloud"}<b>${tw.length}</b></div>
    <p class="muted orph-d">${hsc ? "Deux sons du même morceau (deux uploads SoundCloud, ou un son hors SoundCloud et son upload sur SoundCloud)" : "Deux sons SoundCloud du même morceau (deux uploads)"}, chacun avec son fichier du même mix : rekordbox en reçoit deux. <b>Prendre</b> donne à un son le fichier de l'autre : son fichier actuel est mis de côté (Fichiers non liés) et l'autre son n'a plus de fichier (rien n'est supprimé). Deux morceaux différents : <b>Pas un doublon</b>.</p>`
    + tw.map(x => `<section class="dup-card">${side(x.a, x.b)}${side(x.b, x.a)}
      <div class="dup-act"><button class="btn sm" data-dup-twin="${x.a.track_id}" data-other="${x.b.track_id}">Pas un doublon</button></div></section>`).join("");
}

/* ── 3. anciens fichiers remplacés encore sur le disque ─── */
const DUP_STATE = {deletable: ["gone", "à supprimer"], ignored: ["", "ignoré par toi (×) : gardé"], linked: ["keep", "lié à un autre son : gardé"],
  kept: ["", "gardé par le nettoyage"]};
function dupReplacedHtml() {
  const r = DUPS.replaced;
  if (!r.length) return "";
  const del = dupDeletable(), ign = r.filter(x => x.state === "ignored");
  return `<div class="orph-h">Anciens fichiers remplacés, encore sur le disque<b>${r.length}</b></div>
    <p class="muted orph-d">Remplacés par un meilleur fichier (import, doublon mis de côté) : Wavhunt ne les lie plus, ils prennent juste de la place. Si rekordbox les a déjà, retire-les aussi de sa collection.</p>`
    + `<section class="dup-card">${r.map(x => `<div class="dup-file"><span class="dup-role ${DUP_STATE[x.state][0]}"${x.why ? ` title="${esc(x.why)}"` : ""}>${DUP_STATE[x.state][1]}</span>
        <span class="grow dup-name">${esc(x.name)}<span class="faint"> · remplacé dans <a href="#" data-open="${x.track_id}">${esc(x.title)}</a>${x.main ? ` par ${esc(x.main)}` : ""}${x.why ? ` · ${esc(x.why)}` : ""}</span></span>
        <span class="num faint dup-size">${fmtSize(x.size)}</span>
        <button class="btn-icon" data-prev="${esc(x.path)}" aria-label="Écouter ${esc(x.name)}" title="Écouter">${ic("play")}</button>
        <button class="btn-icon" data-reveal="${esc(x.path)}" aria-label="Afficher ${esc(x.name)} dans l'explorateur" title="Afficher dans l'explorateur">${ic("folder")}</button></div>`).join("")}</section>`
    + (ign.length ? `<p class="faint orph-d">${ign.length} ignoré(s) par toi : gardés. Pour les supprimer aussi, « Ne plus ignorer » en bas de <a href="#" data-tab="orphans">Fichiers non liés</a>.</p>` : "")
    + (del.length ? `<div class="dup-foot"><span class="muted">${del.length} fichier(s) · ${fmtSize(del.reduce((s, x) => s + x.size, 0))}</span><span class="grow"></span>
        <button class="btn sm bad" id="dupDelete">Supprimer ces ${del.length} fichier(s)…</button></div>` : "");
}

/* ── actions ────────────────────────────────────────────── */
async function dupRun(btn, label, fn) {  // bouton occupé pendant l'action (certaines prennent quelques secondes)
  DUP_BUSY = true;
  const html = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = `${ic("sync", "sm")}${label}`;
  try { await fn(); }
  catch (e) { toast(e.message, true); }
  finally { DUP_BUSY = false; btn.innerHTML = html; btn.disabled = false; }
  await load();  // la vue Doublons se recalcule avec la bibliothèque
}
async function dupApply(btn) {
  const g = dupPicked();
  if (!g.length) return;
  const lines = g.flatMap(x => x.gone.map(f => `• ${f.name} (${x.title})`));
  const shown = lines.slice(0, 14).join("\n") + (lines.length > 14 ? `\n… et ${lines.length - 14} autre(s)` : "");
  const lost = g.flatMap(dupLostNotes);
  if (!confirm(`Mettre de côté ${lines.length} fichier(s) de ${g.length} son(s) :\n\n${shown}\n\nAucun fichier n'est supprimé : ils passent dans Fichiers non liés, et la synchro ne les rattache plus. rekordbox garde les doublons qu'il a déjà : retire-les de sa collection.`
    + (lost.length ? `\n\n⚠ Corrections perdues avec les fichiers mis de côté (à refaire ou recaler) :\n${lost.join("\n")}` : "") + `\n\nContinuer ?`)) return;
  await dupRun(btn, "En cours…", async () => {
    const r = await api("/api/dedupe-versions", {preview: false, accept: g.map(x => x.id)});
    const gl = r.grids_lost || [], kl = r.keys_lost || [];
    toast(`${r.detached} fichier(s) mis de côté` + (r.changed ? ` · ${r.changed} son(s) pas touché(s) : changé(s) depuis l'affichage, vérifie à nouveau` : "")
      + (gl.length ? ` · grille à recaler : ${gl.join(", ")}` : "") + (kl.length ? ` · tonalité corrigée perdue : ${kl.join(", ")}` : ""),
      !!(r.changed || gl.length || kl.length));
  });
}
async function dupDelete(btn) {
  const del = dupDeletable();
  if (!del.length) return;
  const shown = del.slice(0, 14).map(x => `• ${x.name}`).join("\n") + (del.length > 14 ? `\n… et ${del.length - 14} autre(s)` : "");
  if (!confirm(`Supprimer définitivement ${del.length} ancien(s) fichier(s) remplacé(s) (${fmtSize(del.reduce((s, x) => s + x.size, 0))}) ?\n\n${shown}\n\nLes fichiers liés, ignorés et les copies du dossier AIFF ne sont pas supprimés. Cette action est irréversible.`)) return;
  await dupRun(btn, "Suppression…", async () => {
    // le nettoyage sûr : seulement ces fichiers, et seulement s'ils sont encore non liés au moment d'agir
    const r = await api("/api/clean-orphans", {preview: false, files: del.map(x => ({path: x.path, size: x.size}))});
    // r.not_shown : les autres fichiers non liés, qui ne font pas partie de cette liste (normal ici)
    toast(`${r.deleted} fichier${r.deleted > 1 ? "s" : ""} supprimé${r.deleted > 1 ? "s" : ""}` + (r.bytes ? ` · ${fmtSize(r.bytes)} libérés` : "")
      + (r.changed ? ` · ${r.changed} gardé(s) : lié(s) ou modifié(s) depuis l'affichage` : "")
      + (r.errors.length ? ` · ${r.errors.length} erreur(s), voir le Journal` : ""), !!r.errors.length);
  });
}
async function dupTake(btn) {
  const d = btn.dataset, to = BYID.get(+d.dupTake), from = BYID.get(+d.from);
  const name = d.path.split(/[\\/]/).pop();
  if (!to || !from) return;
  // deux uploads portent souvent le même titre : l'uploader les distingue
  const who = t => `« ${t.title} »` + (to.title === from.title && t.uploader ? ` (${t.uploader})` : "");
  // ce que devient l'autre son, sans fichier : dit tel quel (la vue où il apparaîtra)
  const fate = from.playlists?.length
    ? `il reste dans ${from.playlists.map(plTitle).join(", ")}, sans fichier : il apparaîtra comme son à retrouver. Si c'est bien le même morceau, ignore-le depuis sa fiche (« Ignorer ce son »).`
    : from.liked_at && !from.wanted && !from.manual ? "c'est un like : sans fichier, il repasse dans Likes à trier."
    : "il reste dans ta liste, sans fichier.";
  const alts = from.alt_paths?.length || 0;
  const taker = (DUPS?.twins || []).flatMap(x => [x.a, x.b]).find(s => s.track_id === to.id && s.path !== d.path);
  const grid = taker?.grid_take, tl = taker?.lost_take || {};
  const gridMsg = grid === "suit"
    ? (tl.grid ? `\n\n⚠ La grille calée à la main du fichier pris devient la grille principale ; celle que tu avais calée sur l'ancien fichier de ${who(to)} est perdue.`
               : "\n\nLa grille calée à la main suit le fichier.")
    : grid === "perdue" ? `\n\n⚠ La grille calée à la main de ${who(to)} ne peut pas suivre ce fichier (calage différent, ou pas encore analysé) : il faudra la recaler.` : "";
  if (!confirm(`${who(to)} prend le fichier ${name}.\n\nSon fichier actuel est mis de côté (Fichiers non liés, pas supprimé). ${who(from)} n'aura plus de fichier : ${fate}`
    + (alts ? `\n\nSes ${alts} autre(s) version(s) passent aussi à ${who(to)}.` : "") + gridMsg
    + (tl.key ? `\n\nTonalité corrigée de ${who(to)} perdue avec son ancien fichier : ${fmtKey(tl.key)}.` : "")
    + `\n\nContinuer ?`)) return;
  await dupRun(btn, "En cours…", async () => {
    const r = await api("/api/link", {id: to.id, path: d.path, take_alts: true});
    const lost = r.lost || {}, notes = [];
    if (r.grid === "perdue") notes.push("grille à recaler");
    else if (lost.grid) notes.push("grille calée à la main perdue");
    if (lost.key) notes.push(`tonalité corrigée ${fmtKey(lost.key)} perdue`);
    toast(`${who(to)} → ${name}` + (notes.length ? ` · ${notes.join(" · ")}` : ""), notes.length > 0);
  });
}

$("#dupList").addEventListener("click", async e => {
  const b = e.target.closest("#dupApply,#dupDelete,[data-dup-distinct],[data-dup-twin],[data-dup-take]");
  if (!b || DUP_BUSY) return;
  e.preventDefault();
  if (b.id === "dupApply") return dupApply(b);
  if (b.id === "dupDelete") return dupDelete(b);
  if ("dupTake" in b.dataset) return dupTake(b);
  const body = "dupDistinct" in b.dataset ? {id: +b.dataset.id, path: b.dataset.dupDistinct} : {id: +b.dataset.dupTwin, other_id: +b.dataset.other};
  await dupRun(b, "…", async () => { await api("/api/dup-distinct", body); toast("Retenu : pas un doublon"); });
});
$("#dupList").addEventListener("change", e => {
  const id = e.target.dataset.dupGroup;
  if (!id) return;
  e.target.checked ? DUP_OFF.delete(id) : DUP_OFF.add(id);
  e.target.closest(".dup-card")?.classList.toggle("off", !e.target.checked);
  dupSync();
});
$("#btnDups").addEventListener("click", () => renderDups(true));
