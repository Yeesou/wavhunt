/* Wavhunt : fichiers : Inbox, fichiers non liés et ignorés, champ « Correspond à », nouveaux téléchargements */
"use strict";

/* ── vue Inbox ──────────────────────────────────────────── */
async function renderInbox(rescan = false) {
  const box = $("#inboxList");
  if (!INBOX || rescan) {
    box.innerHTML = empty("inbox", "Analyse de tes Téléchargements…");
    try { INBOX = await api("/api/inbox"); } catch (e) { box.innerHTML = empty("info", esc(e.message)); return; }
  }
  $("#inboxDirs").textContent = INBOX.dirs.join(" · ");
  const lqOk = f => $("#inboxLq").checked || !f.file?.lq;
  const matched = INBOX.files.filter(f => f.suggestions.length && lqOk(f));
  $("#nInbox").textContent = matched.length || "";
  $("#nInbox").classList.toggle("hot", matched.length > 0);
  const files = matched;  // les fichiers sans correspondance sont dans « Fichiers non liés »
  updateOrphBadge();
  const hiddenLq = INBOX.files.filter(f => f.suggestions.length && f.file?.lq).length;
  const nOther = unmatchedDownloads().length;
  const toOrphans = nOther ? `<p class="muted inbox-more">${nOther} autre${nOther > 1 ? "s" : ""} fichier${nOther > 1 ? "s" : ""} ne ressemble${nOther > 1 ? "nt" : ""} à aucun son de ta liste : <a href="#" data-tab="orphans">voir dans Fichiers non liés</a> (tu peux les chercher sur SoundCloud).</p>` : "";
  if (!files.length) { box.innerHTML = empty("check", `Rien à importer pour l'instant.${!$("#inboxLq").checked && hiddenLq ? ` <span class="faint">(${hiddenLq} rip(s) / LQ masqué(s))</span>` : ""}`) + toOrphans; return; }
  box.innerHTML = fileTable(files) + toOrphans;
}
/* tableau de fichiers à importer (Inbox, et Téléchargements dans « Fichiers non liés ») */
function fileTable(files, withSc = false) {
  return `<table class="tbl"><thead><tr><th>Fichier</th><th>Qualité</th><th class="c-dur">Taille</th><th>Correspond à</th><th></th></tr></thead><tbody>${files.map(f => `
    <tr data-file="${esc(f.path)}" data-member="${esc(f.member || "")}">
      <td><div class="tt">${esc(f.name)}</div><div class="ta">${f.zip ? `<span class="tag zip">zip</span> ${esc(f.dir)}` : esc(f.dir)} · ${fmtDate(f.mtime * 1000)}</div></td>
      <td>${fileBadge(f.file)}</td>
      <td class="num c-dur">${fmtSize(f.size)}</td>
      <td>${tpickHtml(f)}
        ${f.duplicate_of && BYID.get(f.duplicate_of.id) ? `<div class="act">déjà en local : <a href="#" data-open="${f.duplicate_of.id}">${esc(BYID.get(f.duplicate_of.id).title)}</a></div>` : ""}</td>
      <td class="row-act">${f.zip ? "" : `<button class="btn-icon" data-prev="${esc(f.path)}" aria-label="Écouter">${ic("play")}</button>`}<button class="btn-icon" data-reveal="${esc(f.path)}" aria-label="Afficher dans l'explorateur" title="Afficher dans l'explorateur">${ic("folder")}</button>${withSc ? `<button class="btn sm" data-sc-dl="${esc(tpKey(f))}" title="Chercher ce son sur SoundCloud ou coller son lien, puis l'importer">${ic("search", "sm")}SoundCloud…</button>` : ""}<button class="btn sm" data-hsc-dl="${esc(tpKey(f))}" title="Ce son n'est pas sur SoundCloud : créer sa fiche à la main (pré-remplie depuis ses tags), puis l'importer">Sans SoundCloud…</button><button class="btn btn-primary sm" data-import-row data-lq="${f.file?.lq ? 1 : ""}">Importer</button>${withSc ? ignBtn(f) : ""}</td>
    </tr>`).join("")}</tbody></table>`;
}
/* fichiers ignorés : on ne veut pas les lier (samples, doublons…) ; ils restent récupérables dans la section repliée */
const isIgn = f => (LIB.ignored_files || []).includes(tpKey(f));
const ignBtn = f => `<button class="btn-icon ign-x" data-ign-file="${esc(tpKey(f))}" title="Ignorer ce fichier (il passe dans « Fichiers ignorés », en bas)" aria-label="Ignorer ce fichier">${ic("x")}</button>`;
const unmatchedDownloads = () => INBOX ? INBOX.files.filter(f => !f.suggestions.length && !isIgn(f)) : [];
const visibleOrphans = () => LIB.orphans.map((f, i) => [f, i]).filter(([f]) => !isIgn(f));
function updateOrphBadge() {
  const folder = visibleOrphans().length + (LIB.remixes || []).length, n = folder + unmatchedDownloads().length;
  $("#nOrph").textContent = n || "";
  $("#nOrph").classList.toggle("hot", folder > 0);  // les Téléchargements (samples…) ne « clignotent » pas
}
let IGN_OPEN = false;
function ignoredHtml() {
  const items = [...LIB.orphans.filter(isIgn).map(f => [f, "dossier de sons"]),
                 ...(INBOX ? INBOX.files.filter(isIgn) : []).map(f => [f, f.zip ? `zip · ${f.dir}` : f.dir])];
  if (!items.length) return "";
  return `<details class="ign-sec" ${IGN_OPEN ? "open" : ""}><summary>Fichiers ignorés<b>${items.length}</b></summary>
    <p class="muted orph-d">Tu ne veux pas les lier à un son. Les fichiers ne sont pas touchés ; « Ne plus ignorer » les remet dans la liste.</p>
    ${items.map(([f, where]) => `<div class="list-row"><div class="grow"><div>${esc(f.name)}</div><div class="sub">${esc(where)}</div></div>
      <div class="end">${f.member ? "" : `<button class="btn-icon" data-prev="${esc(f.path)}" aria-label="Écouter">${ic("play", "sm")}</button>`}<button class="btn sm" data-unign-file="${esc(tpKey(f))}">Ne plus ignorer</button></div></div>`).join("")}
  </details>`;
}
document.addEventListener("toggle", e => { if (e.target.classList?.contains("ign-sec")) IGN_OPEN = e.target.open; }, true);

/* ── vue Fichiers non liés ──────────────────────────────── */
async function renderOrphans(loadDownloads = false) {
  const box = $("#orphList");
  if (!INBOX && loadDownloads) {  // les Téléchargements sont analysés à l'ouverture de la vue
    box.innerHTML = orphanTopHtml() + `<div class="orph-h">Dans tes Téléchargements</div>` + empty("inbox", "Analyse de tes Téléchargements…");
    try { INBOX = await api("/api/inbox"); } catch (e) { box.innerHTML = orphanTopHtml() + empty("info", esc(e.message)); return; }
    if (S.tab === "inbox") renderInbox();
  }
  const dl = unmatchedDownloads();
  updateOrphBadge();
  box.innerHTML = orphanTopHtml()
    + `<div class="orph-h">Dans tes Téléchargements<b>${dl.length}</b><small>${INBOX ? esc(INBOX.dirs.join(" · ")) : ""}</small></div>`
    + (!INBOX ? empty("inbox", "Analyse de tes Téléchargements…")
       : dl.length ? `<p class="muted orph-d">Ils ne ressemblent à aucun son de ta liste. Choisis le bon son dans <i>Correspond à</i>, ou <b>SoundCloud…</b> pour le chercher (ou coller son lien) : il est ajouté à ta liste et le fichier importé. La croix ${ic("x", "sm")} les ignore.</p>` + fileTable(dl, true)
       : empty("check", "Rien d'autre dans tes Téléchargements."))
    + ignoredHtml();
}
/* en tête de la vue : les remixes rangés comme versions, puis le dossier de sons */
const orphanTopHtml = () => remixesHtml() + orphanFolderHtml();
/* remixes rangés comme versions (LIB.remixes : la sélection du serveur, la même que l'action) : en tête de la vue,
   seulement s'il y en a. Groupés par son ; « Les sortir des versions… » les renvoie dans la liste ci-dessous. */
/* Ce qu'un remix perd en sortant des versions (même forme que _unfile_losses du serveur) */
const remixLostTxt = l => {
  const bits = [];
  if (l?.mix) bits.push(`nom de mix saisi « ${l.mix} »`);
  if (l?.grid) bits.push(`grille calée à la main (${l.grid.bpm} BPM)`);
  if (l?.key) bits.push(`tonalité corrigée (${fmtKey(l.key)})`);
  return bits.join(", ");
};
function remixesHtml() {
  const list = LIB.remixes || [];
  if (!list.length) return "";
  const groups = new Map();
  for (const r of list) groups.set(r.id, [...(groups.get(r.id) || []), r]);
  const label = r => r.artist ? `${r.artist} - ${r.title}` : r.title, fname = r => r.path.split(/[\\/]/).pop();
  return `<div class="orph-h">Remixes rangés comme versions<b>${list.length}</b></div>
    <p class="muted orph-d">Ces fichiers sont rangés comme autres versions d'un son, mais leur nom porte un crédit de remix que le son n'a pas : ce sont d'autres sons. Sortis des versions, ils reviennent ci-dessous, prêts à être liés à leur propre son SoundCloud. Aucun fichier n'est touché.</p>`
    + [...groups.values()].map(rs => `<section class="dup-card"><div class="dup-h">${BYID.get(rs[0].id) ? `<a href="#" data-open="${rs[0].id}">${esc(label(rs[0]))}</a>` : esc(label(rs[0]))}</div>
      ${rs.map(r => `<div class="dup-file"><span class="dup-role gone" title="Crédit de remix absent du son">${esc(r.credit)}</span>
        <span class="grow dup-name">${esc(fname(r))}</span>
        <button class="btn-icon" data-prev="${esc(r.path)}" aria-label="Écouter ${esc(fname(r))}" title="Écouter">${ic("play")}</button>
        <button class="btn-icon" data-reveal="${esc(r.path)}" aria-label="Afficher dans l'explorateur" title="Afficher dans l'explorateur">${ic("folder")}</button></div>`
        + (remixLostTxt(r.lost) ? `<p class="dup-note warn">Perdu en sortant des versions : ${esc(fname(r))} — ${esc(remixLostTxt(r.lost))}${r.lost?.copy ? " · sa copie AIFF reste sur le disque" : ""}.</p>` : "")).join("")}</section>`).join("")
    + `<div class="dup-foot"><span class="muted">${list.length} fichier${list.length > 1 ? "s" : ""} de ${groups.size} son${groups.size > 1 ? "s" : ""}</span><span class="grow"></span>
      <button class="btn btn-primary sm" id="remixUnfile">Les sortir des versions…</button></div>`;
}
/* Sort les remixes listés des versions, après confirmation. Le serveur recalcule la liste au moment d'agir et ne touche
   qu'aux fichiers confirmés encore concernés ; un fichier disparu entre-temps est signalé, sans bloquer les autres. */
let REMIX_BUSY = false;
async function unfileRemixes(btn) {
  const list = LIB.remixes || [];
  if (!list.length || REMIX_BUSY) return;
  const lines = list.map(r => `• ${r.path.split(/[\\/]/).pop()}  (rangé sous « ${r.title} »)`);
  const shown = lines.slice(0, 14).join("\n") + (lines.length > 14 ? `\n… et ${lines.length - 14} autre(s)` : "");
  const lost = list.filter(r => remixLostTxt(r.lost)).map(r => `• ${r.path.split(/[\\/]/).pop()} : ${remixLostTxt(r.lost)}`);
  const n = (one, many) => list.length > 1 ? many : one;  // singulier ou pluriel
  if (!confirm(`Sortir ${list.length} ${n("remix", "remixes")} des versions :\n\n${shown}`
    + (lost.length ? `\n\n⚠ Réglages perdus avec ces fichiers (à refaire si besoin) :\n${lost.join("\n")}` : "")
    + `\n\nAucun fichier n'est touché : ${n("il passe", "ils passent")} dans Fichiers non liés, et la synchro ne ${n("le", "les")} range plus comme version. ${n("Il sort", "Ils sortent")} de rekordbox.xml jusqu'à ce que tu ${n("le lies à son", "les lies à leur")} propre son.${lost.length ? " Leurs copies AIFF restent sur le disque." : ""}\n\nContinuer ?`)) return;
  REMIX_BUSY = true;
  btn.disabled = true; btn.textContent = "En cours…";
  await act(async () => {
    const r = await api("/api/unfile-remixes", {preview: false, files: list.map(x => ({id: x.id, path: x.path}))});
    const rl = (r.lost || []).filter(x => remixLostTxt(x)).map(x => `${x.name} (${remixLostTxt(x)})`);
    const warn = r.missing.length || r.changed || r.not_shown || rl.length;
    toast(`${r.unfiled} remix${r.unfiled > 1 ? "es" : ""} sorti${r.unfiled > 1 ? "s" : ""} des versions : dans Fichiers non liés`
      + (r.missing.length ? ` · introuvable${r.missing.length > 1 ? "s" : ""}, pas touché${r.missing.length > 1 ? "s" : ""} : ${r.missing.join(", ")}` : "")
      + (r.changed ? ` · ${r.changed} pas touché(s) : changé(s) depuis l'affichage` : "")
      + (r.not_shown ? ` · ${r.not_shown} nouveau(x), pas touché(s) : vérifie la liste` : "")
      + (rl.length ? ` · réglages perdus : ${rl.join(" · ")}` : ""), !!warn);
  });
  REMIX_BUSY = false;
}

/* doublon d'un fichier gardé (f.duplicate, calculé par le serveur) : même mix qu'un fichier lié à un son, de qualité égale
   ou meilleure ; on peut le supprimer */
const orphDups = () => visibleOrphans().filter(([f]) => f.duplicate);
const dupDelBtn = (f, i) => `<button class="btn sm bad" data-orph-del="${i}" title="Supprimer ce fichier : ${esc(f.duplicate.name)} est gardé">Supprimer…</button>`;
function orphanFolderHtml() {
  const list = visibleOrphans();
  const head = `<div class="orph-h">Dans ton dossier de sons<b>${list.length}</b></div>`;
  if (!list.length) return head + `<p class="muted orph-d">Tous les fichiers de ton dossier de sons sont liés à un son${LIB.orphans.length ? " (ou ignorés)" : ""}.</p>`;
  const dups = orphDups();
  const dupBar = dups.length > 1 ? `<div class="dup-foot"><span class="muted">${dups.length} doublons d'un fichier lié (même mix, qualité égale ou meilleure) · ${fmtSize(dups.reduce((s, [f]) => s + f.size, 0))}</span><span class="grow"></span>
      <button class="btn sm bad" id="orphDupDel">Supprimer les ${dups.length} doublons…</button></div>` : "";
  return head + dupBar + `<table class="tbl"><thead><tr><th>Fichier</th><th>Qualité</th><th class="c-dur">Durée</th><th>Ressemble à</th><th></th></tr></thead><tbody>${list.map(([f, i]) => {
    const s = f.suggestion, t = s && BYID.get(s.id), r = f.replaced && BYID.get(f.replaced.id), dup = f.duplicate;
    // même durée que le fichier du son (à 2 s près, mesuré par le serveur) : sans doute le même mix, pas une autre version
    const sameMix = t && f.same_mix;
    const keepOf = `${esc((dup?.ext || "").toUpperCase())}${dup && dup.ext !== f.file?.ext ? "" : " aussi"}`;
    let sug = '<span class="faint">aucun son de ta liste : trouve-le sur SoundCloud →</span>';
    if (r) sug = `ancien fichier de <a href="#" data-open="${r.id}">${esc(r.title)}</a>, remplacé${f.replaced.main ? ` par ${esc(f.replaced.main)}` : ""} : un doublon ${dup ? dupDelBtn(f, i) : `· <a href="#" data-tab="dups">Doublons</a>`}`;
    else if (dup) sug = `doublon : même mix que le fichier de <a href="#" data-open="${dup.id}">${esc(BYID.get(dup.id)?.title || dup.title)}</a> (en ${keepOf}), qui est gardé ${dupDelBtn(f, i)}`;
    else if (t && t.status === "local" && f.remix) sug = `remix (${esc(f.remix)}) : un autre son que <a href="#" data-open="${t.id}">${esc(t.title)}</a>, trouve-le sur SoundCloud →`;
    else if (t) sug = t.status === "local"
      ? `${sameMix ? `même durée que le fichier de <a href="#" data-open="${t.id}">${esc(t.title)}</a> : sans doute le même mix (un doublon)`
                   : `autre version de <a href="#" data-open="${t.id}">${esc(t.title)}</a> ?`} <button class="btn sm" data-alt-link="${esc(f.path)}" data-id="${t.id}">Lier comme version</button>`
      : `<a href="#" data-open="${t.id}">${esc(t.artist)} - ${esc(t.title)}</a> <span class="faint">(${s.score.toFixed(2)})</span> <button class="btn btn-primary sm" data-link="${esc(f.path)}" data-id="${t.id}">Lier</button>`;
    const rb = f.rekordbox ? `<div class="ta" title="${esc(`Venu de ta collection rekordbox : ${f.rekordbox.from || ""}`)}">rekordbox : ${esc([f.rekordbox.artist, f.rekordbox.title].filter(Boolean).join(" - "))}</div>` : "";
    return `<tr><td><div class="tt">${esc(f.name)}</div>${rb}</td><td>${fileBadge(f.file)}</td><td class="num c-dur">${fmtDur(f.duration)}</td><td>${sug}</td>
      <td class="row-act"><button class="btn-icon" data-prev="${esc(f.path)}" aria-label="Écouter">${ic("play")}</button><button class="btn-icon" data-reveal="${esc(f.path)}" aria-label="Afficher dans l'explorateur">${ic("folder")}</button><button class="btn sm" data-sc-orph="${i}" title="Chercher ce son sur SoundCloud ou coller son lien, puis l'ajouter à ta liste">${ic("search", "sm")}SoundCloud…</button><button class="btn sm" data-hsc-orph="${i}" title="Ce son n'est pas sur SoundCloud : créer sa fiche à la main (pré-remplie depuis ses tags), le fichier reste où il est">Sans SoundCloud…</button>${ignBtn(f)}</td></tr>`;
  }).join("")}</tbody></table>`;
}

/* Supprime des doublons (une ligne, ou tous) après confirmation. Le serveur revérifie chaque fichier au moment d'agir :
   toujours non lié, même taille, et toujours doublon du même fichier gardé ; sinon il le garde (compté dans `changed`). */
let DUP_DEL_BUSY = false;
async function deleteOrphDups(list, btn) {
  if (!list.length || DUP_DEL_BUSY) return;
  const size = fmtSize(list.reduce((s, f) => s + f.size, 0)), f0 = list[0];
  const lines = list.map(f => `• ${f.name}  →  gardé : ${f.duplicate.name}`);
  const shown = lines.slice(0, 12).join("\n") + (lines.length > 12 ? `\n… et ${lines.length - 12} autre(s)` : "");
  const what = list.length === 1
    ? `Supprimer définitivement ${f0.name} (${size}) ?\n\nC'est un doublon : même mix que ${f0.duplicate.name}, le fichier de « ${f0.duplicate.title} », qui est gardé.`
    : `Supprimer définitivement ${list.length} doublons (${size}) ?\n\n${shown}\n\nChacun a le même mix qu'un fichier lié, de qualité égale ou meilleure, qui est gardé.`;
  if (!confirm(what + `\n\nSi rekordbox a aussi ${list.length === 1 ? "ce fichier, retire-le" : "ces fichiers, retire-les"} de sa collection. Cette action est irréversible.`)) return;
  DUP_DEL_BUSY = true;
  if (btn) { btn.disabled = true; btn.textContent = "Suppression…"; }
  await act(async () => {
    const r = await api("/api/clean-orphans", {preview: false, dups: true, files: list.map(f => ({path: f.path, size: f.size, keep: f.duplicate.path}))});
    toast(`${r.deleted} doublon${r.deleted > 1 ? "s" : ""} supprimé${r.deleted > 1 ? "s" : ""}` + (r.bytes ? ` · ${fmtSize(r.bytes)} libérés` : "")
      + (r.changed ? ` · ${r.changed} gardé(s) : plus un doublon, ou modifié(s) depuis l'affichage` : "")
      + (r.errors.length ? ` · ${r.errors.length} erreur(s), voir le Journal` : ""), !!(r.errors.length || r.changed));
  });
  DUP_DEL_BUSY = false;
}

/* ── « Correspond à » (Inbox) : champ de recherche parmi les sons manquants ──
   Vide ou inchangé : les suggestions. Sinon, chaque mot tapé doit se trouver dans le titre, l'artiste,
   l'uploader, le label… (comme la recherche principale). Le choix est gardé si la liste se redessine. */
const PICKED = new Map();
const tpLabel = t => `${t.artist} - ${t.title}`;
const tpKey = f => f.path + "|" + (f.member || "");
function tpickHtml(f) {
  const sug = f.suggestions.filter(s => BYID.get(s.id));
  const t = BYID.get(PICKED.get(tpKey(f))) || (sug[0] && BYID.get(sug[0].id));
  const v = t ? esc(tpLabel(t)) : "";
  return `<div class="tp"><input class="tp-in" data-tpick data-key="${esc(tpKey(f))}" data-id="${t ? t.id : ""}" data-sug="${sug.map(s => `${s.id}:${s.score.toFixed(2)}`).join(",")}"
    value="${v}" title="${v}" placeholder="Chercher le son : artiste, titre, remix…" autocomplete="off" spellcheck="false"
    role="combobox" aria-expanded="false" aria-autocomplete="list" aria-controls="tpList" aria-label="Son correspondant">${ic("search", "sm")}</div>`;
}
const tpList = Object.assign(document.createElement("div"), {id: "tpList", className: "tp-list", hidden: true});
tpList.setAttribute("role", "listbox");
document.body.appendChild(tpList);
const TP = {input: null, items: [], active: 0};

function tpRender() {
  const input = TP.input;
  if (!input || !document.contains(input)) return tpClose();
  const sel = BYID.get(+input.dataset.id), q = input.value.trim();
  const sug = new Map((input.dataset.sug || "").split(",").filter(Boolean).map(x => x.split(":")).map(([id, s]) => [+id, +s]));
  const order = [...sug.keys()];
  const pool = LIB.tracks.filter(t => t.status !== "local" && !t.removed);
  const browsing = !q;  // rien de tapé : le son choisi et les suggestions
  const list = (browsing ? [...new Set([sel?.id, ...order])].map(id => BYID.get(id)).filter(Boolean) : pool.filter(t => matchQ(t, q)))
    .sort((a, b) => ((sug.has(a.id) ? order.indexOf(a.id) : 99) - (sug.has(b.id) ? order.indexOf(b.id) : 99))
      || (a.triage - b.triage) || norm(tpLabel(a)).localeCompare(norm(tpLabel(b))));
  TP.items = list.slice(0, 50);
  TP.active = Math.min(TP.active, Math.max(TP.items.length - 1, 0));
  const note = s => `<div class="tp-h">${s}</div>`;
  tpList.innerHTML = (browsing && TP.items.length ? note(order.length ? "Suggestions" : "Son choisi") :!browsing && list.length ? note(`${list.length} son${list.length > 1 ? "s" : ""} manquant${list.length > 1 ? "s" : ""}`) : "")
    + TP.items.map((t, i) => `<div class="tp-o${i === TP.active ? " on" : ""}${sel && t.id === sel.id ? " cur" : ""}" role="option" id="tp-o${i}" data-i="${i}" aria-selected="${i === TP.active}">
        <div class="tp-t">${esc(t.title)}</div>
        <div class="tp-m">${esc(t.artist)}${t.uploader && !norm(t.artist).includes(norm(t.uploader)) ? ` · ${esc(t.uploader)}` : ""}${t.triage ? ' · <span class="lk">like à trier</span>' : t.liked_at && !t.playlists.length ? " · like" : ""}${sug.has(t.id) ? ` · <b>${sug.get(t.id).toFixed(2)}</b>` : ""}</div></div>`).join("")
    + (list.length > TP.items.length ? note(`… et ${list.length - TP.items.length} autres : ajoute un mot pour affiner`) : "")
    + (browsing ? note(`Tape un mot du titre, de l'artiste ou du remix pour chercher parmi les ${pool.length} sons manquants.`)
       : !list.length ? note("Aucun son manquant de ta liste ne correspond.") : "")
    + `<div class="tp-sc" role="option" id="tp-sc">${ic("search", "sm")}<span>Pas dans ta liste ? <b>Chercher ${q ? `« ${esc(q)} » ` : ""}sur SoundCloud</b> ou coller son lien</span></div>`;
  input.setAttribute("aria-expanded", "true");
  input.setAttribute("aria-activedescendant", TP.items.length ? `tp-o${TP.active}` : "");
  tpList.hidden = false;
  tpPlace();
}
function tpPlace() {
  if (!TP.input) return;
  const r = TP.input.getBoundingClientRect(), w = Math.min(Math.max(r.width, 360), innerWidth - 16);
  const bottomLimit = innerHeight - (document.body.classList.contains("playing") ? 86 : 8);
  const below = bottomLimit - r.bottom, above = r.top - 70;
  const up = below < 220 && above > below;
  Object.assign(tpList.style, {left: Math.max(8, Math.min(r.left, innerWidth - w - 8)) + "px", width: w + "px",
    maxHeight: Math.max(140, Math.min(360, (up ? above : below) - 8)) + "px",
    top: up ? "" : r.bottom + 4 + "px", bottom: up ? innerHeight - r.top + 4 + "px" : ""});
}
function tpPick(i) {
  const t = TP.items[i], input = TP.input;
  if (!t || !input) return;
  input.dataset.id = t.id;
  PICKED.set(input.dataset.key, t.id);
  tpClose();
}
function tpClose() {
  const input = TP.input;
  tpList.hidden = true; TP.input = null;
  if (!input) return;
  const t = BYID.get(+input.dataset.id);
  input.value = input.title = t ? tpLabel(t) : "";  // texte tapé sans choix : on revient au son choisi
  input.setAttribute("aria-expanded", "false");
}
function tpOpen(input) {  // le champ se vide : on tape directement ; Échap ou un clic ailleurs remet le choix
  if (TP.input && TP.input !== input) tpClose();
  TP.input = input; TP.active = 0; input.value = ""; tpRender();
}
document.addEventListener("focusin", e => { if (e.target.matches?.("[data-tpick]")) tpOpen(e.target); });
document.addEventListener("pointerdown", e => {  // champ déjà actif mais liste fermée (après un choix)
  if (e.target.matches?.("[data-tpick]") && e.target === document.activeElement && !TP.input) tpOpen(e.target);
});
document.addEventListener("focusout", e => { if (e.target === TP.input) tpClose(); });
document.addEventListener("input", e => { if (e.target === TP.input) { TP.active = 0; tpRender(); } });
document.addEventListener("keydown", e => {
  if (!TP.input && e.target.matches?.("[data-tpick]")
      && (e.key === "ArrowDown" || e.key === "Backspace" || (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey))) {
    tpOpen(e.target);  // le caractère tapé s'inscrit ensuite dans le champ vide
    if (e.key === "ArrowDown" || e.key === "Backspace") e.preventDefault();
    return;
  }
  if (!TP.input || e.target !== TP.input) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (!TP.items.length) return;
    TP.active = (TP.active + (e.key === "ArrowDown" ? 1 : -1) + TP.items.length) % TP.items.length;
    tpRender(); $(".tp-o.on", tpList)?.scrollIntoView({block: "nearest"});
  } else if (e.key === "Enter") {
    e.preventDefault();
    if (TP.items.length) tpPick(TP.active);
    else $(".tp-sc", tpList)?.dispatchEvent(new MouseEvent("mousedown", {bubbles: true, cancelable: true}));  // rien dans ta liste : SoundCloud
  }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); const i = TP.input; tpClose(); i.blur(); }
}, true);
tpList.addEventListener("mousedown", e => {  // garde le focus dans le champ
  e.preventDefault();
  if (e.target.closest(".tp-sc") && TP.input) {  // le son n'est pas dans ta liste : recherche sur SoundCloud
    const input = TP.input, q = input.value.trim();
    const f = INBOX?.files.find(x => tpKey(x) === input.dataset.key);
    tpClose(); input.blur();
    if (f) openScFind(f, "import", q || undefined);
    return;
  }
  const o = e.target.closest(".tp-o");
  if (o) tpPick(+o.dataset.i);
});
addEventListener("scroll", e => { if (TP.input && e.target !== tpList) tpPlace(); }, true);
addEventListener("resize", () => tpPlace());

/* ── détection des nouveaux téléchargements ─────────────── */
const DETECTED = new Map();
let SINCE = null;
const itemKey = f => f.path + "::" + (f.member || "");
async function checkNew() {
  if (SINCE == null || document.hidden) return;
  try {
    const r = await api("/api/inbox?since=" + SINCE);
    SINCE = r.now;
    let added = 0;
    for (const f of r.files) if (!DETECTED.has(itemKey(f))) { DETECTED.set(itemKey(f), f); added++; }
    if (added) { INBOX = null; renderDetect(); if (S.tab === "inbox") renderInbox(); }
  } catch {}
}
function renderDetect() {
  $("#detect").innerHTML = [...DETECTED.entries()].map(([k, f]) => {
    const t = BYID.get(f.suggestions[0]?.id);
    if (!t) return "";
    return `<div class="det" role="status">
      <div class="det-h">${ic("download", "sm")}Nouveau téléchargement</div>
      <div class="det-name">${esc(f.name)} ${f.zip ? `<span class="tag zip">zip · ${esc(f.dir)}</span>` : ""}</div>
      <div class="det-to">→ ${esc(t.artist)} - ${esc(t.title)} ${t.triage ? '<span class="tag like">like</span>' : ""}</div>
      <div class="det-row">${fileBadge(f.file)}<button class="btn sm" data-det-skip="${esc(k)}">Ignorer</button><button class="btn btn-primary sm" data-det-import="${esc(k)}" data-lq="${f.file?.lq ? 1 : ""}">${ic("check", "sm")}Importer</button></div>
    </div>`;
  }).join("");
}
