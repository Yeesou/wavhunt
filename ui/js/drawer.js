/* Wavhunt : fiche d'un son (panneau de droite) */
"use strict";

/* ── fiche d'un son ─────────────────────────────────────── */
const findBtn = t => `<button class="btn" data-find="${t.id}">${ic("link")}Trouver un fichier…</button>`;
function ctaFor(t, cur = null) {  // cur : la version sélectionnée (écouter, afficher son fichier)
  const q = encodeURIComponent(`${t.artist} ${t.title}`), p = cur ? cur.path : t.local_path;
  if (t.status === "local") return `<button class="btn btn-primary" data-play="${t.id}" data-path="${esc(p)}">${ic("play")}Écouter</button><button class="btn" data-reveal="${esc(p)}">${ic("folder")}Afficher le fichier</button>`;
  if (t.status === "sc_download") return `<a class="btn btn-primary" ${ext(t.url)}>${ic("download")}Download sur SoundCloud</a>${findBtn(t)}`;
  if (t.status === "free_gate") return `<a class="btn btn-primary" ${ext(t.acquire_url)}>${ic("download")}Free DL · ${esc(svcName(t, t.acquire_url))}</a>${findBtn(t)}`;
  if (t.status === "buy") return `<a class="btn btn-primary" ${ext(t.acquire_url)}>${ic("cart")}Acheter · ${esc(svcName(t, t.acquire_url))}${mainStore(t)?.price ? ` · ${esc(mainStore(t).price.text)}` : ""}</a>${findBtn(t)}`;
  return `<a class="btn" ${ext("https://www.beatport.com/search?q=" + q)}>${ic("search")}Beatport</a><a class="btn" ${ext("https://bandcamp.com/search?q=" + q)}>${ic("search")}Bandcamp</a>${findBtn(t)}`;
}
/* son hors SoundCloud : sa page d'origine (Bandcamp, YouTube…) à la place de SoundCloud, ou rien */
const originLink = t => t.page_url ? `<a ${ext(t.page_url)}>${esc(host(t.page_url) || "Lien d'origine")} ${ic("ext", "sm")}</a>` : "";
function acquireText(t) {
  const m = t.match || {};
  const note = t.acquire_note ? `<p class="${t.link_alive === false ? "bad" : "muted"}">${esc(t.acquire_note)}</p>` : "";
  if (t.status === "local") return `<p>${{auto: `Associé automatiquement (score ${(m.score || 0).toFixed(2)}) : vérifie que c'est le bon fichier.`,
    download: "Téléchargé depuis SoundCloud.", import: `Importé${m.original_filename ? ` depuis <span class="faint">${esc(m.original_filename)}</span>` : ""}.`,
    manual: "Lié à la main.", promoted: "Autre version devenue le fichier principal : l'ancien a disparu."}[m.method] || "Fichier lié."}</p>`;
  if (t.status === "sc_download") return `<p>Bouton <b>Download</b> sur SoundCloud. ${LIB.token_configured ? "Il sera téléchargé à la prochaine synchro." : "Clique-le sur SoundCloud : le fichier sera détecté ici."}</p>`;
  if (t.status === "free_gate") return `<p><b>Buy it</b> → DL gratuit contre du support (follow, like, repost, parfois un email). Le fichier ou le zip est détecté dès qu'il arrive.</p>${note}${storeLinks(t)}`;
  if (t.status === "buy") { const p = mainStore(t)?.price;
    return `<p><b>Buy it</b> → store payant${p ? ` : <b>${esc(p.text)}</b>${p.what === "album" ? " pour l'album entier" : p.what === "sortie" ? " pour la sortie (WAV)" : ""}${p.from ? ", prix minimum : tu peux payer plus pour soutenir l'artiste" : ""}` : svcName(t, t.acquire_url) === "Beatport" ? " (Beatport ne donne pas ses prix aux applis)" : ""}.</p>${note}${storeLinks(t)}`; }
  return t.acquire_note ? `${note}${storeLinks(t)}` : `<p>Pas de Buy it ni de lien de DL : cherche ailleurs ou écris à l'artiste.</p>`;
}
/* Fiche d'un son hors SoundCloud : modifiable à tout moment (celle d'un son SoundCloud reste en lecture seule).
   Artiste, titre, genre, label, année, lien d'origine ; cover conservée, prise au fichier, image du disque ou aucune.
   La cover n'est copiée par le serveur qu'à l'enregistrement : un choix « image » sans chemin est refusé ici. */
const hscInput = (id, label, v, extra = "") =>
  `<label class="hsc-f"><span>${label}</span><input id="${id}" type="text" value="${esc(v || "")}" autocomplete="off" spellcheck="false" ${extra}></label>`;
function hscFiche(t) {
  const cp = t.cover_path, coverName = cp ? cp.split(/[\\/]/).pop() : "";
  const keep = cp ? `<label class="hsc-opt"><input type="radio" name="dCover" id="dCovKeep" value="keep" checked><span>Garder la cover actuelle${coverName ? ` <span class="faint">${esc(coverName)}</span>` : ""}</span></label>` : "";
  return `<form id="dHscForm" class="d-hsc-form">
    <div class="hsc-grid">
      ${hscInput("dArtist", "Artiste", t.artist, "required")}
      ${hscInput("dTitle", "Titre", t.title, "required")}
      ${hscInput("dGenre", "Genre", t.genre)}
      ${hscInput("dLabel", "Label", t.label)}
      ${hscInput("dYear", "Année", (t.release_date || "").slice(0, 4), 'inputmode="numeric" pattern="\\d{4}" maxlength="4" placeholder="AAAA" title="4 chiffres, par exemple 2021"')}
      ${hscInput("dUrl", "Lien d'origine", t.source_url || "", 'placeholder="https://… (Bandcamp, YouTube…), facultatif"')}
    </div>
    <fieldset class="hsc-cover"><legend>Cover</legend>
      ${keep}
      <label class="hsc-opt${t.local_path ? "" : " off"}"><input type="radio" name="dCover" id="dCovFile" value="file"${t.local_path ? "" : " disabled"}><span>Celle du fichier${t.local_path ? "" : ' <span class="faint">(pas encore de fichier)</span>'}</span></label>
      <label class="hsc-opt"><input type="radio" name="dCover" id="dCovImage" value="image"><span>Une image de mon disque</span></label>
      <div class="hsc-img"><input id="dImg" type="text" placeholder="Chemin de l'image (JPEG, PNG, WebP)" aria-label="Chemin de l'image" spellcheck="false">
        ${LIB.can_pick ? `<button class="btn sm" type="button" id="dPick">${ic("folder", "sm")}Parcourir…</button>` : ""}</div>
      <label class="hsc-opt"><input type="radio" name="dCover" id="dCovNone" value="none"${cp ? "" : " checked"}><span>Aucune</span></label>
    </fieldset>
    <div class="hsc-act"><span class="bad" id="dErr" aria-live="polite"></span><span class="grow"></span>
      <button class="btn btn-primary sm" type="submit" id="dSave">Enregistrer la fiche</button></div>
  </form>
  <div class="btns" style="margin-top:14px"><button class="btn sm" type="button" data-hsc-link="${t.id}">${ic("link", "sm")}Lier à SoundCloud…</button><button class="btn sm" type="button" data-hsc-remove="${t.id}">${ic("x", "sm")}Retirer de ma liste</button></div>
  <p class="set-note">La fiche est saisie à la main : la synchro ne la modifie jamais. « Retirer de ma liste » demande confirmation : la fiche saisie et les réglages des versions (noms de mix, grilles, tonalités corrigées) sont perdus ; les fichiers restent dans ton dossier de sons et la cover copiée est conservée.</p>`;
}
async function saveHsc(t, form) {
  const val = id => ($("#" + id)?.value || "").trim();
  const err = $("#dErr"), go = $("#dSave");
  const cover = form.querySelector("input[name=dCover]:checked")?.value || "keep";
  if (cover === "image" && !val("dImg")) { err.textContent = "Choisis l'image, ou une autre option de cover."; return; }
  const body = {id: t.id, artist: val("dArtist"), title: val("dTitle"), genre: val("dGenre"), label: val("dLabel"),
    year: val("dYear"), source_url: val("dUrl"), cover, ...(cover === "image" ? {image: val("dImg")} : {})};
  go.disabled = true; go.textContent = "Enregistrement…"; err.textContent = "";
  try { await api("/api/hors-sc-update", body); }
  catch (ex) { err.textContent = ex.message; go.disabled = false; go.textContent = "Enregistrer la fiche"; return; }
  toast("Fiche enregistrée");
  INBOX = null;
  try { await load(); } catch {}
}
/* « Retirer de ma liste » : l'aperçu du serveur d'abord (ce qui est perdu, ce qui reste), puis l'action recalculée. */
async function removeHorsSc(t) {
  let p;
  try { p = await api("/api/hors-sc-remove", {id: t.id}); }
  catch (e) { return toast(e.message, true); }
  const l = p.lost || {};
  const lost = [["Artiste", l.artist], ["Titre", l.title], ["Genre", l.genre], ["Label", l.label], ["Année", l.year],
    ["Lien d'origine", l.source_url], ["Notes", l.notes]].filter(([, v]) => v).map(([k, v]) => `• ${k} : ${v}`).join("\n");
  const vd = [];
  if (l.grid) vd.push(`• Grille calée à la main de la principale : ${l.grid.bpm} BPM`);
  if (l.key) vd.push(`• Tonalité corrigée de la principale : ${fmtKey(l.key)}`);
  for (const v of l.versions || []) {
    const bits = [];
    if (v.mix) bits.push(`nom de mix saisi « ${v.mix} »`);
    if (v.grid) bits.push(`grille calée à la main ${v.grid.bpm} BPM`);
    if (v.key) bits.push(`tonalité corrigée ${fmtKey(v.key)}`);
    if (bits.length) vd.push(`• ${v.name} : ${bits.join(", ")}`);
  }
  const size = f => f.size ? ` (${fmtSize(f.size)})` : "";
  const files = p.remain.files.map(f => `• ${f.name}${f.exists ? size(f) : " (introuvable sur le disque)"}`).join("\n");
  const cover = p.remain.cover ? `\nSa cover copiée reste dans le dossier des covers (${p.remain.cover.name}${size(p.remain.cover)}).` : "";
  const copies = p.remain.copies?.length
    ? "\nSes copies du dossier AIFF restent aussi sur le disque :\n"
      + p.remain.copies.map(c => `• ${c.name}${c.exists ? size(c) : " (introuvable sur le disque)"}`).join("\n")
    : "";
  if (!confirm(`Retirer « ${p.name} » de ta liste ?\n\nLa fiche saisie est perdue :\n${lost || "• (vide)"}`
    + (vd.length ? `\n\nRéglages des versions perdus :\n${vd.join("\n")}` : "")
    + `\n\nAucun fichier n'est supprimé : ils restent dans ton dossier de sons et repassent dans « Fichiers non liés » :\n${files || "• aucun fichier lié"}${cover}${copies}`
    + `\n\nC'est définitif : pour le retrouver dans ta liste, il faudra recréer le son ou lier le fichier.`)) return;
  closeDrawer();
  await act(() => api("/api/hors-sc-remove", {id: t.id, preview: false}),
    r => `Retiré de ta liste : « ${r.name} » (fichiers et cover conservés)`);
}
/* path : fichier de la version à sélectionner (clic sur sa ligne) ; sans : la même version si le son est déjà ouvert,
   sinon la principale */
function renderDrawer(id, path) {
  const t = BYID.get(id);
  if (!t) return closeDrawer();
  if (path !== undefined) OPEN_V = path;
  else if (OPEN !== id) OPEN_V = null;
  OPEN = id;
  const cur = (t.versions || []).find(v => v.path === openPath(t)) || null;  // version sélectionnée
  const alt = cur && !cur.main ? cur : null;
  const d = $("#drawer");
  const q = encodeURIComponent(`${t.artist} ${t.title}`);
  const flags = [t.ignored && "Ignoré", t.removed && "Retiré des playlists", t.sc_unavailable && "Indispo sur SoundCloud"].filter(Boolean);
  d.innerHTML = `
    <div class="d-top"><button class="btn-icon" data-close aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <div class="d-hero">
      <img ${coverSrc(t, true)} alt="">
      <div>
        ${stPill(t)}
        <h2>${esc(t.title)}</h2>
        <div class="d-artist">${esc(t.artist)}</div>
        <div class="d-links">${t.hors_sc ? originLink(t) : `<a ${ext(t.url)}>SoundCloud ${ic("ext", "sm")}</a>`}${t.uploader ? `<span>posté par <a ${ext(t.uploader_url)}>${esc(t.uploader)}</a></span>` : ""}${t.liked_at ? `<span style="color:var(--c-like)">♥ liké le ${fmtDate(t.liked_at)}</span>` : ""}</div>
        ${flags.length ? `<div class="d-links">${flags.map(f => `<span class="tag">${f}</span>`).join("")}</div>` : ""}
      </div>
    </div>
    <div class="d-cta">${ctaFor(t, cur)}</div>

    <section class="d-sec"><h3>Récupération</h3>
      ${acquireText(t)}
      ${t.status !== "local" ? `<div class="search-links">Chercher : <a ${ext("https://www.beatport.com/search?q=" + q)}>Beatport</a> · <a ${ext("https://bandcamp.com/search?q=" + q)}>Bandcamp</a> · <a ${ext("https://www.google.com/search?q=" + q + "+free+download")}>Google</a></div>` : ""}
      <div id="cands"></div>
    </section>

    <section class="d-sec"><h3>Fichier local</h3>
      ${alt ? `
        <p class="muted">Version sélectionnée : <b>${esc(alt.name)}</b></p>
        <div class="path">${esc(alt.path)}</div>
        <div class="btns" style="align-items:center">${fileBadge(alt.file)}<span class="num">${fmtSize(alt.file?.size)}</span>${alt.duration ? `<span class="num">${fmtDur(alt.duration)}</span>` : ""}</div>
        <h3 style="margin-top:18px">Fichier principal</h3>` : ""}
      ${t.local_path ? `
        <div class="path">${esc(t.local_path)}</div>
        <div class="btns" style="align-items:center">${fileBadge(t.file)}<span class="num">${fmtSize(t.file?.size)}</span>${t.file?.duration ? `<span class="num">${fmtDur(t.file.duration)}</span>` : ""}</div>
        <div class="btns"><button class="btn sm" data-find="${t.id}">${ic("link", "sm")}Changer…</button><button class="btn sm" data-unlink="${t.id}">${ic("unlink", "sm")}Délier</button></div>`
      : `${t.missing_file ? `<p class="bad">Fichier introuvable : <span class="path">${esc(t.missing_file)}</span></p>` : '<p class="muted">Pas encore de fichier.</p>'}`}
    </section>
    ${versionsSection(t)}
    ${(cur?.path || t.local_path) ? keySection(t, cur) : ""}

    ${t.hors_sc ? `<section class="d-sec"><h3>Fiche <span class="plt hsc">hors SoundCloud</span></h3>
      <p class="muted" style="margin-top:0">Ajouté à la main le ${fmtDate(t.first_seen || t.created_at)}.</p>
      ${hscFiche(t)}
    </section>` : `<section class="d-sec"><h3>Infos</h3>
      <dl class="meta">
        <dt>Titre SC</dt><dd>${esc(t.name)}</dd>
        <dt>Playlists</dt><dd>${t.playlists.map(p => esc(plTitle(p))).join(", ") || (t.manual ? '<span class="plt off">hors playlists</span>' : "—")}</dd>
        ${t.manual ? `<dt>Ajouté</dt><dd>à la main, le ${fmtDate(t.manual_at)}${offPl(t) ? `<div class="btns" style="margin-top:8px"><button class="btn sm" data-forget="${t.id}" title="Retire ce son de ta liste ; le fichier reste dans ton dossier de sons">${ic("x", "sm")}Retirer de ma liste</button></div>` : ""}</dd>` : ""}
        <dt>Durée</dt><dd>${fmtDur(t.duration || t.file?.duration)}</dd>
        <dt>Genre</dt><dd>${esc(t.genre || "—")}</dd>
        <dt>Label</dt><dd>${esc(t.label || "—")}</dd>
        <dt>Upload</dt><dd>${fmtDate(t.created_at)}</dd>
        <dt>Écoutes</dt><dd>${fmtNum(t.plays)} · ${fmtNum(t.likes)} likes</dd>
        ${t.tags ? `<dt>Tags</dt><dd>${esc(t.tags)}</dd>` : ""}
        <dt>Cover</dt><dd>${t.cover_path ? `<a href="#" data-reveal="${esc(t.cover_path)}">${esc(t.cover_path.split(/[\\/]/).pop())}</a>` : '<span class="faint">pas téléchargée</span>'}</dd>
      </dl>
    </section>`}

    <section class="d-sec"><h3>Notes</h3>
      <textarea id="notes" placeholder="ex : demandé à l'artiste, acheté sur Bandcamp, version extended ailleurs…">${esc(t.notes || "")}</textarea>
      ${t.liked_at && !t.playlists.length && !t.local_path ? `<label class="chk opt"><input type="checkbox" id="want" ${t.wanted ? "checked" : ""}> Je le veux (sinon il reste dans les likes à trier)</label>` : ""}
      <label class="chk opt"><input type="checkbox" id="ign" ${t.ignored ? "checked" : ""}> Ignorer ce son (je n'en veux pas / je l'ai ailleurs)</label>
    </section>`;
  d.hidden = false;
  $("#notes").addEventListener("change", e => update(t.id, {notes: e.target.value}, "Note enregistrée"));
  $$("#drawer .mix-in").forEach(wireMix);
  $("#keySel")?.addEventListener("change", e => setKey(t.id, e.target.value || null, cur?.path || null));
  wirePassage(t, cur);
  $("#ign").addEventListener("change", e => update(t.id, {ignored: e.target.checked}));
  $("#want")?.addEventListener("change", e => setWanted(t.id, e.target.checked));
  const form = $("#dHscForm");
  if (form) {
    form.addEventListener("submit", e => { e.preventDefault(); saveHsc(t, form); });
    form.addEventListener("input", e => {
      if (e.target.id === "dImg") { const r = form.querySelector('input[name=dCover][value=image]'); if (r) r.checked = true; }
    });
    form.addEventListener("click", async e => {
      if (!e.target.closest("#dPick")) return;
      try {
        const r = await api("/api/pick-image", {});
        if (r.path) { $("#dImg").value = r.path; form.querySelector('input[name=dCover][value=image]').checked = true; }
      } catch (err) { toast(err.message, true); }
    });
  }
  $$("tr.sel").forEach(r => r.classList.remove("sel"));
  $$(`tr[data-id="${id}"]`).forEach(r => { if (r.dataset.path === undefined || r.dataset.path === openPath(t)) r.classList.add("sel"); });
}
function closeDrawer() { OPEN = OPEN_V = null; $("#drawer").hidden = true; $$("tr.sel").forEach(r => r.classList.remove("sel")); }

/* ── versions d'un son : une ligne par fichier (t.versions, la principale d'abord) ──────────────────────────────
   Nom du mix modifiable (vide : la devinette reprend), à nommer, durée, Écouter, Principale, « Ce n'est pas une
   version… ». Montrée dès qu'il y a un choix à faire : plusieurs versions, ou des versions sans fichier principal. */
const MIX_STATE = {unnamed: "unnamed", named: "named"};  // état du nom de mix d'une version (versions.UNNAMED, NAMED)
const mixShown = v => v.mix_default ? "" : v.mix || "";  // l'« Original Mix » par défaut reste en filigrane
function versionsSection(t) {
  const vs = t.versions || [];
  if (!(vs.length > 1 || (vs.length && !vs[0].main))) return "";
  const cur = openPath(t);
  return `<section class="d-sec ver-sec"><h3>Versions <span class="faint num">${vs.length}</span></h3>${vs.map(v => {
    const file = v.path.split(/[\\/]/).pop(), dur = rowDur({t, v});
    return `<div class="ver-row${v.path === cur ? " sel" : ""}" title="${esc(file)}">
      <div class="grow">
        <div class="mix-line"><input class="mix-in" type="text"${LIB.mix_max ? ` maxlength="${LIB.mix_max}"` : ""} spellcheck="false" value="${esc(mixShown(v))}" placeholder="${esc(v.guess || "Nom du mix")}" data-mix-id="${t.id}" data-mix-path="${esc(v.path)}" aria-label="Nom du mix de ${esc(file)}" title="Nom du mix (vide : celui deviné d'après le nom du fichier). Entrée pour valider, Échap pour annuler.">${v.state === MIX_STATE.unnamed ? '<span class="tag unnamed" title="Mix introuvable dans le nom du fichier : donne-lui un nom">à nommer</span>' : ""}</div>
        <div class="sub">${esc(v.name)} · ${dur ? fmtDur(dur) : "—"} · ${fileBadge(v.file)}</div>
      </div>
      <div class="end">
        <button class="btn-icon" data-play="${t.id}" data-path="${esc(v.path)}" aria-label="Écouter ${esc(v.name)}" title="Écouter">${ic("play", "sm")}</button>
        ${v.main ? '<span class="tag">principale</span>' : `<button class="btn sm" data-alt-main="${esc(v.path)}" data-id="${t.id}" title="En faire la version principale : elle prend le titre nu du son">Principale</button><button class="btn sm" data-alt-remove="${esc(v.path)}" data-id="${t.id}" title="Un remix, l'edit d'un autre DJ : le fichier retourne dans Fichiers non liés">Ce n'est pas une version…</button>`}
      </div></div>`; }).join("")}
    <p class="set-note">« Ce n'est pas une version… » : pour un remix ou l'edit d'un autre DJ, qui est un autre son. Le fichier retourne dans Fichiers non liés, sans être déplacé ni supprimé, et la synchro ne le rattache plus à ce son.</p>
  </section>`;
}
function wireMix(inp) {
  inp.addEventListener("change", () => saveMix(+inp.dataset.mixId, inp.dataset.mixPath, inp.value));
  inp.addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); inp.blur(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); inp.value = inp.defaultValue; inp.blur(); }  // la fiche reste ouverte
  });
}
/* nom du mix de la version `path` du son `id`, envoyé tel quel : le serveur le nettoie (versions.clean_mix), ne change
   rien si c'est le même nom, et vérifie que le fichier est bien une version */
async function saveMix(id, path, mix) {
  const v = (BYID.get(id)?.versions || []).find(x => x.path === path);
  if (!v || mix === mixShown(v)) return;
  await act(() => api("/api/version-mix", {id, path, mix}),
    r => r.version?.state === MIX_STATE.named ? `Mix nommé : ${r.version.name}` : `Nom du mix effacé${r.version ? ` : ${r.version.name}` : ""}`);
  const nv = (BYID.get(id)?.versions || []).find(x => x.path === path);
  if (nv && PLAYING?.id === id && PLAYING.path === path) $("#plTitle").textContent = nv.name;  // le lecteur suit
}
/* « Ce n'est pas une version… » : l'aperçu du serveur (il ne touche à rien et dit ce qui sera perdu : nom de mix saisi,
   grille calée à la main, tonalité corrigée, lien avec la copie AIFF), une confirmation qui le montre, puis l'action,
   que le serveur recalcule */
async function notVersion(id, path) {
  let p;
  try { p = await api("/api/not-version", {id, path}); } catch (e) { return toast(e.message, true); }
  const lost = [p.mix && `• le nom de mix saisi « ${p.mix} » ;`,
                p.grid && `• la grille calée à la main (${p.grid.bpm} BPM, premier temps à ${Math.round((p.grid.inizio || 0) * 1000)} ms) ;`,
                p.key && `• la tonalité corrigée (${fmtKey(p.key)}) ;`,
                p.copy && `• le lien avec sa copie du dossier AIFF (${p.copy.split(/[\\/]/).pop()}) : la copie reste dans le dossier AIFF.`].filter(Boolean);
  const redo = [p.mix && "retaper son nom de mix", p.grid && "recaler sa grille", p.key && "refaire sa tonalité"].filter(Boolean);
  if (!confirm(`« ${p.name} » n'est pas une version de « ${p.title} » ?\n\nUn remix, ou l'edit d'un autre DJ, est un autre son. `
    + `Ce fichier sort des versions de ce son et retourne dans Fichiers non liés, d'où tu peux l'importer comme un son à part. `
    + `Le fichier n'est ni déplacé ni supprimé, et la synchro ne le rattachera plus à ce son.\n\n`
    + (lost.length ? `Perdu :\n${lost.join("\n")}\n\n` : "")
    + `C'est définitif : pour en refaire une version de ce son, il faudra lier ce fichier de nouveau`
    + (redo.length ? ` et ${redo.join(", ")}.` : "."))) return;
  await act(() => api("/api/not-version", {id, path, preview: false}), "Sorti des versions : le fichier est dans Fichiers non liés");
}

/* ── tonalité : affichage, origine, correction à la main ──
   `cur` : la version ouverte dans la fiche (null : la principale) : tonalité, grille et correction portent sur elle. */
function keySection(t, cur = null) {
  const vp = cur ? cur.path : t.local_path;
  const k = cur ? cur.key : t.key, ks = LIB.keys || {};
  let info;
  if (!k) info = ks.unavailable ? `<p class="muted">Analyse indisponible : ${esc(ks.unavailable)}.</p>`
    : !ks.enabled ? '<p class="muted">Analyse désactivée (Paramètres › rekordbox).</p>' : '<p class="muted">Pas encore analysé : l\'analyse tourne en tâche de fond.</p>';
  else if (!k.camelot) info = `<p class="bad">${esc(k.error || "Analyse impossible")}</p>`;
  else if (k.src === "manual" || k.src === "rekordbox") info = `<p class="muted">${k.src === "manual" ? "Corrigée à la main" : "Reprise de rekordbox"}${k.auto ? ` · l'analyse donnait ${esc(fmtKey(k.auto))} (${esc(keyClassic(k.auto))})` : ""}.</p>`;
  else info = `<p class="${keyUnsure(k) ? "warn" : "muted"}">Analyse OpenKeyScan · confiance ${Math.round(k.conf * 100)} %${keyUnsure(k)
      ? ` : <b>incertaine</b>, vérifie à l'oreille. 2e choix : ${esc(fmtKey(k.second))} (${esc(keyClassic(k.second))}).` : "."}</p>`;
  const tagNote = k?.tag && k.tag !== k.camelot ? `<p class="muted">Le fichier contenait déjà une tonalité : <b>${esc(fmtKey(k.tag))}</b> (${esc(keyClassic(k.tag))}), écrite par l'artiste, le label ou un autre logiciel. <button class="btn sm" data-key-use="${esc(k.tag)}" data-id="${t.id}" data-path="${esc(vp || "")}">Utiliser celle-ci</button></p>` : "";
  const chosen = k?.src === "manual" || k?.src === "rekordbox";  // corrigée ici ou reprise de rekordbox
  const opt = c => `<option value="${c}" ${chosen && k.camelot === c ? "selected" : ""}>${esc(fmtKey(c))}${LIB.config.key_notation === "classic" ? ` · ${c}` : ` · ${keyClassic(c)}`}</option>`;
  const alts = (t.versions || []).filter(v => v.path !== vp && v.key?.camelot);  // tonalité des autres versions
  const g = cur ? cur.grid : t.grid, gAuto = cur ? cur.grid_auto : t.grid_auto, gErr = cur ? cur.grid_error : t.grid_error;
  const sent = LIB.config.export_grid ? " Envoyée à rekordbox par rekordbox.xml." : "";
  const first = g ? `premier temps à <span class="num">${(g.inizio * 1000).toFixed(0)} ms</span> (temps ${g.battito} de la mesure)` : "";
  const gridBtn = vp && (g || gErr) ? `<div class="btns" style="margin-top:10px"><button class="btn sm${g && g.sure ? "" : " btn-primary"}" data-grid="${t.id}" data-grid-path="${esc(vp)}">${ic("play", "sm")}${g && g.src === "manual" ? "Modifier la grille" : g && g.sure ? "Vérifier la grille à l'écoute" : "Caler la grille à l'écoute"}</button></div>` : "";
  const tempo = g ? `<dl class="meta" style="margin-top:14px">
      <dt>BPM</dt><dd><b class="num" style="color:var(--fg);font-size:14px">${esc(fmtBpm(g.bpm))}</b></dd>
      <dt>Grille</dt><dd>${g.src === "manual" || g.src === "rekordbox"
        ? `<b>${g.src === "manual" ? "calée à la main" : "reprise de rekordbox"}</b> : ${first}${g.markers > 1 ? `, ${g.markers} marqueurs (tempo qui change)` : ""}.${gAuto ? ` L'analyse donnait ${esc(fmtBpm(gAuto.bpm))} BPM.` : ""}${g.src === "rekordbox" ? " Renvoyée telle quelle par rekordbox.xml." : sent}`
        : g.sure ? `calée sur le kick : ${first}, écart moyen <span class="num">${(g.res_ms ?? 0).toFixed(1)} ms</span>.${sent}`
        : `<span class="warn">kick pas assez régulier (écart moyen ${(g.res_ms ?? 0).toFixed(1)} ms) : la grille de rekordbox est gardée. Tu peux la caler toi-même à l'écoute.</span>`}</dd></dl>${gridBtn}`
    : gErr ? `<p class="muted">Grille : ${esc(gErr)}.</p>${gridBtn}` : "";
  return `<section class="d-sec"><h3>Tonalité et tempo</h3>
    <div class="key-row">${keyBadge(k, true)}${k?.camelot ? `<span class="num">${esc(keyAll(k.camelot))}</span>` : ""}</div>
    ${info}${tagNote}
    <label class="key-fix">Corriger <select id="keySel" aria-label="Corriger la tonalité">
      <option value="" ${!chosen ? "selected" : ""}>${k?.auto || (k?.src === "auto" && k.camelot) ? `Analyse (${esc(fmtKey(k.auto || k.camelot))})` : "Analyse automatique"}</option>
      <optgroup label="Mineures (A)">${CAMELOT.slice(0, 12).map(opt).join("")}</optgroup>
      <optgroup label="Majeures (B)">${CAMELOT.slice(12).map(opt).join("")}</optgroup></select></label>
    ${alts.length ? `<div class="set-note">Autres versions : ${alts.map(v => `${esc(v.path.split(/[\\/]/).pop())} → <b>${esc(fmtKey(v.key.camelot))}</b>`).join(" · ")}</div>` : ""}
    ${tempo}
    ${k && LIB.keys?.enabled && !LIB.keys.unavailable ? passageBlock(t, cur) : ""}
  </section>`;
}
async function setKey(id, key, path = null) {
  try {
    const r = await api("/api/track", {id, key, ...(path ? {path} : {})});
    Object.assign(BYID.get(id), r.track);
    renderRows(); if (OPEN === id) renderDrawer(id);
    toast(key ? `Tonalité corrigée : ${fmtKey(key)} (${keyClassic(key)})` : "Tonalité : retour à celle de l'analyse");
  } catch (e) { toast(e.message, true); }
}

async function loadCandidates(id) {
  const box = $("#cands");
  box.innerHTML = '<p class="muted">Recherche dans ton dossier de sons et tes Téléchargements…</p>';
  box.scrollIntoView({block: "nearest", behavior: "smooth"});
  try {
    const {files} = await api(`/api/candidates?id=${id}`);
    box.innerHTML = `<h3 style="margin-top:16px">Fichiers ressemblants</h3>` + (files.length ? files.map(f => `
      <div class="list-row"><div class="grow"><div>${esc(f.name)}</div>
        <div class="sub">${f.kind === "inbox" ? (f.zip ? `<span class="tag zip">zip</span> ${esc(f.dir)}` : esc(f.dir)) : "dossier de sons"} · ${fileBadge(f.file)} · ${fmtSize(f.size)} · score ${f.score.toFixed(2)}</div></div>
        <div class="end">${f.zip ? "" : `<button class="btn-icon" data-prev="${esc(f.path)}" aria-label="Écouter">${ic("play", "sm")}</button>`}
          ${f.kind === "inbox" ? `<button class="btn btn-primary sm" data-import="${esc(f.path)}" data-member="${esc(f.member || "")}" data-id="${id}" data-lq="${f.file?.lq ? 1 : ""}">Importer</button>`
                               : `<button class="btn btn-primary sm" data-link="${esc(f.path)}" data-id="${id}">Lier</button>`}</div></div>`).join("")
      : '<p class="muted">Aucun fichier ressemblant dans ton dossier de sons ni dans tes Téléchargements.</p>');
  } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
}

/* ── tonalité d'un passage : présélection de la mélodie, puis l'utilisateur ajuste sur la forme d'onde ──
   Comme le reste de la section : porte sur la version ouverte dans la fiche (`vp`). */
let PSG = null;  // {id, path, passages, result, busy}
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function parseMmss(v) {
  const m = String(v).trim().match(/^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/);
  return m ? (+(m[1] || 0)) * 60 + parseFloat(m[2].replace(",", ".")) : NaN;
}
const psgSel = (t, vp = openPath(t)) => (SEL && SEL.id === t.id && SEL.path === vp) ? SEL : null;  // passage de ce fichier
function passageBlock(t, cur = null) {
  const vp = cur ? cur.path : t.local_path, k = cur ? cur.key : t.key;
  const ps = PSG?.id === t.id && PSG.path === vp ? PSG : null, sel = psgSel(t, vp), r = ps?.result;
  const same = p => sel && Math.abs(sel.start - p.start) < 0.5 && Math.abs(sel.end - p.end) < 0.5;
  const list = (ps?.passages || []).map((p, i) => `<button class="psg-chip${same(p) ? " on" : ""}" data-psg-pick="${i}" title="${p.kick_free ? "Passage sans kick" : "Passage avec kick"} : clique pour le sélectionner">
      <span class="num">${mmss(p.start)} → ${mmss(p.end)}</span><small>${p.kick_free ? "sans kick" : "avec kick"}</small>${p.key ? `<b>${esc(fmtKey(p.key.camelot))}</b><small>${Math.round(p.key.confidence * 100)} %</small>` : ""}</button>`).join("");
  const res = r ? `<div class="psg-res">
      <span class="key big" style="--kh:${(parseInt(r.camelot) - 1) * 30}"><i></i>${esc(fmtKey(r.camelot))}</span>
      <span class="num">${esc(keyAll(r.camelot))}</span>
      <span class="muted">${mmss(r.start)} → ${mmss(r.end)} · confiance ${Math.round(r.confidence * 100)} % · 2e choix ${esc(fmtKey(r.second))}</span>
      ${k?.camelot === r.camelot ? '<span class="muted">= tonalité actuelle</span>' : `<button class="btn btn-primary sm" data-psg-use="${esc(r.camelot)}">Utiliser cette tonalité</button>`}</div>` : "";
  const findLbl = ps?.busy === "find" ? "Recherche…" : ps?.passages ? "Chercher à nouveau" : "Trouver la mélodie";
  return `<div class="passage" id="passage">
    <h4>Tonalité d'un passage</h4>
    <p class="muted">Le kick saturé peut cacher la mélodie : analyse seulement un passage mélodique (un break, une intro). Wavhunt en propose, puis tu ajustes en glissant sur la forme d'onde du lecteur.</p>
    <div class="btns"><button class="btn sm" data-psg-find ${ps?.busy ? "disabled" : ""}>${ic("search", "sm")}${findLbl}</button></div>
    ${list ? `<div class="psg-list">${list}</div>` : ""}
    <div class="psg-sel"><span>Passage</span>
      <input id="psgStart" value="${sel ? mmss(sel.start) : ""}" placeholder="début" aria-label="Début du passage (m:ss)" spellcheck="false">
      <span>→</span>
      <input id="psgEnd" value="${sel ? mmss(sel.end) : ""}" placeholder="fin" aria-label="Fin du passage (m:ss)" spellcheck="false">
      <button class="btn-icon boxed" data-psg-play title="Écouter le passage" aria-label="Écouter le passage" ${sel ? "" : "disabled"}>${ic("play", "sm")}</button>
      <button class="btn sm" data-psg-analyse ${sel && !ps?.busy ? "" : "disabled"}>${ps?.busy === "analyse" ? "Analyse…" : "Analyser ce passage"}</button></div>
    ${res}
  </div>`;
}
function wirePassage(t, cur = null) {
  const box = $("#passage");
  if (!box) return;
  const vp = cur ? cur.path : t.local_path;
  const qp = vp ? `&path=${encodeURIComponent(vp)}` : "";
  box.addEventListener("click", async e => {
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    const d = b.dataset;
    if ("psgFind" in d) {
      PSG = {id: t.id, path: vp, busy: "find", passages: PSG?.id === t.id && PSG.path === vp ? PSG.passages : null};
      renderDrawer(t.id, vp);
      try {
        const r = await api(`/api/key-passages?id=${t.id}${qp}`);
        PSG = {id: t.id, path: vp, passages: r.passages, result: r.passages[0]?.key || null};
        if (r.passages[0]) showPassage(t, r.passages[0], false, vp);
        else toast("Aucun passage mélodique net trouvé : sélectionne-le à la main sur la forme d'onde", true);
      } catch (err) { PSG = {id: t.id, path: vp}; toast(err.message, true); }
      if (OPEN === t.id) renderDrawer(t.id, vp);
    } else if ("psgPick" in d) {
      const p = PSG.passages[+d.psgPick];
      PSG.result = p.key || null;
      showPassage(t, p, false, vp);
      renderDrawer(t.id, vp);
    } else if ("psgPlay" in d) {
      const sel = psgSel(t, vp);
      if (sel) showPassage(t, sel, true, vp);
    } else if ("psgAnalyse" in d) {
      const sel = psgSel(t, vp);
      if (!sel) return;
      PSG = {...(PSG?.id === t.id && PSG.path === vp ? PSG : {id: t.id, path: vp}), busy: "analyse"};
      renderDrawer(t.id, vp);
      try { PSG.result = await api("/api/key-passage", {id: t.id, path: vp, start: sel.start, end: sel.end}); }
      catch (err) { toast(err.message, true); }
      PSG.busy = null;
      if (OPEN === t.id) renderDrawer(t.id, vp);
    } else if ("psgUse" in d) {
      setKey(t.id, d.psgUse, cur ? cur.path : null);
    }
  });
  box.addEventListener("change", e => {
    if (!e.target.matches("#psgStart, #psgEnd")) return;
    const a = parseMmss($("#psgStart").value), b = parseMmss($("#psgEnd").value);
    if (!isFinite(a) || !isFinite(b) || b - a < 5) return toast("Passage : début et fin en m:ss, au moins 5 secondes d'écart", true);
    if (PSG?.id === t.id && PSG.path === vp) PSG.result = null;
    showPassage(t, {start: a, end: b}, false, vp);
    renderDrawer(t.id, vp);
  });
}
document.addEventListener("wh:selection", e => {  // passage choisi en glissant sur la forme d'onde : la fiche suit
  const sel = e.detail.sel;
  if (!sel || OPEN !== sel.id || e.detail.from !== "drag") return;
  if (PSG?.id === sel.id && PSG.path === sel.path) PSG.result = null;
  renderDrawer(sel.id);
});
