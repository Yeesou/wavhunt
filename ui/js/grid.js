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
   La grille est dans le temps du son décodé ; le décalage des MP3 « gapless » est ajouté à l'export (keys.grid).
   Les calculs, l'état et l'historique de la grille sont dans grid-model.js. */
"use strict";

const gridDlg = document.createElement("dialog");
gridDlg.className = "dlg dlg-grid";
gridDlg.setAttribute("aria-labelledby", "gridDlgT");
document.body.appendChild(gridDlg);
const GRID_WIDE_BARS = 16;   // « Vue large » : environ 16 mesures
const GRID_LOUPE_BEATS = 2;  // « Loupe » : 2 temps
const GRID_MIN_SPAN = 0.2;   // zoom maximal : 0,2 s affichées
const GRID_LOOP_BEATS = 16;  // « en boucle » : 4 mesures
const GRID_CLICK_HORIZON = 1.2;  // fenêtre glissante des clics programmés (secondes d'horloge Web Audio)
const GRID_CLICK_TICK = 250;     // période de programmation (ms)
const GRID_VOL_DEFAULT = 0.8;    // volumes du son et du métronome dans l'éditeur (0 à 1)
const GRID_VOL_KEYS = {sound: "gridSoundVolume", metronome: "gridMetronomeVolume"};  // clés distinctes de celles du lecteur
const gridClampVol = v => typeof v === "number" && isFinite(v) ? Math.max(0, Math.min(1, Math.round(v * 100) / 100)) : GRID_VOL_DEFAULT;
const GRID_VOL = {sound: gridClampVol(store.get(GRID_VOL_KEYS.sound, GRID_VOL_DEFAULT)),
                  metronome: gridClampVol(store.get(GRID_VOL_KEYS.metronome, GRID_VOL_DEFAULT))};
let GE = null;               // état de l'éditeur
let gridCtx = null;          // AudioContext (réutilisé)
let gridNodes = null;        // gains Web Audio du son et du métronome (recréés avec l'AudioContext)
let gridDrag = null;         // glisser en cours sur l'onde
let gridTapTimer = 0;        // fin de la série de taps après 2 s sans tap

function openGrid(t) {
  gridStop();
  clearTimeout(gridTapTimer); gridTapTimer = 0;
  const g = t.grid || t.grid_auto;
  const dur = t.file?.duration || t.duration || 0;
  GE = {t, model: new GridModel({bpm: g?.bpm || 150, inizio: g?.inizio || 0, battito: g?.battito || 1}),
        src0: t.grid?.src || "none", auto: t.grid_auto, autoModel: t.grid_auto ? new GridModel(t.grid_auto) : null,
        dur, buf: null, sr: 0, playhead: 0, moved: false, view: null, peaks: null, msg: "",
        armed: false, armX: null};
  gridDrag = null;
  gridDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="gridDlgT">Caler la grille</h2>
      <div class="dlg-file">${ic("disc", "sm")}<b>${esc(t.artist)} - ${esc(t.title)}</b><span class="num" id="geSrc"></span></div></div>
      <button class="btn-icon" data-ge="close" aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <p class="ge-help"><b>Écouter</b> (ou <kbd>Espace</kbd>) joue depuis la tête de lecture ; l'onde défile dessous. <kbd>En boucle</kbd> reboucle sur 4 mesures (16 temps) à partir du départ, sinon la lecture va jusqu'à la fin du son. Si la grille est juste, chaque clic tombe <b>pile sur le kick</b>. <b>Glisse l'onde</b> (à gauche : avance, à droite : recule) pour te déplacer sur tout le son, même pendant la lecture : le son se coupe pendant le glisser et reprend au relâchement depuis la nouvelle position. La <b>vue d'ensemble</b>, en haut, montre le son entier : la ligne blanche est la tête de lecture, et le cadre de la zone affichée entoure la partie du son montrée en dessous. <b>Clique ou glisse dedans</b> pour y amener la tête de lecture (pendant la lecture, elle reprend depuis là). <b>Molette</b> : zoom autour de la tête de lecture, <b>Vue large</b> : ≈ 16 mesures, <b>Loupe</b> : 2 temps. Un clic sans glisser ne modifie jamais la grille, sauf avec <b>Placer le temps 1</b> armé : une ligne marquée « 1 » suit la souris sur l'onde et un clic pose le temps 1 exactement là, puis désarme le bouton (glisser l'onde reste possible ; <kbd>Échap</kbd> désarme d'abord). La carte <b>Calage</b> : <kbd>←</kbd> <kbd>→</kbd> décale la grille de 1 ms (<kbd>Maj</kbd> : 10 ms), <kbd>Alt</kbd>+clic sur un temps : en faire le temps 1, <kbd>Ctrl</kbd>+<kbd>Z</kbd> : annuler, <kbd>Échap</kbd> : désarmer ou fermer. Carte <b>BPM</b> : <b>TAP</b> ou <kbd>T</kbd> tape le tempo au rythme du son ; la moyenne des taps s'applique dès le 4e tap, arrondie au dixième et ancrée sur la tête de lecture, et la série repart après 2 s sans tap. Carte <b>Écoute</b> : les curseurs <b>Son</b> et <b>Métronome</b> règlent chacun leur volume (en %, mémorisé, indépendant du volume du lecteur), même pendant la lecture.</p>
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
function gridGains() {  // gains du son et du métronome pour l'AudioContext courant
  if (!gridCtx) return null;
  if (!gridNodes || gridNodes.ctx !== gridCtx) {
    const sound = gridCtx.createGain(), metronome = gridCtx.createGain();
    sound.connect(gridCtx.destination);
    metronome.connect(gridCtx.destination);
    gridNodes = {ctx: gridCtx, sound, metronome};
  }
  return gridNodes;
}
function gridApplyVol() {  // appliqué tout de suite, y compris aux clics déjà programmés
  const n = gridGains();
  if (!n) return;
  n.sound.gain.value = GRID_VOL.sound;
  n.metronome.gain.value = GRID_VOL.metronome;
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
  gridApplyVol();
  gridSyncVol();
}
function wavRate(bytes) {  // fréquence d'échantillonnage lue dans le bloc « fmt » du WAV
  const v = new DataView(bytes);
  for (let o = 12; o + 8 <= v.byteLength; o += 8 + v.getUint32(o + 4, true) + (v.getUint32(o + 4, true) & 1)) {
    if (v.getUint32(o, false) === 0x666d7420) return v.getUint32(o + 12, true);  // "fmt "
  }
  return 0;
}

async function loadSound() {
  const my = GE;
  if (!my) return;
  $("#geLoad").hidden = false;
  $("#geLoad").textContent = "Chargement du son…";
  try {
    const r = await fetch(`/api/segment?id=${my.t.id}&whole=1`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    const total = parseFloat(r.headers.get("X-Duration"));
    if (my !== GE) return;
    if (isFinite(total) && total > 0) { my.dur = total; gridOvDraw(); }
    const bytes = await r.arrayBuffer(), sr = wavRate(bytes);
    if (my !== GE) return;
    // décodé à la fréquence du fichier : mêmes échantillons que l'analyse (pas de rééchantillonnage)
    if (!gridCtx || (sr && gridCtx.sampleRate !== sr)) { try { gridCtx?.close(); } catch {} gridCtx = new AudioContext(sr ? {sampleRate: sr} : {}); }
    gridApplyVol();  // gains du son et du métronome pour cet AudioContext
    const buf = await gridCtx.decodeAudioData(bytes);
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
  if (!my?.t.local_path) return;
  const peaks = await fetchPeaks(my.t.local_path);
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

function syncControls(force = false) {  // force : réécrit le champ BPM même s'il a le focus (validation)
  if (!GE) return;
  const m = GE.model, bpmEl = $("#geBpm");
  if (force || document.activeElement !== bpmEl) bpmEl.value = (+m.bpm.toFixed(3)).toString();
  $("#geBar").textContent = `premier temps du fichier = temps ${m.beatNum(m.firstBeat())}`;
  const unsure = GE.src0 === "auto" && !GE.t.grid.sure;
  $("#geState").innerHTML = m.dirty ? "<b>Modifiée</b> : pas encore enregistrée"
    : GE.src0 === "manual" ? "Grille calée à la main"
    : GE.src0 === "rekordbox" ? `Grille reprise de rekordbox${GE.t.grid.markers > 1 ? ` (<b>${GE.t.grid.markers} marqueurs</b> : l'enregistrer ici la remplace par une grille à tempo fixe)` : ""}`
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

function gridOvDraw() {  // vue d'ensemble : son entier, tête de lecture et zone affichée par l'onde zoomée
  const cv = GE && $("#geOvCv");
  if (!cv) return;
  const box = cv.parentElement, dpr = window.devicePixelRatio || 1;
  const w = box.clientWidth, h = box.clientHeight;
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const ov = new GridModel.GridOverview({duration: GE.dur, width: w}), px = ov.xAt(GE.playhead);
  drawPeaks(ctx, GE.peaks, w, h, px);  // même rendu que le lecteur (un trait si l'onde n'est pas disponible)
  if (GE.buf && GE.view && GE.dur) {  // cadre de la zone affichée, seulement quand l'onde zoomée montre le son
    const {x0, x1} = ov.zone(GE.view);
    ctx.fillStyle = "rgba(255,255,255,.12)"; ctx.fillRect(x0, 0, x1 - x0, h);
    ctx.fillStyle = "rgba(255,255,255,.7)"; ctx.fillRect(x0, 0, 1, h); ctx.fillRect(Math.max(x0, x1 - 1), 0, 1, h);
  }
  ctx.fillStyle = "#fff"; ctx.fillRect(Math.max(0, Math.min(px - 0.75, w - 1.5)), 0, 1.5, h);
}
function gridOvSeek(clientX, r) {  // la tête de lecture va à l'endroit cliqué de la vue d'ensemble
  GE.moved = true;
  gridMoveHead(new GridModel.GridOverview({duration: GE.dur, width: r.width}).timeAt(clientX - r.left));
  gridDraw();
}

function gridDraw() {
  gridOvDraw();
  if (!GE?.buf || !GE.view) { if (GE) syncControls(); return; }
  const cv = $("#geCv"), box = cv.parentElement, dpr = window.devicePixelRatio || 1;
  const w = box.clientWidth, h = box.clientHeight;
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const {a, b} = GE.view, span = b - a, X = t => (t - a) / span * w, mid = h / 2;
  const P = getComputedStyle(document.documentElement).getPropertyValue("--p-rgb").trim() || "198,255,61";
  // forme d'onde du son décodé (min/max par colonne, tous canaux confondus, sans copie mono)
  const sr = GE.sr, buf = GE.buf, n = buf.length;
  const chs = Array.from({length: buf.numberOfChannels}, (_, c) => buf.getChannelData(c));
  ctx.fillStyle = "#6b6b78";
  for (let x = 0; x < w; x++) {
    const s0 = Math.max(0, Math.floor((a + x / w * span) * sr));
    const s1 = Math.min(n, Math.ceil((a + (x + 1) / w * span) * sr));
    if (s1 <= s0) continue;
    let lo = 0, hi = 0;
    for (let c = 0; c < chs.length; c++) {
      const d = chs[c];
      for (let i = s0; i < s1; i++) { const v = d[i]; if (v < lo) lo = v; if (v > hi) hi = v; }
    }
    ctx.fillRect(x, mid - hi * (mid - 14), 1, Math.max(1, (hi - lo) * (mid - 14)));
  }
  // grille de l'analyse (repères discrets en bas), si on l'a modifiée (seulement sur le son, pas avant 0 ni après la fin)
  const v0 = Math.max(a, 0), v1 = Math.min(b, GE.dur);
  const model = GE.model;
  if (GE.autoModel && (model.dirty || GE.src0 === "manual" || GE.src0 === "rekordbox")) {
    const am = GE.autoModel;
    ctx.fillStyle = "rgba(255,255,255,.28)";
    for (let k = am.beatAtOrAfter(v0); am.beatTime(k) <= v1; k++) ctx.fillRect(X(am.beatTime(k)) - 0.5, h - 9, 1, 9);
  }
  // grille : temps 1 de la mesure en couleur d'accent, avec le numéro de mesure
  ctx.font = "600 11px Consolas, monospace";
  for (let k = model.beatAtOrAfter(v0); model.beatTime(k) <= v1; k++) {
    const x = X(model.beatTime(k)), one = model.beatNum(k) === 1;
    ctx.fillStyle = one ? `rgba(${P},.95)` : "rgba(255,255,255,.35)";
    ctx.fillRect(x - (one ? 1 : 0.5), 12, one ? 2 : 1, h - 24);
    if (one && span < 40) { ctx.fillStyle = `rgb(${P})`; ctx.fillText(String(model.barNum(k)), x + 3, 10); }
    else if (span < 3) { ctx.fillStyle = "rgba(255,255,255,.55)"; ctx.fillText(String(model.beatNum(k)), x + 3, 10); }
  }
  // « Placer le temps 1 » armé : la ligne marquée « 1 » suit la souris sur l'onde zoomée
  if (GE.armed && GE.armX != null) {
    const x = Math.max(0, Math.min(w, GE.armX));
    ctx.save();
    ctx.fillStyle = `rgba(${P},.95)`;
    ctx.fillRect(x - 0.75, 0, 1.5, h);
    const bx = x + 18 > w ? Math.max(0, x - 18) : x + 4;
    ctx.fillStyle = `rgb(${P})`;
    ctx.fillRect(bx, 2, 14, 14);
    ctx.fillStyle = "#0a0a0b";
    ctx.font = "700 11px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("1", bx + 7, 9);
    ctx.restore();
  }
  // tête de lecture fixe au centre de la vue
  ctx.fillStyle = "#fff";
  ctx.fillRect(w / 2 - 0.75, 0, 1.5, h);
  syncControls();
}

/* écoute : depuis la tête de lecture, l'onde défile dessous ; le métronome est programmé sur la même horloge
   Web Audio par fenêtres glissantes d'environ 1 s. « En boucle » reboucle sur 16 temps à partir du départ ;
   sinon la lecture va jusqu'à la fin du son. Un changement de grille reprogramme les clics à venir. */
function gridPlayPos(now = gridCtx?.currentTime ?? 0) {
  const g = GE, p = g?.play;
  if (!p) return g?.playhead ?? 0;
  const el = Math.max(0, now - p.t0);
  if (p.loopLen > 0) return p.start + ((p.anchor - p.start) + el) % p.loopLen;
  return Math.min(g.dur, p.anchor + el);
}
function gridClearClicks(p) {
  p.clicks.forEach(o => { try { o.stop(); } catch {} });
  p.clicks = [];
  p.pending = null;
}
function gridClick(p, when, accent) {
  const ctx = gridCtx, o = ctx.createOscillator(), g = ctx.createGain();
  o.frequency.value = accent ? 2000 : 1300;  // le temps 1 reste plus aigu
  g.gain.setValueAtTime(0.0001, when);
  g.gain.exponentialRampToValueAtTime(0.5, when + 0.002);
  g.gain.exponentialRampToValueAtTime(0.0001, when + 0.04);
  o.connect(g).connect(gridGains().metronome);  // volume du métronome appliqué aussi aux clics déjà programmés
  o.start(when); o.stop(when + 0.05);
  p.clicks.push(o);
  o.onended = () => { const i = p.clicks.indexOf(o); if (i >= 0) p.clicks.splice(i, 1); };
}
function gridPlanClicks(at, when, p) {  // (re)part des clics depuis la position `at` du son, à l'instant `when`
  gridClearClicks(p);
  p.seq = new GridModel.GridMetronome(GE.model, {from: p.start, loopLength: p.loopLen, at});
  p.lastPos = at;
  p.nextWhen = when;
  gridScheduleClicks();
}
function gridScheduleClicks() {  // programme les clics des ~1 prochaines secondes d'horloge Web Audio
  const g = GE, p = g?.play;
  if (!p) return;
  const ctx = gridCtx, now = ctx.currentTime, horizon = now + GRID_CLICK_HORIZON;
  const pos = gridPlayPos(now);
  if (p.loopLen === 0 && pos >= g.dur) return;  // fin du son : plus rien à programmer
  if (p.nextWhen < now - 0.5) { gridPlanClicks(pos, now, p); return; }  // onglet ralenti : on se recale
  for (let guard = 0; guard < 64; guard++) {
    if (!p.pending) {
      const c = p.seq.next();
      if (p.loopLen === 0 && c.pos > g.dur) return;
      let dt = c.pos - p.lastPos;
      if (p.loopLen > 0 && dt < 0) dt += p.loopLen;
      p.pending = {c, when: p.nextWhen + dt};
    }
    const {c, when} = p.pending;
    if (when >= horizon) return;
    p.pending = null;
    p.lastPos = c.pos;
    p.nextWhen = when;
    if (when >= now - 0.005) gridClick(p, when, c.accent);
  }
}
function gridStop() {
  const g = GE, p = g?.play;
  if (p) {
    g.playhead = gridPlayPos();  // à l'arrêt, la tête reste à la position atteinte
    clearInterval(p.timer);
    cancelAnimationFrame(p.raf);
    gridClearClicks(p);
    try { p.src.onended = null; p.src.stop(); } catch {}
    try { p.src.disconnect(); } catch {}
    g.play = null;
    if (g.view) gridSetSpan(g.view.b - g.view.a);
  }
  const btn = $("#gePlay");
  if (btn) btn.innerHTML = `${ic("play", "sm")}Écouter`;
  if (g?.buf) gridDraw();
}
function gridPlay() {
  gridStop();
  const g = GE;
  if (!g?.buf || !g.view) return;
  const ctx = gridCtx;
  ctx.resume().catch(() => {});
  const m = g.model;
  let from = Math.max(0, Math.min(g.dur, g.playhead));
  if (from >= g.dur - 0.01) from = 0;  // au bout du son, on repart du début
  let loopLen = $("#geLoop")?.checked ? Math.min(GRID_LOOP_BEATS * m.period, g.dur - from) : 0;
  if (loopLen < m.period / 4) loopLen = 0;  // pas la place de boucler 4 mesures
  const t0 = ctx.currentTime + 0.06;
  const src = ctx.createBufferSource();
  src.buffer = g.buf; src.connect(gridGains().sound);
  if (loopLen > 0) { src.loop = true; src.loopStart = from; src.loopEnd = from + loopLen; }
  const p = {src, t0, start: from, anchor: from, loopLen, clicks: [], seq: null, pending: null,
             lastPos: from, nextWhen: t0, timer: 0, raf: 0};
  g.play = p;
  src.start(t0, from);
  gridPlanClicks(from, t0, p);
  p.timer = setInterval(gridScheduleClicks, GRID_CLICK_TICK);
  src.onended = () => {
    if (GE?.play !== p) return;
    g.playhead = g.dur;
    gridStop();
  };
  $("#gePlay").innerHTML = `${ic("pause", "sm")}Arrêter`;
  const frame = () => {
    if (GE?.play !== p) return;
    g.playhead = gridPlayPos();
    gridSetSpan(g.view.b - g.view.a);  // vue recentrée : l'onde défile sous la tête de lecture fixe
    gridDraw();
    p.raf = requestAnimationFrame(frame);
  };
  frame();
}
function gridRestart() {  // relance depuis la position courante (« en boucle » changé pendant la lecture)
  if (!GE?.play) return;
  gridStop();
  gridPlay();
}
function gridRestartSource(p, pos, loopLen, now) {  // BPM changé en boucle : nouvelles bornes de boucle
  const ctx = gridCtx, src = ctx.createBufferSource();
  try { p.src.onended = null; p.src.stop(); } catch {}
  try { p.src.disconnect(); } catch {}
  src.buffer = GE.buf; src.connect(gridGains().sound);
  const t0 = now + 0.02;
  if (loopLen > 0) { src.loop = true; src.loopStart = p.start; src.loopEnd = p.start + loopLen; }
  src.start(t0, pos);
  p.src = src; p.t0 = t0; p.anchor = pos; p.loopLen = loopLen;
  src.onended = () => {
    if (GE?.play !== p) return;
    GE.playhead = GE.dur;
    gridStop();
  };
}
function gridReplay() {  // modification de la grille : les clics à venir sont reprogrammés tout de suite
  const g = GE;
  if (!g) return;
  const p = g.play;
  if (!p) { gridDraw(); return; }
  const now = gridCtx.currentTime, pos = gridPlayPos(now);
  let when = now;
  if (p.loopLen > 0) {
    const loopLen = Math.min(GRID_LOOP_BEATS * g.model.period, g.dur - p.start);
    if (Math.abs(loopLen - p.loopLen) > 1e-9) {
      gridRestartSource(p, pos, Math.max(0, loopLen), now);
      when = p.t0;
    }
  }
  gridPlanClicks(pos, when, p);
}

/* modifications de la grille : le modèle porte l'état, l'historique et les messages */
const gridAnchor = () => GE ? GE.playhead : 0;
function gridOp(op) {  // toute opération qui modifie la grille : reprogramme les clics ou redessine
  const msg = op();
  if (msg != null) GE.msg = msg;
  gridReplay();
}
function bpmOp(op) {  // BPM refusé ou inchangé : pas de changement d'état, simple redessin
  const before = GE.model.history.length;
  const msg = op();
  if (msg != null) GE.msg = msg;
  if (GE.model.history.length !== before) gridReplay(); else gridDraw();
}
function gridTap() {  // TAP / touche T : horodatage pris à l'appui, ancré sur la tête de lecture
  if (!GE) return;
  const m = GE.model, before = m.snapshot();
  const msg = m.tap(performance.now(), gridAnchor());
  if (msg != null) GE.msg = msg;
  const after = m.snapshot();
  const changed = after.bpm !== before.bpm || after.inizio !== before.inizio || after.battito !== before.battito;
  if (changed) gridReplay(); else gridDraw();
  clearTimeout(gridTapTimer);
  gridTapTimer = setTimeout(() => {  // 2 s sans tap (marge du « plus de 2 s » du modèle) : la série s'efface
    gridTapTimer = 0;
    if (!GE) return;
    GE.model.clearTaps();
    gridDraw();
  }, 2050);
}
function undoGrid() {
  const msg = GE.model.undo();
  if (msg == null) return;
  clearTimeout(gridTapTimer); gridTapTimer = 0;
  GE.msg = msg;
  gridReplay();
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
  else if (act === "n") gridOp(() => GE.model.shift(+d.d));
  else if (act === "half") gridOp(() => GE.model.shiftHalfBeat());
  else if (act === "b") bpmOp(() => GE.model.nudgeBpm(+d.d, gridAnchor()));
  else if (act === "round") bpmOp(() => GE.model.roundBpm(gridAnchor()));
  else if (act === "x") bpmOp(() => GE.model.scaleBpm(+d.f, gridAnchor()));
  else if (act === "bar") gridOp(() => GE.model.moveBeatOne(+d.d));
  else if (act === "place") gridTogglePlace();
  else if (act === "tap") { if (e.detail === 0) gridTap(); }  // Entrée sur le bouton focalisé (le pointeur tape sur pointerdown)
  else if (act === "reset" && (GE.src0 === "auto" || GE.src0 === "none")) {  // rien d'enregistré : on revient juste à l'analyse
    GE.msg = GE.model.resetToAnalysis(GE.auto);
    gridReplay();
  }
  else if (act === "undo") undoGrid();
  else if (act === "reset") gridSave(true);
  else if (act === "save") gridSave(false);
});
gridDlg.addEventListener("change", e => {
  if (!GE) return;
  if (e.target.id === "geLoop") { gridRestart(); return; }
  if (e.target.id === "geBpm") {
    const v = parseFloat(String(e.target.value).replace(",", "."));
    if (isFinite(v)) bpmOp(() => GE.model.setBpm(v, gridAnchor()));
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
  if (!GE || typing || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  const dlt = (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 0.01 : 0.001);
  gridOp(() => GE.model.shift(dlt));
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
    return gridOp(() => GE.model.placeBeatOneAt(t));
  }
  if (d.alt) {  // Alt+clic sur un temps : en faire le temps 1 (un clic simple ne modifie jamais la grille)
    const t = GE.view.a + (e.clientX - d.r.left) / d.r.width * (GE.view.b - GE.view.a);
    GE.msg = GE.model.setBeatOneAtBeat(GE.model.beatNear(t));
    return gridReplay();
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
  const t = GE.t;
  let body = {id: t.id, reset: true};
  if (!reset) body = {id: t.id, ...GE.model.forSave()};  // premier temps ramené dans la première mesure, battito recalculé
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
