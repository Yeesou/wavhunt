/* Wavhunt : fenêtre « Son hors SoundCloud » */
"use strict";

/* ── « Sans SoundCloud… » : un fichier d'un son qui n'est pas sur SoundCloud (Bandcamp, YouTube, un ami…) ──
   La fiche est pré-remplie depuis les tags du fichier (sinon son nom « Artiste - Titre »), à corriger avant de valider.
   Le son rejoint ta liste avec le tag « hors SoundCloud » ; le fichier est lié sur place (dossier de sons) ou importé
   (Inbox). « Nouveau son hors SoundCloud » ouvre la même fiche sans fichier : le son prend le statut de son lien
   d'origine (boutique, gate, sinon aucun DL) et attend son fichier. La synchro ne le touche jamais. Le serveur
   revérifie tout au moment de créer. */
let HSC = null;  // {path, member, name, file, duration, mode, pre}
const hscDlg = document.createElement("dialog");
hscDlg.className = "dlg dlg-hsc";
hscDlg.setAttribute("aria-labelledby", "hscDlgT");
document.body.appendChild(hscDlg);

const hscHead = f => `
  <div class="dlg-head"><div><h2 id="hscDlgT">${f ? "Son hors SoundCloud" : "Nouveau son hors SoundCloud"}</h2>
    ${f ? `<div class="dlg-file">${ic("disc", "sm")}<b>${esc(f.name)}</b>${fileBadge(f.file)}${HSC.duration ? `<span class="num">${fmtDur(HSC.duration)}</span>` : ""}</div>` : ""}</div>
    <button class="btn-icon" data-dlg-close aria-label="Fermer (Échap)">${ic("x")}</button></div>`;

function hscForm(f, pre) {
  const cov = pre.cover, hasFile = !!f;
  const fld = (id, label, v, extra = "") => `<label class="hsc-f"><span>${label}</span><input id="${id}" type="text" value="${esc(v || "")}" autocomplete="off" spellcheck="false" ${extra}></label>`;
  const fileOpt = hasFile
    ? `<label class="hsc-opt${cov ? "" : " off"}"><input type="radio" name="hscCover" value="file" ${cov ? "checked" : "disabled"}>
        ${cov ? `<img src="${esc(cov.data)}" alt="">` : ""}<span>Celle du fichier${cov ? ` <span class="faint">${esc(cov.mime.replace("image/", "").toUpperCase())}</span>` : ' <span class="faint">(il n\'en a pas)</span>'}</span></label>`
    : `<label class="hsc-opt off"><input type="radio" name="hscCover" value="file" disabled><span>Celle du fichier <span class="faint">(pas encore de fichier)</span></span></label>`;
  const intro = hasFile
    ? `${pre.from === "tags" ? "Pré-rempli depuis les tags du fichier." : "Le fichier n'a pas de tags : pré-rempli depuis son nom."} Corrige ce qu'il faut avant de créer le son.`
    : "Sans fichier : renseigne la fiche du son. Son statut vient de son lien d'origine (boutique : À acheter, gate : Free DL, sinon Aucun DL).";
  const foot = hasFile
    ? `Le son rejoint ta liste avec le tag <span class="plt hsc">hors SoundCloud</span>, et ${HSC.mode === "import"
      ? "le fichier est importé dans ton dossier de sons (déplacé, copié ou extrait du zip) sous le nom « Artiste - Titre »"
      : "ce fichier lui est lié sur place (il ne bouge pas)"}. La cover choisie est copiée dans le dossier des covers.
      Il a ensuite sa grille, sa tonalité, sa copie AIFF et sa place dans rekordbox.xml (playlist « hors SoundCloud »,
      lien d'origine en commentaire). La synchro ne le touche jamais.`
    : `Le son rejoint ta liste avec le tag <span class="plt hsc">hors SoundCloud</span>, sans fichier. Son statut vient
      de son lien d'origine et se met à jour quand tu le changes : il apparaît dans <b>À acheter</b> ou
      <b>Introuvables</b>. L'Inbox le propose et la synchro l'associe dès qu'un fichier qui lui correspond arrive,
      avec le même seuil qu'un son SoundCloud. La cover choisie est copiée dans le dossier des covers.`;
  return `
    <form id="hscForm" class="hsc-form">
      <p class="muted hsc-from">${intro}</p>
      <div class="hsc-grid">
        ${fld("hscArtist", "Artiste", pre.artist, "required")}
        ${fld("hscTitle", "Titre", pre.title, "required")}
        ${fld("hscGenre", "Genre", pre.genre)}
        ${fld("hscLabel", "Label", pre.label)}
        ${fld("hscYear", "Année", pre.year, 'inputmode="numeric" pattern="\\d{4}" maxlength="4" placeholder="AAAA" title="4 chiffres, par exemple 2021"')}
        ${fld("hscUrl", "Lien d'origine", "", 'placeholder="https://… (Bandcamp, YouTube…), facultatif"')}
      </div>
      <fieldset class="hsc-cover"><legend>Cover</legend>
        ${fileOpt}
        <label class="hsc-opt"><input type="radio" name="hscCover" value="image"><span>Une image de mon disque</span></label>
        <div class="hsc-img"><input id="hscImg" type="text" placeholder="Chemin de l'image (JPEG, PNG, WebP)" aria-label="Chemin de l'image" spellcheck="false">
          ${pre.can_pick ? `<button class="btn sm" type="button" id="hscPick">${ic("folder", "sm")}Parcourir…</button>` : ""}</div>
        <label class="hsc-opt"><input type="radio" name="hscCover" value="none" ${cov ? "" : "checked"}><span>Aucune</span></label>
      </fieldset>
      <div class="hsc-act"><span class="bad" id="hscErr" aria-live="polite"></span><span class="grow"></span>
        <button class="btn sm" type="button" data-dlg-close>Annuler</button><button class="btn btn-primary sm" type="submit" id="hscGo">Créer le son</button></div>
    </form>
    <p class="dlg-foot">${foot}</p>`;
}

async function openHorsSc(f, mode) {
  if (!f) {  // « Nouveau son hors SoundCloud » : la même fiche, sans fichier
    HSC = {path: null, member: null, name: null, file: null, duration: null, mode: "none", pre: null};
    HSC.pre = {artist: "", title: "", genre: "", label: "", year: "", cover: null, can_pick: !!LIB?.can_pick};
    hscDlg.innerHTML = hscHead(null) + hscForm(null, HSC.pre);
    hscDlg.showModal();
    $("#hscArtist").focus();
    return;
  }
  HSC = {path: f.path, member: f.member || null, name: f.name, file: f.file, duration: f.duration || f.file?.duration, mode, pre: null};
  hscDlg.innerHTML = hscHead(f) + '<div class="dlg-res"><p class="muted">Lecture des tags du fichier…</p></div>';
  hscDlg.showModal();
  const mine = HSC;
  let pre;
  try { pre = await api("/api/hors-sc-prefill", {path: f.path, member: f.member || null}); }
  catch (e) { if (HSC === mine) hscDlg.querySelector(".dlg-res").innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
  if (HSC !== mine) return;  // fenêtre rouverte sur un autre fichier entre-temps
  HSC.pre = pre;
  hscDlg.innerHTML = hscHead(f) + hscForm(f, pre);
  $("#hscTitle").focus();
}

hscDlg.addEventListener("input", e => { if (e.target.id === "hscImg") { const r = hscDlg.querySelector('input[name=hscCover][value=image]'); if (r) r.checked = true; } });
hscDlg.addEventListener("click", async e => {
  if (e.target === hscDlg || e.target.closest("[data-dlg-close]")) return hscDlg.close();  // clic sur le fond, ×, Annuler
  if (e.target.closest("#hscPick")) {
    try {
      const r = await api("/api/pick-image", {});
      if (r.path) { $("#hscImg").value = r.path; hscDlg.querySelector('input[name=hscCover][value=image]').checked = true; }
    } catch (err) { toast(err.message, true); }
  }
});
hscDlg.addEventListener("submit", async e => {
  if (e.target.id !== "hscForm" || !HSC?.pre) return;
  e.preventDefault();
  const v = id => $("#" + id).value.trim(), err = $("#hscErr");
  const cover = hscDlg.querySelector("input[name=hscCover]:checked")?.value || "none";
  if (cover === "image" && !v("hscImg")) { err.textContent = "Choisis l'image, ou une autre option de cover."; return; }
  if (HSC.mode === "import" && !confirmLq(HSC.file?.lq)) return;
  const body = {artist: v("hscArtist"), title: v("hscTitle"), genre: v("hscGenre"), label: v("hscLabel"), year: v("hscYear"),
    source_url: v("hscUrl"), cover, image: cover === "image" ? v("hscImg") : null, mode: HSC.mode};
  if (HSC.path) Object.assign(body, {path: HSC.path, member: HSC.member});
  const go = $("#hscGo");
  go.disabled = true; go.textContent = "Création…"; err.textContent = "";
  try {
    const r = await api("/api/hors-sc", body);
    hscDlg.close();
    const what = HSC.path ? (HSC.mode === "import" ? "et importé" : "et lié")
      : `sans fichier${STATUS[r.status] ? ` : ${STATUS[r.status].label}` : ""}`;
    toast(`« ${r.title} » ajouté (hors SoundCloud${HSC.path ? ") " : ", "}${what}${HSC.path ? "" : ")"}`);
  } catch (ex) {
    err.textContent = ex.message; go.disabled = false; go.textContent = "Créer le son";
    return;
  }
  INBOX = null;
  try { await load(); } catch {}
});
$("#btnHscNew")?.addEventListener("click", () => openHorsSc(null, "none"));
