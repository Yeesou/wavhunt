/* Wavhunt : caler la grille d'un son (BPM, premier temps, temps 1 de la mesure) à l'écoute, avant rekordbox.
   Le son entier est chargé une fois ; la tête de lecture reste fixe au centre de l'onde zoomée et on fait défiler
   le son en glissant l'onde (vers la gauche on avance, vers la droite on recule). Un clic simple sur l'onde ne
   modifie jamais la grille, sauf avec « Placer le temps 1 » armé : une ligne marquée « 1 » suit la souris sur
   l'onde et un clic pose le temps 1 exactement à cet endroit, puis désarme le bouton (Échap le désarme d'abord ;
   glisser l'onde reste possible). « Écouter » (ou Espace) joue depuis la tête de lecture, l'onde défile sous elle ; le
   métronome est programmé sur la même horloge Web Audio par fenêtres glissantes d'environ 1 s, et reboucle sur
   16 temps quand « en boucle » est coché : si la grille est juste, chaque clic tombe pile sur le kick ; sinon on
   entend un « flam ». Une modification de la grille pendant la lecture reprogramme les clics à venir. Dans la carte
   BPM, TAP (ou la touche T hors saisie dans un champ) tape le tempo : moyenne de la série, appliquée dès le 4e tap
   arrondie au dixième et ancrée sur la tête de lecture, série relancée après 2 s sans tap, une seule annulation par
   série. Le son et les clics passent chacun par leur gain (curseurs Son et Métronome de la carte Écoute,
   mémorisés séparément dans le stockage local, indépendants du volume du lecteur) : un changement s'entend tout de
   suite, y compris pour les clics déjà programmés.
   Au-dessus, la vue d'ensemble montre le son entier avec la forme d'onde servie au lecteur (même rendu, tous formats ;
   un trait si elle n'est pas disponible), la tête de lecture et la zone affichée par l'onde zoomée ; un clic ou un
   glisser dedans y amène la tête de lecture (pendant la lecture, le son reprend depuis la nouvelle position).
   Au clavier, Origine/Fin amènent au début/à la fin, Page préc./Page suiv. se déplacent d'une vue large ; pendant la
   lecture, elle reprend à la nouvelle position (au bout du son, la lecture s'arrête).
   La grille est dans le temps du son décodé ; le décalage des MP3 « gapless » est ajouté à l'export (keys.grid).
   Les calculs, l'état et l'historique de la grille sont dans grid-model.js, le rendu dans grid-draw.js et la
   lecture Web Audio dans grid-audio.js. */
"use strict";

const gridDlg = document.createElement("dialog");
gridDlg.className = "dlg dlg-grid";
gridDlg.setAttribute("aria-labelledby", "gridDlgT");
document.body.appendChild(gridDlg);
const GRID_WIDE_BARS = 16;   // « Vue large » : environ 16 mesures
const GRID_LOUPE_BEATS = 2;  // « Loupe » : 2 temps
const GRID_MIN_SPAN = 0.2;   // zoom maximal : 0,2 s affichées
const GRID_VOL_DEFAULT = 0.8;    // volumes du son et du métronome dans l'éditeur (0 à 1)
const GRID_VOL_KEYS = {sound: "gridSoundVolume", metronome: "gridMetronomeVolume"};  // clés distinctes de celles du lecteur
const gridClampVol = v => typeof v === "number" && isFinite(v) ? Math.max(0, Math.min(1, Math.round(v * 100) / 100)) : GRID_VOL_DEFAULT;
const GRID_VOL = {sound: gridClampVol(store.get(GRID_VOL_KEYS.sound, GRID_VOL_DEFAULT)),
                  metronome: gridClampVol(store.get(GRID_VOL_KEYS.metronome, GRID_VOL_DEFAULT))};
const GRID_TAP_CLEAR_MS = GridModel.TAP_GAP_MS + 50;  // marge de 50 ms : le modèle sépare deux séries au-delà de TAP_GAP_MS
let GE = null;               // état de l'éditeur
let gridDrag = null;         // glisser en cours sur l'onde
let gridTapTimer = 0;        // minuterie d'effacement de la série de taps (GRID_TAP_CLEAR_MS après le dernier)

function openGrid(t, path = null) {
  gridStop();
  clearTimeout(gridTapTimer); gridTapTimer = 0;
  const v = path ? (t.versions || []).find(x => x.path === path) || null : null;
  const vp = v ? v.path : (path || t.local_path || "");  // fichier de la version éditée (défaut : la principale)
  const grid0 = v ? v.grid : t.grid, auto = v ? v.grid_auto : t.grid_auto;
  const g = grid0 || auto;
  const dur = (v ? v.duration : 0) || t.file?.duration || t.duration || 0;
  GE = {t, path: vp, v, grid0, auto, model: new GridModel({bpm: g?.bpm || 150, inizio: g?.inizio || 0, battito: g?.battito || 1}),
        src0: grid0?.src || "none", autoModel: auto ? new GridModel(auto) : null,
        dur, buf: null, sr: 0, playhead: 0, moved: false, view: null, peaks: null, msg: "",
        armed: false, armX: null};
  gridDrag = null;
  gridDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="gridDlgT">Caler la grille</h2>
      <div class="dlg-file">${ic("disc", "sm")}<b>${esc(t.artist)} - ${esc(t.title)}</b>${v && !v.main ? `<span class="tag" title="${esc(v.path)}">${esc(v.name)}</span>` : ""}<span class="num" id="geSrc"></span></div></div>
      <button class="btn-icon" data-ge="close" aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <p class="ge-help"><b>Écouter</b> (ou <kbd>Espace</kbd>) joue depuis la tête de lecture ; l'onde défile dessous. <kbd>En boucle</kbd> reboucle sur 4 mesures (16 temps) à partir du départ, sinon la lecture va jusqu'à la fin du son. Si la grille est juste, chaque clic tombe <b>pile sur le kick</b>. <b>Glisse l'onde</b> (à gauche : avance, à droite : recule) pour te déplacer sur tout le son, même pendant la lecture : le son se coupe pendant le glisser et reprend au relâchement depuis la nouvelle position. La <b>vue d'ensemble</b>, en haut, montre le son entier : la ligne blanche est la tête de lecture, et le cadre de la zone affichée entoure la partie du son montrée en dessous. <b>Clique ou glisse dedans</b> pour y amener la tête de lecture (pendant la lecture, elle reprend depuis là). Au clavier, <kbd>Origine</kbd>/<kbd>Fin</kbd> vont au début/à la fin et <kbd>Page préc.</kbd>/<kbd>Page suiv.</kbd> reculent ou avancent d'une vue large (≈ 16 mesures) ; pendant la lecture, elle reprend à la nouvelle position (à la fin, la lecture s'arrête), et ces touches ne font rien dans un champ de saisie. <b>Molette</b> : zoom autour de la tête de lecture, <b>Vue large</b> : ≈ 16 mesures, <b>Loupe</b> : 2 temps. Un clic sans glisser ne modifie jamais la grille, sauf avec <b>Placer le temps 1</b> armé : une ligne marquée « 1 » suit la souris sur l'onde et un clic pose le temps 1 exactement là, puis désarme le bouton (glisser l'onde reste possible ; <kbd>Échap</kbd> désarme d'abord). La carte <b>Calage</b> : <kbd>←</kbd> <kbd>→</kbd> décale la grille de 1 ms (<kbd>Maj</kbd> : 10 ms), <kbd>Alt</kbd>+clic sur un temps : en faire le temps 1, <kbd>Ctrl</kbd>+<kbd>Z</kbd> : annuler, <kbd>Échap</kbd> : désarmer ou fermer. Carte <b>BPM</b> : <b>TAP</b> ou <kbd>T</kbd> tape le tempo au rythme du son ; la moyenne des taps s'applique dès le 4e tap, arrondie au dixième et ancrée sur la tête de lecture, et la série repart après 2 s sans tap. Carte <b>Écoute</b> : les curseurs <b>Son</b> et <b>Métronome</b> règlent chacun leur volume (en %, mémorisé, indépendant du volume du lecteur), même pendant la lecture.</p>
    <div class="ge-ov" id="geOv" title="Vue d'ensemble : clique ou glisse pour amener la tête de lecture"><canvas id="geOvCv"></canvas></div>
    <div class="ge-wave"><canvas id="geCv"></canvas><div class="ge-load" id="geLoad">Chargement du son…</div></div>
    <div class="ge-zoom"><button class="btn sm" data-ge="wide">Vue large</button><button class="btn sm" data-ge="loupe">Loupe (2 temps)</button>
      <button class="btn sm" data-ge="undo" id="geUndo" title="Annuler la dernière modification (Ctrl+Z)" disabled>↶ Annuler</button>
      <span class="num" id="geWin" title="Zone affichée"></span>
      <span class="ge-msg" id="geMsg" aria-live="polite"></span></div>
    <div class="ge-ctl">
      <div class="ge-grp"><span class="ge-lbl">Écoute</span>
        <button class="btn btn-primary sm" data-ge="play" id="gePlay" title="Écouter depuis la tête de lecture (Espace)">${ic("play", "sm")}Écouter</button>
        <label class="chk" title="Reboucler sur 4 mesures (16 temps) à partir du point de départ"><input type="checkbox" id="geLoop" checked> en boucle</label>
        <div class="ge-vols">
          <label class="ge-vol" title="Volume du son pendant l'écoute (mémorisé)"><span>Son</span><input type="range" id="geVolSound" min="0" max="100" step="1" value="80" aria-label="Volume du son"><output id="geVolSoundOut" for="geVolSound">80 %</output></label>
          <label class="ge-vol" title="Volume du métronome pendant l'écoute (mémorisé)"><span>Métronome</span><input type="range" id="geVolMetro" min="0" max="100" step="1" value="80" aria-label="Volume du métronome"><output id="geVolMetroOut" for="geVolMetro">80 %</output></label>
        </div></div>
      <div class="ge-grp"><span class="ge-lbl">Calage</span>
        <button class="btn sm" data-ge="n" data-d="-0.01">−10 ms</button><button class="btn sm" data-ge="n" data-d="-0.001">−1 ms</button>
        <button class="btn sm" data-ge="n" data-d="0.001">+1 ms</button><button class="btn sm" data-ge="n" data-d="0.01">+10 ms</button>
        <button class="btn sm" data-ge="half" title="Décaler d'un demi-temps (grille sur le contretemps)">½ temps</button>
        <button class="btn sm" data-ge="place" id="gePlace" aria-pressed="false" title="Armer le placement du temps 1 : une ligne « 1 » suit la souris, un clic sur l'onde le pose à cet endroit (Échap désarme)">Placer le temps 1</button></div>
      <div class="ge-grp"><span class="ge-lbl">BPM</span>
        <button class="btn sm" data-ge="b" data-d="-0.01">−0,01</button>
        <input type="number" id="geBpm" step="0.01" min="40" max="300" aria-label="BPM">
        <button class="btn sm" data-ge="b" data-d="0.01">+0,01</button>
        <button class="btn sm" data-ge="round" title="BPM entier (les DAW travaillent en BPM entiers)">Arrondir</button>
        <button class="btn sm" data-ge="x" data-f="0.5">÷2</button><button class="btn sm" data-ge="x" data-f="2">×2</button>
        <button class="btn sm" data-ge="tap" id="geTap" title="Taper le tempo au rythme du son (touche T)">TAP</button>
        <span class="num" id="geTapInfo" aria-live="polite"></span></div>
      <div class="ge-grp"><span class="ge-lbl">Temps 1</span>
        <button class="btn sm" data-ge="bar" data-d="-1" title="Le temps 1 de la mesure arrive un temps plus tôt">${ic("play", "sm flip")}un temps</button>
        <button class="btn sm" data-ge="bar" data-d="1" title="Le temps 1 de la mesure arrive un temps plus tard">un temps${ic("play", "sm")}</button>
        <span class="num" id="geBar"></span></div>
    </div>
    <div class="dlg-foot ge-foot">
      <span id="geState" class="muted"></span>
      <span class="grow"></span>
      <button class="btn sm" data-ge="reset" id="geReset">Revenir à l'analyse</button>
      <button class="btn sm" data-ge="close">Annuler</button>
      <button class="btn btn-primary sm" data-ge="save" id="geSave">${ic("check", "sm")}Enregistrer</button>
    </div>`;
  if (typeof audio !== "undefined" && !audio.paused) audio.pause();  // un seul son à la fois
  gridDlg.showModal();
  $("#gePlay").focus();
  gridSyncVol();
  syncControls();
  loadSound();
  loadOverview();
}
function gridSyncVol() {  // curseurs Son et Métronome de la carte Écoute
  for (const [id, out, v] of [["geVolSound", "geVolSoundOut", GRID_VOL.sound], ["geVolMetro", "geVolMetroOut", GRID_VOL.metronome]]) {
    const r = $("#" + id), o = $("#" + out);
    if (!r) continue;
    const pct = Math.round(v * 100);
    r.value = String(pct);
    r.style.setProperty("--v", pct + "%");
    r.setAttribute("aria-valuetext", pct + " %");
    if (o) o.textContent = pct + " %";
  }
}
function gridSetVol(which, pct) {
  const v = gridClampVol(Number(pct) / 100);
  GRID_VOL[which] = v;
  store.set(GRID_VOL_KEYS[which], v);
  GridAudio.applyVol(GRID_VOL);
  gridSyncVol();
}

async function loadSound() {
  const my = GE;
  if (!my) return;
  $("#geLoad").hidden = false;
  $("#geLoad").textContent = "Chargement du son…";
  try {
    const r = await fetch(`/api/segment?id=${my.t.id}&whole=1${my.path ? `&path=${encodeURIComponent(my.path)}` : ""}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    const total = parseFloat(r.headers.get("X-Duration"));
    if (my !== GE) return;
    if (isFinite(total) && total > 0) { my.dur = total; gridOvDraw(); }
    const bytes = await r.arrayBuffer();
    if (my !== GE) return;
    // décodé à la fréquence du fichier par grid-audio.js : mêmes échantillons que l'analyse (pas de rééchantillonnage)
    const buf = await GridAudio.decode(bytes, GRID_VOL);
    if (my !== GE) return;
    my.buf = buf; my.sr = buf.sampleRate; my.dur = buf.duration;
    // premier tiers : là où le kick tourne en général, sauf si la tête a été déplacée pendant le chargement
    my.playhead = Math.max(0, Math.min(my.dur, my.moved ? my.playhead : my.dur / 3));
    gridSetSpan(GRID_WIDE_BARS * 4 * my.model.period);
    $("#geLoad").hidden = true;
    gridDraw();
  } catch (e) {
    if (my === GE) $("#geLoad").textContent = "Son illisible : " + e.message;
  }
}
async function loadOverview() {  // la forme d'onde servie au lecteur (null : pas d'onde, la vue d'ensemble montre un trait)
  const my = GE;
  if (!my?.path) return;
  const peaks = await fetchPeaks(my.path);
  if (my !== GE) return;
  my.peaks = peaks;
  gridOvDraw();
}

/* tête de lecture et vue zoomée, toujours centrée sur elle */
function gridSetSpan(span) {
  if (!GE) return;
  const wide = GRID_WIDE_BARS * 4 * GE.model.period;
  const max = Math.max(GE.dur || 0, wide, GRID_MIN_SPAN);
  const min = Math.min(GRID_MIN_SPAN, max);
  const s = Math.max(min, Math.min(max, span));
  GE.view = {a: GE.playhead - s / 2, b: GE.playhead + s / 2};
}
function gridMoveHead(t) {
  if (!GE) return;
  GE.playhead = Math.max(0, Math.min(GE.dur || 0, t));
  gridSetSpan(GE.view ? GE.view.b - GE.view.a : GRID_WIDE_BARS * 4 * GE.model.period);
}
function gridMoveHeadKeyboard(t) {  // clavier : la lecture reprend à la nouvelle position, ou s'arrête à la fin
  if (!GE) return;
  const target = Math.max(0, Math.min(GE.dur || 0, t));
  if (Math.abs(target - GE.playhead) < 1e-9) { gridDraw(); return; }
  const playing = !!GE.play;
  if (playing) gridStop();
  GE.moved = true;
  gridMoveHead(target);
  if (playing && GE.playhead < GE.dur - 0.01) gridPlay();
  else gridDraw();
}

function syncControls(force = false) {  // force : réécrit le champ BPM même s'il a le focus (validation)
  if (!GE) return;
  const m = GE.model, bpmEl = $("#geBpm");
  if (force || document.activeElement !== bpmEl) bpmEl.value = (+m.bpm.toFixed(3)).toString();
  $("#geBar").textContent = `premier temps du fichier = temps ${m.beatNum(m.firstBeat())}`;
  const unsure = GE.src0 === "auto" && !GE.grid0?.sure;
  $("#geState").innerHTML = m.dirty ? "<b>Modifiée</b> : pas encore enregistrée"
    : GE.src0 === "manual" ? "Grille calée à la main"
    : GE.src0 === "rekordbox" ? `Grille reprise de rekordbox${GE.grid0?.markers > 1 ? ` (<b>${GE.grid0.markers} marqueurs</b> : l'enregistrer ici la remplace par une grille à tempo fixe)` : ""}`
    : unsure ? "<b>Grille de l'analyse incertaine</b> (kick irrégulier) : vérifie-la, puis enregistre pour l'envoyer à rekordbox"
    : GE.src0 === "auto" ? "Grille de l'analyse (calée sur le kick)" : "Aucune grille : règle le BPM et cale le premier temps";
  $("#geSrc").textContent = `${fmtBpm(m.bpm)} BPM`;
  $("#geReset").hidden = !(GE.src0 === "manual" || GE.src0 === "rekordbox" || (m.dirty && GE.auto));
  $("#geSave").disabled = !(m.dirty || unsure || GE.src0 === "none");
  $("#geUndo").disabled = !m.canUndo;
  const place = $("#gePlace");
  if (place) place.setAttribute("aria-pressed", String(!!GE.armed));
  const tc = m.tapCount, tb = m.tapBpm;
  $("#geTapInfo").textContent = tc
    ? `${tc} tap${tc > 1 ? "s" : ""}${tb != null ? ` · ${Number.isFinite(tb) ? tb.toFixed(1) : "—"} BPM` : ""}`
    : "";
  $("#geMsg").textContent = GE.msg || "";
  $("#geWin").textContent = GE.buf && GE.view ? `${fmtDur(Math.max(0, GE.view.a))} → ${fmtDur(Math.min(GE.dur, GE.view.b))}` : "";
}

function gridDisarm() {  // Échap ou clic sur le bouton armé : on désarme sans fermer l'éditeur
  if (!GE) return;
  GE.armed = false; GE.armX = null;
  syncControls();
  gridDraw();
}
function gridTogglePlace() {  // interrupteur « Placer le temps 1 » : un seul coup, il se désarme après le clic sur l'onde
  if (!GE) return;
  if (GE.armed) return gridDisarm();
  GE.armed = true; GE.armX = null;
  syncControls();
  gridDraw();
}

function gridOvDraw() { GridDraw.overview(GE); }  // rendu délégué à grid-draw.js
function gridDraw() { GridDraw.draw(GE, syncControls); }
function gridOvSeek(clientX, r) {  // la tête de lecture va à l'endroit cliqué de la vue d'ensemble
  GE.moved = true;
  gridMoveHead(new GridModel.GridOverview({duration: GE.dur, width: r.width}).timeAt(clientX - r.left));
  gridDraw();
}

/* écoute : déléguée à GridAudio (grid-audio.js) ; callbacks de l'éditeur pour la boucle, le bouton, la vue et le rendu */
const gridAudioUi = {
  loopChecked: () => !!$("#geLoop")?.checked,
  setPlaying(playing) {
    const btn = $("#gePlay");
    if (btn) btn.innerHTML = `${ic(playing ? "pause" : "play", "sm")}${playing ? "Arrêter" : "Écouter"}`;
  },
  span: g => { if (g.view) gridSetSpan(g.view.b - g.view.a); },
  draw: () => gridDraw(),
};
function gridStop() { GridAudio.stop(GE, gridAudioUi); }
function gridPlay() { GridAudio.play(GE, gridAudioUi); }
function gridRestart() { GridAudio.restart(GE, gridAudioUi); }
function gridReplay() { GridAudio.replay(GE, gridAudioUi); }

/* modifications de la grille : le modèle porte l'état, l'historique et les messages */
const gridAnchor = () => GE ? GE.playhead : 0;
function gridApply(op) {  // point unique : toute opération du modèle, reprogramme les clics seulement si la grille change
  if (!GE) return null;
  const m = GE.model, before = m.snapshot();
  const msg = op(m);
  if (msg != null) GE.msg = msg;
  const after = m.snapshot();
  const changed = after.bpm !== before.bpm || after.inizio !== before.inizio || after.battito !== before.battito;
  if (changed) gridReplay(); else gridDraw();
  return msg;
}
function gridTap() {  // TAP / touche T : horodatage pris à l'appui, ancré sur la tête de lecture
  if (!GE) return;
  gridApply(m => m.tap(performance.now(), gridAnchor()));
  clearTimeout(gridTapTimer);
  gridTapTimer = setTimeout(() => {  // le minuteur laisse au modèle le temps de considérer la série comme finie
    gridTapTimer = 0;
    if (!GE) return;
    GE.model.clearTaps();
    gridDraw();
  }, GRID_TAP_CLEAR_MS);
}
function undoGrid() {
  if (!GE?.model.canUndo) return;
  clearTimeout(gridTapTimer); gridTapTimer = 0;
  gridApply(m => m.undo());
}
function gridReset() {  // « Revenir à l'analyse » : direct sans grille enregistrée, sinon enregistrement du reset et fermeture
  if (!GE) return;
  if (GE.src0 === "auto" || GE.src0 === "none") return gridApply(m => m.resetToAnalysis(GE.auto));
  return gridSave(true);
}

gridDlg.addEventListener("click", async e => {
  if (!GE) return;
  const b = e.target.closest("[data-ge]");
  if (!b) return;
  const d = b.dataset, act = d.ge;
  if (act === "close") gridClose();
  else if (act === "play") { GE.play ? gridStop() : gridPlay(); }
  else if (act === "wide") { gridSetSpan(GRID_WIDE_BARS * 4 * GE.model.period); gridDraw(); }
  else if (act === "loupe") { gridSetSpan(GRID_LOUPE_BEATS * GE.model.period); gridDraw(); }
  else if (act === "n") gridApply(m => m.shift(+d.d));
  else if (act === "half") gridApply(m => m.shiftHalfBeat());
  else if (act === "b") gridApply(m => m.nudgeBpm(+d.d, gridAnchor()));
  else if (act === "round") gridApply(m => m.roundBpm(gridAnchor()));
  else if (act === "x") gridApply(m => m.scaleBpm(+d.f, gridAnchor()));
  else if (act === "bar") gridApply(m => m.moveBeatOne(+d.d));
  else if (act === "place") gridTogglePlace();
  else if (act === "tap") { if (e.detail === 0) gridTap(); }  // Entrée sur le bouton focalisé (le pointeur tape sur pointerdown)
  else if (act === "undo") undoGrid();
  else if (act === "reset") gridReset();
  else if (act === "save") gridSave(false);
});
gridDlg.addEventListener("change", e => {
  if (!GE) return;
  if (e.target.id === "geLoop") { gridRestart(); return; }
  if (e.target.id === "geBpm") {
    const v = parseFloat(String(e.target.value).replace(",", "."));
    if (isFinite(v)) gridApply(m => m.setBpm(v, gridAnchor()));
    syncControls(true);  // BPM refusé ou champ invalidé : on réaffiche la valeur du modèle
  }
});
gridDlg.addEventListener("input", e => {
  if (!GE) return;
  if (e.target.id === "geVolSound") gridSetVol("sound", e.target.value);
  else if (e.target.id === "geVolMetro") gridSetVol("metronome", e.target.value);
});
gridDlg.addEventListener("cancel", e => {
  e.preventDefault();
  if (GE?.armed) gridDisarm(); else gridClose();  // Échap désarme d'abord, puis ferme
});
gridDlg.addEventListener("keydown", e => {
  e.stopPropagation();  // pas de raccourcis de la page derrière (Échap fermerait la fiche, espace lancerait le lecteur)
  const typing = /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
  if (GE && e.key === " " && !typing) { e.preventDefault(); if (!e.repeat) GE.play ? gridStop() : gridPlay(); return; }
  if (GE && !typing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undoGrid(); return; }
  if (GE && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "t" || e.key === "T")) {
    e.preventDefault();
    if (!e.repeat) gridTap();  // touche maintenue : un seul tap
    return;
  }
  if (GE && !typing && !e.ctrlKey && !e.metaKey && !e.altKey &&
      ["Home", "End", "PageUp", "PageDown"].includes(e.key)) {
    e.preventDefault();
    const step = GRID_WIDE_BARS * 4 * GE.model.period;
    const target = e.key === "Home" ? 0
      : e.key === "End" ? GE.dur
      : GE.playhead + (e.key === "PageDown" ? step : -step);
    gridMoveHeadKeyboard(target);
    return;
  }
  if (!GE || typing || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  const dlt = (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 0.01 : 0.001);
  gridApply(m => m.shift(dlt));
});
gridDlg.addEventListener("keyup", e => {  // Espace = écoute partout : pas de clic sur le bouton qui a le focus
  if (e.key === " " && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) e.preventDefault();
});
gridDlg.addEventListener("pointerdown", e => {
  if (GE && e.target.closest?.('[data-ge="tap"]')) {  // TAP : horodatage à l'appui, pas au relâchement
    if (e.button === 0) gridTap();
    return;
  }
  if (GE && e.target.id === "geOvCv" && e.button === 0) {  // vue d'ensemble : la tête de lecture va là, et suit le glisser
    const r = e.target.getBoundingClientRect();
    if (!r.width || !GE.dur) return;
    const stopped = !!GE.play;
    if (stopped) gridStop();  // le son se coupe pendant le glisser et reprend au relâchement
    gridDrag = {ov: true, r, stopped};
    try { e.target.setPointerCapture(e.pointerId); } catch {}
    gridOvSeek(e.clientX, r);
    return;
  }
  if (!GE?.buf || !GE.view || e.target.id !== "geCv" || e.button !== 0) return;
  const r = e.target.getBoundingClientRect();
  if (!r.width) return;
  if (GE.armed) GE.armX = Math.max(0, Math.min(r.width, e.clientX - r.left));
  gridDrag = {x0: e.clientX, r, span: GE.view.b - GE.view.a, head0: GE.playhead, moved: false, alt: e.altKey,
              wasPlaying: !!GE.play, stopped: false};
  if (GE.armed) gridDraw();
  try { e.target.setPointerCapture(e.pointerId); } catch {}
});
gridDlg.addEventListener("pointermove", e => {
  if (gridDrag && !(e.buttons & 1)) { gridRelease(e, true); return; }  // relâchement perdu (hors de la fenêtre…)
  if (gridDrag?.ov && GE) { gridOvSeek(e.clientX, gridDrag.r); return; }
  const overWave = GE?.armed && GE.buf && e.target.id === "geCv" && !gridDrag?.ov;
  if (overWave) {
    const r = e.target.getBoundingClientRect();
    if (r.width) GE.armX = Math.max(0, Math.min(r.width, e.clientX - r.left));  // la ligne « 1 » suit la souris
  }
  if (!gridDrag || !GE?.buf) { if (overWave) gridDraw(); return; }
  const dx = e.clientX - gridDrag.x0;
  if (!gridDrag.moved) {
    if (Math.abs(dx) < 5) { if (GE.armed) gridDraw(); return; }  // clic sans glisser
    gridDrag.moved = true;
    if (gridDrag.wasPlaying) { gridStop(); gridDrag.stopped = true; gridDrag.head0 = GE.playhead; }
  }
  gridMoveHead(gridDrag.head0 - dx / gridDrag.r.width * gridDrag.span);
  gridDraw();
});
gridDlg.addEventListener("pointerout", e => {  // la ligne « 1 » ne reste pas affichée hors de l'onde
  if (!GE?.armed || gridDrag || e.target.id !== "geCv" || e.relatedTarget?.id === "geCv") return;
  GE.armX = null;
  gridDraw();
});
/* fin d'un glisser (onde zoomée ou vue d'ensemble) : relâchement, annulation, ou relâchement perdu (`lost`) */
function gridRelease(e, lost) {
  const d = gridDrag;
  gridDrag = null;
  if (!d || !GE?.buf) return;
  if (d.stopped) return gridPlay();  // le son reprend depuis la nouvelle position
  if (d.ov) return;  // clic dans la vue d'ensemble : ne pose jamais le temps 1 et ne désarme pas le bouton
  if (d.moved) return gridDraw();
  if (lost) { if (GE.armed) { GE.armX = null; gridDraw(); } return; }
  if (GE.armed) {  // « Placer le temps 1 » armé : un clic sans glisser pose le temps 1 au point du clic, puis désarme
    const span = GE.view.b - GE.view.a;  // vue courante : pendant la lecture, l'onde a défilé depuis l'appui
    const t = Math.max(0, Math.min(GE.dur || 0, GE.view.a + (e.clientX - d.r.left) / d.r.width * span));
    GE.armed = false; GE.armX = null;
    return gridApply(m => m.placeBeatOneAt(t));
  }
  if (d.alt) {  // Alt+clic sur un temps : en faire le temps 1 (un clic simple ne modifie jamais la grille)
    const t = GE.view.a + (e.clientX - d.r.left) / d.r.width * (GE.view.b - GE.view.a);
    return gridApply(m => m.setBeatOneAtBeat(m.beatNear(t)));
  }
}
gridDlg.addEventListener("pointerup", e => gridRelease(e, false));
gridDlg.addEventListener("pointercancel", e => gridRelease(e, true));
gridDlg.addEventListener("wheel", e => {
  if (!GE?.buf || !GE.view || e.target.id !== "geCv") return;
  e.preventDefault();
  const f = e.deltaY > 0 ? 1.25 : 0.8;
  gridSetSpan((GE.view.b - GE.view.a) * f);
  gridDraw();
}, {passive: false});
new ResizeObserver(() => GE && gridDraw()).observe(gridDlg);

function gridClose() {
  if (GE?.model.dirty && !confirm("Fermer sans enregistrer la grille modifiée ?")) return;
  clearTimeout(gridTapTimer); gridTapTimer = 0;
  gridDrag = null;
  gridStop(); GE = null; gridDlg.close();
}
async function gridSave(reset) {
  const t = GE.t, vp = GE.path;
  let body = {id: t.id, reset: true, path: vp};
  if (!reset) body = {id: t.id, path: vp, ...GE.model.forSave()};  // premier temps ramené dans la première mesure, battito recalculé
  $("#geSave").disabled = true;
  try {
    const r = await api("/api/grid", body);
    Object.assign(BYID.get(t.id), r.track);
    clearTimeout(gridTapTimer); gridTapTimer = 0;
    gridDrag = null;
    gridStop(); GE = null; gridDlg.close();
    renderSide(); renderRows(); renderTodo(); if (OPEN === t.id) renderDrawer(t.id);
    toast(reset ? "Grille : retour à celle de l'analyse" : `Grille enregistrée : ${fmtBpm(body.bpm)} BPM · envoyée à rekordbox.xml`);
    if (r.tag_error) toast(`BPM pas écrit dans le fichier (ouvert dans rekordbox ?) : ${r.tag_error}`, true);
  } catch (err) { toast(err.message, true); if ($("#geSave")) $("#geSave").disabled = false; }
}
