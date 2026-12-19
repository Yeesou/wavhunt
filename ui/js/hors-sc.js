/* Wavhunt : fenêtre « Son hors SoundCloud » */
"use strict";

/* ── « Sans SoundCloud… » : un fichier d'un son qui n'est pas sur SoundCloud (Bandcamp, YouTube, un ami…) ──
   La fiche est pré-remplie depuis les tags du fichier (sinon son nom « Artiste - Titre »), à corriger avant de valider.
   Le son rejoint ta liste avec le tag « hors SoundCloud » ; le fichier est lié sur place (dossier de sons) ou importé
   (Inbox). La synchro ne le touche jamais. Le serveur revérifie tout au moment de créer. */
let HSC = null;  // {path, member, name, file, duration, mode, pre}
const hscDlg = document.createElement("dialog");
hscDlg.className = "dlg dlg-hsc";
hscDlg.setAttribute("aria-labelledby", "hscDlgT");
document.body.appendChild(hscDlg);

const hscHead = f => `
  <div class="dlg-head"><div><h2 id="hscDlgT">Son hors SoundCloud</h2>
    <div class="dlg-file">${ic("disc", "sm")}<b>${esc(f.name)}</b>${fileBadge(f.file)}${HSC.duration ? `<span class="num">${fmtDur(HSC.duration)}</span>` : ""}</div></div>
    <button class="btn-icon" data-dlg-close aria-label="Fermer (Échap)">${ic("x")}</button></div>`;

async function openHorsSc(f, mode) {
  HSC = {path: f.path, member: f.member || null, name: f.name, file: f.file, duration: f.duration || f.file?.duration, mode, pre: null};
  hscDlg.innerHTML = hscHead(f) + '<div class="dlg-res"><p class="muted">Lecture des tags du fichier…</p></div>';
  hscDlg.showModal();
  const mine = HSC;
  let pre;
  try { pre = await api("/api/hors-sc-prefill", {path: f.path, member: f.member || null}); }
  catch (e) { if (HSC === mine) hscDlg.querySelector(".dlg-res").innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
  if (HSC !== mine) return;  // fenêtre rouverte sur un autre fichier entre-temps
  HSC.pre = pre;
  const fld = (id, label, v, extra = "") => `<label class="hsc-f"><span>${label}</span><input id="${id}" type="text" value="${esc(v || "")}" autocomplete="off" spellcheck="false" ${extra}></label>`;
  const cov = pre.cover;
  hscDlg.innerHTML = hscHead(f) + `
    <form id="hscForm" class="hsc-form">
      <p class="muted hsc-from">${pre.from === "tags" ? "Pré-rempli depuis les tags du fichier." : "Le fichier n'a pas de tags : pré-rempli depuis son nom."} Corrige ce qu'il faut avant de créer le son.</p>
      <div class="hsc-grid">
        ${fld("hscArtist", "Artiste", pre.artist, "required")}
        ${fld("hscTitle", "Titre", pre.title, "required")}
        ${fld("hscGenre", "Genre", pre.genre)}
        ${fld("hscLabel", "Label", pre.label)}
        ${fld("hscYear", "Année", pre.year, 'inputmode="numeric" pattern="\\d{4}" maxlength="4" placeholder="AAAA" title="4 chiffres, par exemple 2021"')}
        ${fld("hscUrl", "Lien d'origine", "", 'placeholder="https://… (Bandcamp, YouTube…), facultatif"')}
      </div>
      <fieldset class="hsc-cover"><legend>Cover</legend>
        <label class="hsc-opt${cov ? "" : " off"}"><input type="radio" name="hscCover" value="file" ${cov ? "checked" : "disabled"}>
          ${cov ? `<img src="${esc(cov.data)}" alt="">` : ""}<span>Celle du fichier${cov ? ` <span class="faint">${esc(cov.mime.replace("image/", "").toUpperCase())}</span>` : ' <span class="faint">(il n\'en a pas)</span>'}</span></label>
        <label class="hsc-opt"><input type="radio" name="hscCover" value="image"><span>Une image de mon disque</span></label>
        <div class="hsc-img"><input id="hscImg" type="text" placeholder="Chemin de l'image (JPEG, PNG, WebP)" aria-label="Chemin de l'image" spellcheck="false">
          ${pre.can_pick ? `<button class="btn sm" type="button" id="hscPick">${ic("folder", "sm")}Parcourir…</button>` : ""}</div>
        <label class="hsc-opt"><input type="radio" name="hscCover" value="none" ${cov ? "" : "checked"}><span>Aucune</span></label>
      </fieldset>
      <div class="hsc-act"><span class="bad" id="hscErr" aria-live="polite"></span><span class="grow"></span>
        <button class="btn sm" type="button" data-dlg-close>Annuler</button><button class="btn btn-primary sm" type="submit" id="hscGo">Créer le son</button></div>
    </form>
    <p class="dlg-foot">Le son rejoint ta liste avec le tag <span class="plt hsc">hors SoundCloud</span>, et ${mode === "import"
      ? "le fichier est importé dans ton dossier de sons (déplacé, copié ou extrait du zip) sous le nom « Artiste - Titre »"
      : "ce fichier lui est lié sur place (il ne bouge pas)"}. La cover choisie est copiée dans le dossier des covers.
      Il a ensuite sa grille, sa tonalité, sa copie AIFF et sa place dans rekordbox.xml (playlist « hors SoundCloud »,
      lien d'origine en commentaire). La synchro ne le touche jamais.</p>`;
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
    source_url: v("hscUrl"), cover, image: cover === "image" ? v("hscImg") : null, path: HSC.path, member: HSC.member, mode: HSC.mode};
  const go = $("#hscGo");
  go.disabled = true; go.textContent = "Création…"; err.textContent = "";
  try {
    const r = await api("/api/hors-sc", body);
    hscDlg.close();
    toast(`« ${r.title} » ajouté (hors SoundCloud) et ${HSC.mode === "import" ? "importé" : "lié"}`);
  } catch (ex) {
    err.textContent = ex.message; go.disabled = false; go.textContent = "Créer le son";
    return;
  }
  INBOX = null;
  try { await load(); } catch {}
});
