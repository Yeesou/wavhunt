/* Wavhunt : fiche d'un son (panneau de droite) */
"use strict";

/* ── fiche d'un son ─────────────────────────────────────── */
const findBtn = t => `<button class="btn" data-find="${t.id}">${ic("link")}Trouver un fichier…</button>`;
function ctaFor(t) {
  const q = encodeURIComponent(`${t.artist} ${t.title}`);
  if (t.status === "local") return `<button class="btn btn-primary" data-play="${t.id}">${ic("play")}Écouter</button><button class="btn" data-reveal="${esc(t.local_path)}">${ic("folder")}Afficher le fichier</button>`;
  if (t.status === "sc_download") return `<a class="btn btn-primary" ${ext(t.url)}>${ic("download")}Download sur SoundCloud</a>${findBtn(t)}`;
  if (t.status === "free_gate") return `<a class="btn btn-primary" ${ext(t.acquire_url)}>${ic("download")}Free DL · ${esc(svcName(t, t.acquire_url))}</a>${findBtn(t)}`;
  if (t.status === "buy") return `<a class="btn btn-primary" ${ext(t.acquire_url)}>${ic("cart")}Acheter · ${esc(svcName(t, t.acquire_url))}</a>${findBtn(t)}`;
  return `<a class="btn" ${ext("https://www.beatport.com/search?q=" + q)}>${ic("search")}Beatport</a><a class="btn" ${ext("https://bandcamp.com/search?q=" + q)}>${ic("search")}Bandcamp</a>${findBtn(t)}`;
}
function acquireText(t) {
  const m = t.match || {};
  const note = t.acquire_note ? `<p class="${t.link_alive === false ? "bad" : "muted"}">${esc(t.acquire_note)}</p>` : "";
  if (t.status === "local") return `<p>${{auto: `Associé automatiquement (score ${(m.score || 0).toFixed(2)}) : vérifie que c'est le bon fichier.`,
    download: "Téléchargé depuis SoundCloud.", import: `Importé${m.original_filename ? ` depuis <span class="faint">${esc(m.original_filename)}</span>` : ""}.`,
    manual: "Lié à la main."}[m.method] || "Fichier lié."}</p>`;
  if (t.status === "sc_download") return `<p>Bouton <b>Download</b> sur SoundCloud. ${LIB.token_configured ? "Il sera téléchargé à la prochaine synchro." : "Clique-le sur SoundCloud : le fichier sera détecté ici."}</p>`;
  if (t.status === "free_gate") return `<p><b>Buy it</b> → DL gratuit contre du support (follow, like, repost, parfois un email). Le fichier ou le zip est détecté dès qu'il arrive.</p>${note}${storeLinks(t)}`;
  if (t.status === "buy") return `<p><b>Buy it</b> → store payant.</p>${note}${storeLinks(t)}`;
  return t.acquire_note ? `${note}${storeLinks(t)}` : `<p>Pas de Buy it ni de lien de DL : cherche ailleurs ou écris à l'artiste.</p>`;
}
function renderDrawer(id) {
  const t = BYID.get(id);
  if (!t) return closeDrawer();
  OPEN = id;
  const d = $("#drawer");
  const q = encodeURIComponent(`${t.artist} ${t.title}`);
  const flags = [t.ignored && "Ignoré", t.removed && "Retiré des playlists", t.sc_unavailable && "Indispo sur SoundCloud"].filter(Boolean);
  d.innerHTML = `
    <div class="d-top"><button class="btn-icon" data-close aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <div class="d-hero">
      <img src="${esc(bigCover(t))}" alt="">
      <div>
        ${stPill(t)}
        <h2>${esc(t.title)}</h2>
        <div class="d-artist">${esc(t.artist)}</div>
        <div class="d-links"><a ${ext(t.url)}>SoundCloud ${ic("ext", "sm")}</a>${t.uploader ? `<span>posté par <a ${ext(t.uploader_url)}>${esc(t.uploader)}</a></span>` : ""}${t.liked_at ? `<span style="color:var(--c-like)">♥ liké le ${fmtDate(t.liked_at)}</span>` : ""}</div>
        ${flags.length ? `<div class="d-links">${flags.map(f => `<span class="tag">${f}</span>`).join("")}</div>` : ""}
      </div>
    </div>
    <div class="d-cta">${ctaFor(t)}</div>

    <section class="d-sec"><h3>Récupération</h3>
      ${acquireText(t)}
      ${t.status !== "local" ? `<div class="search-links">Chercher : <a ${ext("https://www.beatport.com/search?q=" + q)}>Beatport</a> · <a ${ext("https://bandcamp.com/search?q=" + q)}>Bandcamp</a> · <a ${ext("https://www.google.com/search?q=" + q + "+free+download")}>Google</a></div>` : ""}
      <div id="cands"></div>
    </section>

    <section class="d-sec"><h3>Fichier local</h3>
      ${t.local_path ? `
        <div class="path">${esc(t.local_path)}</div>
        <div class="btns" style="align-items:center">${fileBadge(t.file)}<span class="num">${fmtSize(t.file?.size)}</span>${t.file?.duration ? `<span class="num">${fmtDur(t.file.duration)}</span>` : ""}</div>
        <div class="btns"><button class="btn sm" data-find="${t.id}">${ic("link", "sm")}Changer…</button><button class="btn sm" data-unlink="${t.id}">${ic("unlink", "sm")}Délier</button></div>
        ${t.alt_paths?.length ? `<h3 style="margin-top:18px">Autres versions en local</h3>${t.alt_paths.map(p => `
          <div class="list-row"><div class="grow">${esc(p.split(/[\\/]/).pop())}</div><div class="end">
            <button class="btn-icon" data-prev="${esc(p)}" aria-label="Écouter">${ic("play", "sm")}</button>
            <button class="btn sm" data-alt-main="${esc(p)}" data-id="${t.id}" title="En faire la version principale">Principale</button>
            <button class="btn sm" data-alt-remove="${esc(p)}" data-id="${t.id}" title="Ne plus la rattacher à ce son">Retirer</button></div></div>`).join("")}` : ""}`
      : `${t.missing_file ? `<p class="bad">Fichier introuvable : <span class="path">${esc(t.missing_file)}</span></p>` : '<p class="muted">Pas encore de fichier.</p>'}`}
    </section>

    <section class="d-sec"><h3>Infos</h3>
      <dl class="meta">
        <dt>Titre SC</dt><dd>${esc(t.name)}</dd>
        <dt>Playlists</dt><dd>${t.playlists.map(p => esc(plTitle(p))).join(", ") || (t.manual ? '<span class="plt off">hors playlists</span>' : "—")}</dd>
        ${t.manual ? `<dt>Ajouté</dt><dd>à la main, le ${fmtDate(t.manual_at)}${offPl(t) ? `<div class="btns" style="margin-top:8px"><button class="btn sm" data-forget="${t.id}" title="Retire ce son de ta liste ; le fichier reste dans ton dossier de sons">${ic("x", "sm")}Retirer de ma liste</button></div>` : ""}</dd>` : ""}
        <dt>Durée</dt><dd>${fmtDur(t.duration)}</dd>
        <dt>Genre</dt><dd>${esc(t.genre || "—")}</dd>
        <dt>Label</dt><dd>${esc(t.label || "—")}</dd>
        <dt>Upload</dt><dd>${fmtDate(t.created_at)}</dd>
        <dt>Écoutes</dt><dd>${fmtNum(t.plays)} · ${fmtNum(t.likes)} likes</dd>
        ${t.tags ? `<dt>Tags</dt><dd>${esc(t.tags)}</dd>` : ""}
        <dt>Cover</dt><dd>${t.cover_path ? `<a href="#" data-reveal="${esc(t.cover_path)}">${esc(t.cover_path.split(/[\\/]/).pop())}</a>` : '<span class="faint">pas téléchargée</span>'}</dd>
      </dl>
    </section>

    <section class="d-sec"><h3>Notes</h3>
      <textarea id="notes" placeholder="ex : demandé à l'artiste, acheté sur Bandcamp, version extended ailleurs…">${esc(t.notes || "")}</textarea>
      ${t.liked_at && !t.playlists.length && !t.local_path ? `<label class="chk opt"><input type="checkbox" id="want" ${t.wanted ? "checked" : ""}> Je le veux (sinon il reste dans les likes à trier)</label>` : ""}
      <label class="chk opt"><input type="checkbox" id="ign" ${t.ignored ? "checked" : ""}> Ignorer ce son (je n'en veux pas / je l'ai ailleurs)</label>
    </section>`;
  d.hidden = false;
  $("#notes").addEventListener("change", e => update(t.id, {notes: e.target.value}, "Note enregistrée"));
  $("#ign").addEventListener("change", e => update(t.id, {ignored: e.target.checked}));
  $("#want")?.addEventListener("change", e => setWanted(t.id, e.target.checked));
  $$("tr.sel").forEach(r => r.classList.remove("sel"));
  $$(`tr[data-id="${id}"]`).forEach(r => r.classList.add("sel"));
}
function closeDrawer() { OPEN = null; $("#drawer").hidden = true; $$("tr.sel").forEach(r => r.classList.remove("sel")); }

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
