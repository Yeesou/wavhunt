/* Wavhunt : thème et vue Paramètres */
"use strict";

/* ── thème ──────────────────────────────────────────────── */
const ACCENTS = {
  acid:    {name: "Acid",    hex: "#c6ff3d", hi: "#d6ff75", rgb: "198,255,61"},
  menthe:  {name: "Menthe",  hex: "#3ee6a8", hi: "#7af0c4", rgb: "62,230,168"},
  cyan:    {name: "Cyan",    hex: "#2fd8f5", hi: "#76e6fa", rgb: "47,216,245"},
  glacier: {name: "Glacier", hex: "#8ab4ff", hi: "#b0cbff", rgb: "138,180,255"},
  lavande: {name: "Lavande", hex: "#c4a7ff", hi: "#d9c7ff", rgb: "196,167,255"},
  rose:    {name: "Rose",    hex: "#ff5fa8", hi: "#ff8cc2", rgb: "255,95,168"},
  ambre:   {name: "Ambre",   hex: "#ffc23d", hi: "#ffd477", rgb: "255,194,61"},
  blanc:   {name: "Blanc",   hex: "#f2f2f5", hi: "#ffffff", rgb: "242,242,245"},
};
function applyTheme(accent, density) {
  const a = ACCENTS[accent] || ACCENTS.acid, r = document.documentElement;
  r.style.setProperty("--primary", a.hex); r.style.setProperty("--primary-hi", a.hi); r.style.setProperty("--p-rgb", a.rgb);
  r.classList.toggle("compact", density === "compact");
  store.set("theme", {...a, density});
  if (typeof drawWave === "function") drawWave();
}

/* ── vue Paramètres ─────────────────────────────────────── */
let SETTINGS = null;
const TPL_PRESETS = ["{artist} - {title}", "{title} - {artist}", "{artist} - {title} [{id}]", "{uploader} - {title}"];
const tplExample = tpl => { try { return tpl.replace(/\{(\w+)\}/g, (_, k) => ({artist: "Restricted", title: "Crowd Operator", uploader: "Restricted", id: "1234567"})[k] ?? `{${k}}`) + ".wav"; } catch { return ""; } };
const setRow = (title, desc, ctl) => `<div class="set-row"><div><div class="set-t">${title}</div>${desc ? `<div class="set-d">${desc}</div>` : ""}</div><div class="set-ctl">${ctl}</div></div>`;
const pathCtl = (key, val, placeholder = "") => `<div class="path-ctl"><input type="text" data-set="${key}" value="${esc(val)}" placeholder="${esc(placeholder)}" spellcheck="false" aria-label="${key}">
  ${SETTINGS.can_pick ? `<button class="btn sm" data-pick="${key}">${ic("folder", "sm")}Parcourir…</button>` : ""}
  ${val ? `<button class="btn-icon" data-reveal="${esc(val)}" title="Afficher dans l'explorateur" aria-label="Afficher dans l'explorateur">${ic("ext")}</button>` : ""}</div>`;
const sel = (key, val, opts) => `<select data-set="${key}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(val) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
const rangeCtl = (key, val, min, max) => `<div class="range-ctl"><input type="range" data-set="${key}" min="${min}" max="${max}" step="0.01" value="${val}" aria-label="${key}"><output>${Number(val).toFixed(2)}</output></div>`;

async function renderSettings(refetch = true) {
  const box = $("#settingsBody");
  if (refetch || !SETTINGS) {
    try { SETTINGS = await api("/api/settings"); } catch (e) { box.innerHTML = empty("info", esc(e.message)); return; }
  }
  const c = SETTINGS.config, pick = SETTINGS.can_pick;
  const tokenCtl = () => {
    const exp = SETTINGS.token_expires, env = SETTINGS.token_from_env;
    const input = `<div class="path-ctl"><input type="password" id="tokenIn" placeholder="eyJ…" autocomplete="off" spellcheck="false" aria-label="Token SoundCloud"><button class="btn btn-primary sm" data-token-save>Enregistrer</button></div>`;
    if (SETTINGS.token_configured && tokenExpired(exp))
      return `<div class="set-warn">${ic("info", "sm")}<span>Ton token a expiré ${fmtWhen(exp)}. ${env ? "Mets à jour la variable SC_OAUTH_TOKEN." : "Recolle la valeur actuelle du cookie :"}</span></div>` + (env ? "" : input);
    if (SETTINGS.token_configured)
      return `<div class="token-ok">${ic("check")}Token enregistré${env ? " (variable SC_OAUTH_TOKEN)" : ""}${exp ? `<span class="set-note">· expire ${fmtWhen(exp)}</span>` : ""}${env ? "" : ` <button class="btn sm" data-token-del>Retirer</button>`}</div>`;
    return input;
  };
  box.innerHTML = `<div class="set-wrap">
    <section class="set-card"><h2>Dossiers</h2>
      ${setRow("Dossier des sons", "Là où tes fichiers HQ sont rangés : les DL et les imports y arrivent, et il est scanné pour reconnaître ce que tu as déjà. Les fichiers déjà liés ne sont pas déplacés.", pathCtl("tracks_dir", c.tracks_dir))}
      ${setRow("Dossiers surveillés", "L'Inbox regarde ces dossiers (et les zips dedans) pour trouver les sons que tu viens de télécharger. En général : ton dossier Téléchargements.",
        (c.inbox_dirs.length ? c.inbox_dirs.map((d, i) => `<div class="inbox-dir"><code>${esc(d)}</code><button class="btn-icon" data-reveal="${esc(d)}" title="Afficher" aria-label="Afficher">${ic("folder")}</button><button class="btn-icon" data-inbox-del="${i}" title="Ne plus surveiller" aria-label="Ne plus surveiller">${ic("x")}</button></div>`).join("") : '<div class="set-note">Aucun dossier surveillé : l\'Inbox est désactivée.</div>')
        + (pick ? `<div><button class="btn sm" data-inbox-add>${ic("plus", "sm")}Ajouter un dossier…</button></div>`
                : `<div class="path-ctl"><input type="text" id="inboxNew" placeholder="Chemin complet d'un dossier à surveiller" spellcheck="false"><button class="btn sm" data-inbox-add>${ic("plus", "sm")}Ajouter</button></div>`))}
      ${setRow("Dossier des covers", "Les pochettes téléchargées (500×500 par défaut).", pathCtl("covers_dir", c.covers_dir))}
      ${setRow("Fichier rekordbox.xml", `Vide = dans le dossier des sons. Actuellement : <code>${esc(SETTINGS.xml_effective)}</code>`,
        pathCtl("rekordbox_xml", c.rekordbox_xml, "(par défaut)") + (c.rekordbox_xml ? `<div><button class="btn sm" data-default="rekordbox_xml">Revenir à l'emplacement par défaut</button></div>` : ""))}
      ${pick ? "" : '<div class="set-note" style="padding:0 0 14px">Astuce : dans l\'application (Wavhunt.pyw), un bouton « Parcourir… » ouvre l\'explorateur pour choisir les dossiers.</div>'}
    </section>

    <section class="set-card"><h2>SoundCloud</h2>
      ${setRow("Tes likes", "Lien de ton profil pour suivre tes likes (onglet « Likes à trier »). Vide = pas de likes.",
        `<input type="url" data-set="likes" value="${esc(c.likes)}" placeholder="https://soundcloud.com/ton-pseudo" spellcheck="false">`)}
      ${setRow("Compte SoundCloud (token)", "Facultatif. Sert uniquement au téléchargement automatique des sons qui ont le bouton Download. Le token reste sur ton ordinateur.",
        tokenCtl() + `<details class="howto"><summary>Comment le récupérer ?</summary><ol><li>Ouvre soundcloud.com dans ton navigateur, connecté à ton compte.</li><li>Appuie sur F12, onglet <b>Application</b> (Chrome/Edge) ou <b>Stockage</b> (Firefox) → <b>Cookies</b> → soundcloud.com.</li><li>Copie la valeur de <code>oauth_token</code> (elle commence par <code>eyJ</code>) et colle-la ici. Ne la partage avec personne.</li></ol><p>SoundCloud renouvelle ce token toutes les 24 h : le téléchargement automatique marche tant qu'il est valide. Une fois expiré, recolle la nouvelle valeur avant de synchroniser.</p></details>`)}
      ${setRow("Synchroniser au démarrage", "Lance une synchro à chaque ouverture de l'application.",
        `<label class="switch"><input type="checkbox" data-set="sync_on_start" ${c.sync_on_start ? "checked" : ""}><span class="track"></span><span>${c.sync_on_start ? "Activé" : "Désactivé"}</span></label>`)}
    </section>

    <section class="set-card"><h2>Apparence</h2>
      ${setRow("Couleur principale", "Boutons, sélection, lecteur et forme d'onde. Les couleurs des statuts ne changent pas.",
        `<div class="swatches">${Object.entries(ACCENTS).map(([k, a]) => `<button class="swatch" data-accent="${k}" style="--sw:${a.hex}" aria-pressed="${k === c.ui_accent}"><i></i>${a.name}</button>`).join("")}</div>`)}
      ${setRow("Densité de la liste", "Compacte : lignes plus serrées et petites pochettes, pour voir plus de sons d'un coup.",
        `<div class="seg-ctl">${[["comfortable", "Confortable"], ["compact", "Compacte"]].map(([v, l]) => `<button data-density="${v}" aria-pressed="${v === c.ui_density}">${l}</button>`).join("")}</div>`)}
    </section>

    <section class="set-card"><h2>Fichiers</h2>
      ${setRow("Nom des fichiers", `Pour les sons téléchargés ou importés. Variables : <code>{artist}</code> <code>{title}</code> <code>{uploader}</code> <code>{id}</code>. Exemple : <code>${esc(tplExample(c.filename_template))}</code>`,
        `<input type="text" data-set="filename_template" value="${esc(c.filename_template)}" spellcheck="false" style="font-family:var(--mono)"><div class="presets">${TPL_PRESETS.map(p => `<button class="chip" data-tpl="${esc(p)}" aria-pressed="${p === c.filename_template}">${esc(p)}</button>`).join("")}</div>`)}
      ${setRow("Qualité minimum", "En dessous de ce débit, un fichier compressé (mp3, aac…) est marqué LQ et masqué par défaut dans l'Inbox.",
        sel("lq_kbps", c.lq_kbps, [[128, "Moins de 128 kbps"], [192, "Moins de 192 kbps"], [250, "Moins de 256 kbps (recommandé)"], [320, "Tout ce qui n'est pas en 320 kbps"]]))}
      ${setRow("Covers", "Quelles pochettes télécharger, et en quelle taille.",
        sel("download_covers", c.download_covers, [["all", "Pour tous les sons de la liste"], ["downloaded", "Seulement pour les sons en local"]])
        + sel("cover_size", c.cover_size, [["t500x500", "500 × 500 (léger, suffisant pour rekordbox)"], ["original", "Taille originale"]]))}
      ${setRow("Fichiers non liés", "Les fichiers audio du dossier des sons qui ne sont liés à aucun son : souvent d'anciennes versions remplacées par une meilleure qualité. Wavhunt affiche la liste et les supprime définitivement. Les fichiers liés, les fichiers <b>ignorés</b> (×) et les copies du dossier AIFF ne sont jamais touchés.",
        `<div><button class="btn sm bad" data-clean-orphans>Supprimer…</button></div><div class="set-note">${orphanSettingsNote()}</div>`)}
    </section>

    <section class="set-card"><h2>rekordbox</h2>
      ${setRow("Titre, artiste et cover dans les fichiers", "rekordbox, Serato, Traktor et les CDJ lisent les infos <b>dans le fichier</b>. Beaucoup de fichiers de gates n'en ont pas (WAV sans tag, MP3 au tag vide) : titres vides, pas de pochette. Ce bouton complète titre, artiste, genre, label, lien SoundCloud, tonalité et cover là où ils manquent, dans les WAV, AIFF, MP3 et M4A. Le son n'est pas modifié et le reste des tags (cues Serato, BPM…) est gardé.",
        `<div><button class="btn btn-primary sm" data-write-tags>${ic("check", "sm")}Écrire les tags</button></div>
         <label class="switch"><input type="checkbox" data-set="write_tags" ${c.write_tags ? "checked" : ""}><span class="track"></span><span>Faire pareil pour chaque nouveau fichier (import, liaison, DL)</span></label>
         <div class="set-note">WAV : titre, artiste et album vont aussi dans le bloc INFO, le seul que rekordbox lit pour ce format.</div>`)}
      ${setRow("Dossier AIFF pour rekordbox <span class=\"tag\">covers des WAV</span>", `<b>Pourquoi ?</b> rekordbox et les CDJ n'affichent pas les pochettes des WAV : le format n'a pas de vraie place pour elles, rekordbox les garde seulement dans sa propre base. L'<b>AIFF</b> contient <b>exactement le même son</b> (non compressé, aucune perte : seul l'ordre des octets change) et garde titre, artiste et cover <i>dans le fichier</i>, lus partout (rekordbox, CDJ, Serato, Traktor).<br><br>
        <b>Tes fichiers ne bougent pas.</b> Wavhunt prépare <b>à côté</b> un dossier où chaque WAV est copié en AIFF (vérifié échantillon par échantillon) et les autres formats copiés tels quels, tous avec leurs tags et leur cover. Dans rekordbox, tu importes ensuite le dossier que tu préfères. Il prend autant de place que tes sons.`,
        `${pathCtl("aiff_dir", c.aiff_dir, SETTINGS.aiff_effective)}
         <div><button class="btn btn-primary sm" data-build-aiff>${ic("sync", "sm")}Créer / mettre à jour le dossier AIFF</button></div>
         <label class="switch"><input type="checkbox" data-set="aiff_enabled" ${c.aiff_enabled ? "checked" : ""}><span class="track"></span><span>Le tenir à jour tout seul (synchro, import, DL) et y faire pointer rekordbox.xml</span></label>
         <div class="set-note">Les WAV en 32 bits flottants (illisibles sur CDJ) y sont copiés tels quels.</div>`)}
      ${setRow("Tonalité <span class=\"tag\">OpenKeyScan</span>", `Wavhunt estime la tonalité de chaque fichier avec le modèle d'<a ${ext("https://openkeyscan.com")}>OpenKeyScan</a> : un réseau de neurones entraîné sur de la musique électronique, qui tourne sur ton ordinateur (rien n'est envoyé). Elle va dans <code>rekordbox.xml</code> et, avec <b>Écrire les tags</b> ou pour chaque nouveau fichier, dans le fichier lui-même (tag TKEY, lu par rekordbox, Serato et Traktor).<br><br>
        Une tonalité marquée <b>?</b> est incertaine : vérifie-la à l'oreille et corrige-la dans la fiche du son. Dans rekordbox, décoche <b>KEY</b> dans <i>Préférences → Analyse</i> pour qu'il garde ces tonalités au lieu de recalculer les siennes.`,
        `<label class="switch"><input type="checkbox" data-set="detect_keys" ${c.detect_keys ? "checked" : ""}><span class="track"></span><span>Analyser la tonalité et le BPM des fichiers</span></label>
         <div class="path-ctl"><span class="set-note" style="margin-right:4px">Notation</span>${sel("key_notation", c.key_notation, [["camelot", "Camelot (8A)"], ["classic", "Classique (Am)"], ["openkey", "Open Key (1m)"]])}</div>
         <div class="set-note">${keysStatus()}</div>`)}
      ${setRow("BPM et grille <span class=\"tag\">calés sur le kick</span>", `Sur de la hard techno, l'analyse de rekordbox se cale souvent sur le contretemps (la grille et le phrasing sont décalés d'un demi-temps), met 80 au lieu de 160 ou des BPM « presque entiers » qui dérivent. Wavhunt cale la grille sur l'attaque du kick, avec un BPM exact, et l'écrit dans <code>rekordbox.xml</code> (et le BPM dans le tag TBPM des fichiers). Les sons sans kick régulier (marqués <b>?</b>) gardent la grille de rekordbox.<br><br>
        La grille n'arrive dans rekordbox que par <code>rekordbox.xml</code>, pas par « Import Folder » (un fichier audio ne peut pas la contenir : rekordbox doit alors la calculer, et BPM/Grid ne se décoche pas). Dans le nœud <i>rekordbox xml</i>, clic droit sur une playlist → <b>Import To Collection</b> (ça remplace aussi les infos des sons déjà dans ta collection), décoche <b>KEY</b> (et BPM/Grid si possible) dans <i>Préférences → Analyse</i>, puis analyse pour la forme d'onde et le phrasing. Vérifie sur quelques sons que la grille est restée sur le kick. Le bouton <b>ⓘ</b> du bloc rekordbox (barre latérale) détaille les étapes.`,
        `<label class="switch"><input type="checkbox" data-set="export_grid" ${c.export_grid ? "checked" : ""} ${c.detect_keys ? "" : "disabled"}><span class="track"></span><span>Envoyer BPM et grille à rekordbox</span></label>`)}
      ${setRow("Importer dans rekordbox","Dans rekordbox, <b>Import Folder</b> (menu Fichier → Importer), puis choisis <b>un</b> des deux dossiers : tes fichiers d'origine, ou le dossier AIFF (covers visibles pour les WAV). Titre, artiste et cover viennent des fichiers. Pour les sons déjà dans ta collection : sélectionne-les, clic droit → <i>Reload Tag</i>.",
        `<div class="path-ctl"><code class="path-show">${esc(c.tracks_dir)}</code><button class="btn sm" data-copy-path="${esc(c.tracks_dir)}">${ic("copy", "sm")}Copier</button></div>
         <div class="path-ctl"><code class="path-show">${esc(SETTINGS.aiff_effective)}</code><button class="btn sm" data-copy-path="${esc(SETTINGS.aiff_effective)}">${ic("copy", "sm")}Copier</button></div>`)}
      <details class="set-sub"><summary>Optionnel : tes playlists SoundCloud avec rekordbox.xml</summary>
        ${setRow("Fichier rekordbox.xml", "Pour retrouver tes playlists SoundCloud dans rekordbox : <b>Préférences → Avancé → Base de données → rekordbox xml → Bibliothèque importée</b>, choisis ce fichier, puis dans le nœud <i>rekordbox xml</i>, clic droit sur une playlist → <i>Importer la playlist</i>. Il est réécrit après chaque synchro, import ou liaison.",
          `<div class="path-ctl"><code class="path-show">${esc(SETTINGS.xml_effective)}</code><button class="btn sm" data-copy-path="${esc(SETTINGS.xml_effective)}">${ic("copy", "sm")}Copier</button></div>`)}
        ${setRow("Dossier de playlists", "Nom du dossier qui contient tes playlists SoundCloud dans rekordbox.xml.",
          `<input type="text" data-set="rekordbox_folder" value="${esc(c.rekordbox_folder)}" maxlength="60">`)}
      </details>
    </section>

    <details class="set-card"><summary>Reconnaissance (avancé)</summary>
      ${setRow("Association automatique", "Ressemblance minimum pour lier tout seul un fichier à un son. Plus haut = plus prudent, plus bas = plus de liens automatiques (et d'erreurs).", rangeCtl("match_threshold", c.match_threshold, 0.6, 0.95))}
      ${setRow("Autres versions", "Ressemblance minimum pour rattacher un fichier comme autre version d'un son déjà en local (Extended, Radio Edit…).", rangeCtl("alt_threshold", c.alt_threshold, 0.7, 0.98))}
      <div class="set-row" style="border-top:0;padding-top:0"><div></div><div><button class="btn sm" data-default="match_threshold,alt_threshold">Valeurs par défaut</button></div></div>
    </details>

    <section class="set-card"><h2>Système</h2>
      ${setRow("Version", "", `<span class="num">Wavhunt ${esc(SETTINGS.version)}</span>`)}
      ${setRow("Dossier de données", "Réglages, bibliothèque et caches.", `<div class="path-ctl"><code class="path" style="flex:1">${esc(SETTINGS.data_dir)}</code><button class="btn-icon" data-reveal="${esc(SETTINGS.data_dir)}" title="Afficher" aria-label="Afficher">${ic("ext")}</button></div>`)}
      ${setRow("Journal", "Le fichier à joindre si quelque chose ne marche pas.", `<div class="path-ctl"><code class="path" style="flex:1">${esc(SETTINGS.log_file)}</code><button class="btn-icon" data-reveal="${esc(SETTINGS.log_file)}" title="Afficher" aria-label="Afficher">${ic("ext")}</button></div>`)}
      ${setRow("Réinitialiser l'affichage", "Remet à zéro les filtres, le tri, la vue et le volume. Tes sons et tes réglages ne changent pas.", `<div><button class="btn sm" data-reset-ui>Réinitialiser</button></div>`)}
    </section>
  </div>`;
}

async function buildAiff() {  // dossier AIFF « prêt pour rekordbox » : seulement ce qui a changé depuis la dernière fois
  toast("Préparation du dossier AIFF… la première fois, compte une à deux minutes");
  try {
    const r = await api("/api/aiff-folder", {});
    toast(`Dossier AIFF prêt : ${r.converted} WAV convertis en AIFF, ${r.copied} autres fichiers copiés`
      + (r.linked ? `, ${r.linked} FLAC/Opus reliés sans copie` : "") + (r.uptodate ? `, ${r.uptodate} déjà à jour` : "") + (r.errors ? ` · ${r.errors} erreur(s), voir le Journal` : ""), !!r.errors);
    await load();
    if (S.tab === "settings") renderSettings(true);
  } catch (err) { toast(err.message, true); }
}
function orphanSettingsNote() {
  const all = typeof visibleOrphans === "function" ? visibleOrphans().map(([f]) => f) : (LIB?.orphans || []);
  if (!all.length) return "Aucun fichier non lié pour l'instant.";
  // comme le nettoyage : un fichier repris de rekordbox (ta collection s'en sert) est gardé, sauf s'il a été remplacé
  const rb = all.filter(f => f.rekordbox?.from && !f.replaced), list = all.filter(f => !rb.includes(f));
  const bytes = list.reduce((n, f) => n + (f.size || 0), 0);
  const kept = rb.length ? ` · ${rb.length} gardé${rb.length > 1 ? "s" : ""} (repris de rekordbox)` : "";
  return (list.length ? `${list.length} fichier${list.length > 1 ? "s" : ""} (${fmtSize(bytes)}) à supprimer` : "Rien à supprimer")
    + `${kept} · <a href="#" data-tab="orphans">voir la liste</a>`;
}
function keysStatus() {
  const k = LIB?.keys;
  if (!k) return "";
  if (k.unavailable) return `Indisponible : ${esc(k.unavailable)} (python -m pip install -r requirements.txt, puis relance l'app).`;
  if (!k.enabled) return "Désactivée : seules les tonalités corrigées à la main sont gardées.";
  if (k.running) return `Analyse en cours : ${k.done}/${k.total} fichiers (≈ 1 à 2 s par fichier)…`;
  return k.files ? `${k.files - (k.pending || 0)}/${k.files} fichiers analysés.` : "Aucun fichier à analyser pour l'instant.";
}
async function saveSettings(patch, msg = "Enregistré") {
  try {
    SETTINGS = await api("/api/settings", patch);
    if ("ui_accent" in patch || "ui_density" in patch) applyTheme(SETTINGS.config.ui_accent, SETTINGS.config.ui_density);
    if ("key_notation" in patch) { LIB.config.key_notation = SETTINGS.config.key_notation; renderRows(); if (OPEN) renderDrawer(OPEN); }
    if ("detect_keys" in patch || "export_grid" in patch) await load();
    renderSettings(false);
    if (msg) toast(msg);
    if (Object.keys(patch).some(k => ["tracks_dir", "covers_dir", "inbox_dirs", "likes", "rekordbox_xml"].includes(k))) { INBOX = null; await load(); }
  } catch (e) { toast(e.message, true); renderSettings(false); }
}
async function pickFolder(start) {
  try { return (await api("/api/pick-folder", {start: start || ""})).path; } catch (e) { toast(e.message, true); return null; }
}
$("#settingsBody").addEventListener("click", async e => {
  const el = e.target.closest("[data-pick],[data-inbox-add],[data-inbox-del],[data-accent],[data-density],[data-tpl],[data-default],[data-token-save],[data-token-del],[data-reset-ui],[data-write-tags],[data-copy-path],[data-build-aiff],[data-clean-orphans]");
  if (!el || !SETTINGS) return;
  const d = el.dataset, c = SETTINGS.config;
  if ("copyPath" in d) {
    try { await navigator.clipboard.writeText(d.copyPath); toast("Chemin copié : colle-le dans rekordbox"); }
    catch { prompt("Copie ce chemin :", d.copyPath); }
  } else if ("buildAiff" in d) {
    el.disabled = true;
    await buildAiff();
    el.disabled = false;
  } else if ("writeTags" in d) {
    await writeTags(el);  // même action que le bouton de la barre latérale (app.js)
  } else if ("cleanOrphans" in d) {
    el.disabled = true;
    try {
      const p = await api("/api/clean-orphans", {preview: true});  // liste fraîche : le bouton ne devine rien
      if (!p.files.length) {
        toast(p.busy ? `${p.busy} fichier(s) en cours d'analyse : réessaie quand l'analyse est finie`
                     : "Aucun fichier non lié à supprimer");
        return;
      }
      const shown = p.files.slice(0, 12).map(f => `• ${f.name}`).join("\n");
      const more = p.files.length > 12 ? `\n… et ${p.files.length - 12} autre(s)` : "";
      const kept = [p.ignored ? `${p.ignored} fichier(s) ignoré(s)` : "",
                    p.protected ? `${p.protected} fichier(s) protégé(s)` : "",
                    p.rekordbox ? `${p.rekordbox} repris de rekordbox (ta collection rekordbox s'en sert)` : "",
                    p.busy ? `${p.busy} en cours d'analyse` : ""].filter(Boolean);
      const note = kept.length ? `\n\nConservés : ${kept.join(", ")}.` : "";
      if (!confirm(`Supprimer définitivement ${p.files.length} fichier(s) non lié(s) (${fmtSize(p.bytes)}) ?\n\n`
        + shown + more + note + `\n\nLes copies du dossier AIFF ne sont pas supprimées. Cette action est irréversible.`)) return;
      // seulement les fichiers de cette liste ; le serveur vérifie au moment d'agir qu'ils sont encore non liés
      const r = await api("/api/clean-orphans", {preview: false, files: p.files.map(f => ({path: f.path, size: f.size}))});
      const left = r.changed + r.not_shown;
      toast(`${r.deleted} fichier${r.deleted > 1 ? "s" : ""} supprimé${r.deleted > 1 ? "s" : ""}`
        + (r.bytes ? ` · ${fmtSize(r.bytes)} libérés` : "")
        + (left ? ` · ${left} gardé(s) : lié(s), modifié(s) ou apparu(s) depuis l'aperçu` : "")
        + (r.errors.length ? ` · ${r.errors.length} erreur(s), voir le Journal` : ""), !!r.errors.length);
      await load();
      renderSettings(true);
    } catch (err) { toast(err.message, true); }
    finally { el.disabled = false; }
  } else if ("pick" in d) {
    const p = await pickFolder(c[d.pick] && !c[d.pick].endsWith(".xml") ? c[d.pick] : "");
    if (p) saveSettings({[d.pick]: p});
  } else if ("inboxAdd" in d) {
    const p = SETTINGS.can_pick ? await pickFolder("") : $("#inboxNew")?.value.trim();
    if (p) saveSettings({inbox_dirs: [...c.inbox_dirs, p]}, "Dossier ajouté à l'Inbox");
  } else if ("inboxDel" in d) {
    saveSettings({inbox_dirs: c.inbox_dirs.filter((_, i) => i !== +d.inboxDel)}, "Dossier retiré de l'Inbox");
  } else if ("accent" in d) {
    applyTheme(d.accent, c.ui_density);
    saveSettings({ui_accent: d.accent}, "");
  } else if ("density" in d) {
    applyTheme(c.ui_accent, d.density);
    saveSettings({ui_density: d.density}, "");
  } else if ("tpl" in d) {
    saveSettings({filename_template: d.tpl});
  } else if ("default" in d) {
    saveSettings(Object.fromEntries(d.default.split(",").map(k => [k, SETTINGS.defaults[k]])), "Valeur par défaut remise");
  } else if ("tokenSave" in d || "tokenDel" in d) {
    const token = "tokenSave" in d ? $("#tokenIn").value.trim() : "";
    if ("tokenSave" in d && !token) return toast("Colle d'abord ton token", true);
    if ("tokenDel" in d && !confirm("Retirer le token SoundCloud ? Les DL automatiques s'arrêteront.")) return;
    el.disabled = true;
    try {
      const r = await api("/api/token", {token});
      toast(r.username ? `Connecté à SoundCloud : ${r.username}${r.token_expires ? ` · le token expire ${fmtWhen(r.token_expires)}` : ""}` : "Token retiré");
      await load(); renderSettings();
    } catch (err) { toast(err.message, true); el.disabled = false; }
  } else if ("resetUi" in d) {
    if (!confirm("Remettre à zéro les filtres, le tri, la vue et le volume ?")) return;
    ["state", "volume", "muted", "inboxLq", "noticeDismissed"].forEach(k => { try { localStorage.removeItem("hq:" + k); } catch {} });
    location.reload();
  }
});
$("#settingsBody").addEventListener("change", e => {
  const el = e.target.closest("[data-set]");
  if (!el) return;
  const k = el.dataset.set;
  const v = el.type === "checkbox" ? el.checked : el.type === "range" ? +el.value : el.value.trim();
  saveSettings({[k]: v}, k === "likes" ? (v ? "Likes suivis : ils seront lus à la prochaine synchro" : "Likes désactivés") : "Enregistré");
  if (k === "aiff_enabled" && v) setTimeout(buildAiff, 300);  // activé : on le remplit tout de suite
});
$("#settingsBody").addEventListener("input", e => {
  if (e.target.matches("input[type=range]")) e.target.nextElementSibling.textContent = (+e.target.value).toFixed(2);
});
$("#settingsBody").addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.id === "tokenIn") $("[data-token-save]")?.click();
  if (e.key === "Enter" && e.target.id === "inboxNew") $("[data-inbox-add]")?.click();
});
