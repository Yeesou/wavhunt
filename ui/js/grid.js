/* Wavhunt : caler la grille d'un son (BPM, premier temps, temps 1 de la mesure) à l'écoute, avant rekordbox.
   Le son entier est chargé une fois ; la tête de lecture reste fixe au centre de l'onde zoomée et on fait défiler
   le son en glissant l'onde (vers la gauche on avance, vers la droite on recule). Un clic simple sur l'onde ne
   modifie jamais la grille. L'écoute joue la zone autour de la tête de lecture avec un métronome sur la même horloge
   Web Audio : si la grille est juste, chaque clic tombe pile sur le kick ; sinon on entend un « flam ».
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
let GE = null;               // état de l'éditeur
let gridCtx = null;          // AudioContext (réutilisé)
let gridDrag = null;         // glisser en cours sur l'onde

function openGrid(t) {
  gridStop();
  const g = t.grid || t.grid_auto;
  const dur = t.file?.duration || t.duration || 0;
  GE = {t, model: new GridModel({bpm: g?.bpm || 150, inizio: g?.inizio || 0, battito: g?.battito || 1}),
        src0: t.grid?.src || "none", auto: t.grid_auto, autoModel: t.grid_auto ? new GridModel(t.grid_auto) : null,
        dur, buf: null, sr: 0, playhead: 0, view: null, loop: true, msg: ""};
  gridDrag = null;
  gridDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="gridDlgT">Caler la grille</h2>
      <div class="dlg-file">${ic("disc", "sm")}<b>${esc(t.artist)} - ${esc(t.title)}</b><span class="num" id="geSrc"></span></div></div>
      <button class="btn-icon" data-ge="close" aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <p class="ge-help">Écoute avec le métronome : si la grille est juste, chaque clic tombe <b>pile sur le kick</b>. <b>Glisse l'onde</b> (à gauche : avance, à droite : recule) pour te déplacer sur tout le son : la tête de lecture reste au centre. <b>Molette</b> : zoom autour de la tête de lecture, <b>Vue large</b> : ≈ 16 mesures, <b>Loupe</b> : 2 temps. Un clic sans glisser ne modifie jamais la grille. <kbd>←</kbd> <kbd>→</kbd> décale la grille de 1 ms (<kbd>Maj</kbd> : 10 ms), <kbd>Alt</kbd>+clic sur un temps : en faire le temps 1, <kbd>Ctrl</kbd>+<kbd>Z</kbd> : annuler, <kbd>Espace</kbd> : écouter.</p>
    <div class="ge-nav">
      <button class="btn sm" data-ge="prev" title="16 mesures avant">${ic("play", "sm flip")}16 mesures</button>
      <input type="range" id="gePos" min="0" max="${Math.max(1, Math.floor(dur))}" step="1" aria-label="Position dans le son">
      <button class="btn sm" data-ge="next" title="16 mesures après">16 mesures${ic("play", "sm")}</button>
      <span class="num" id="geWin"></span>
    </div>
    <div class="ge-wave"><canvas id="geCv"></canvas><div class="ge-load" id="geLoad">Chargement du son…</div></div>
    <div class="ge-zoom"><button class="btn sm" data-ge="wide">Vue large</button><button class="btn sm" data-ge="loupe">Loupe (2 temps)</button>
      <button class="btn sm" data-ge="undo" id="geUndo" title="Annuler la dernière modification (Ctrl+Z)" disabled>↶ Annuler</button>
      <span class="ge-msg" id="geMsg" aria-live="polite"></span></div>
    <div class="ge-ctl">
      <div class="ge-grp"><span class="ge-lbl">Écoute</span>
        <button class="btn btn-primary sm" data-ge="play" id="gePlay">${ic("play", "sm")}Écouter avec le métronome</button>
        <label class="chk"><input type="checkbox" id="geLoop" checked> en boucle</label></div>
      <div class="ge-grp"><span class="ge-lbl">Premier temps</span>
        <button class="btn sm" data-ge="n" data-d="-0.01">−10 ms</button><button class="btn sm" data-ge="n" data-d="-0.001">−1 ms</button>
        <button class="btn sm" data-ge="n" data-d="0.001">+1 ms</button><button class="btn sm" data-ge="n" data-d="0.01">+10 ms</button>
        <button class="btn sm" data-ge="half" title="Décaler d'un demi-temps (grille sur le contretemps)">½ temps</button></div>
      <div class="ge-grp"><span class="ge-lbl">BPM</span>
        <button class="btn sm" data-ge="b" data-d="-0.01">−0,01</button>
        <input type="number" id="geBpm" step="0.01" min="40" max="300" aria-label="BPM">
        <button class="btn sm" data-ge="b" data-d="0.01">+0,01</button>
        <button class="btn sm" data-ge="round" title="BPM entier (les DAW travaillent en BPM entiers)">Arrondir</button>
        <button class="btn sm" data-ge="x" data-f="0.5">÷2</button><button class="btn sm" data-ge="x" data-f="2">×2</button></div>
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
  syncControls();
  loadSound();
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
    if (isFinite(total) && total > 0) { my.dur = total; $("#gePos").max = Math.max(1, Math.floor(total)); }
    const bytes = await r.arrayBuffer(), sr = wavRate(bytes);
    if (my !== GE) return;
    // décodé à la fréquence du fichier : mêmes échantillons que l'analyse (pas de rééchantillonnage)
    if (!gridCtx || (sr && gridCtx.sampleRate !== sr)) { try { gridCtx?.close(); } catch {} gridCtx = new AudioContext(sr ? {sampleRate: sr} : {}); }
    const buf = await gridCtx.decodeAudioData(bytes);
    if (my !== GE) return;
    my.buf = buf; my.sr = buf.sampleRate; my.dur = buf.duration;
    my.playhead = Math.max(0, Math.min(my.dur, my.dur / 3));  // premier tiers : là où le kick tourne en général
    gridSetSpan(GRID_WIDE_BARS * 4 * my.model.period);
    $("#gePos").max = Math.max(1, Math.floor(my.dur));
    $("#geLoad").hidden = true;
    gridDraw();
  } catch (e) {
    if (my === GE) $("#geLoad").textContent = "Son illisible : " + e.message;
  }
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

function syncControls() {
  if (!GE) return;
  const m = GE.model;
  $("#geBpm").value = (+m.bpm.toFixed(3)).toString();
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
  $("#geMsg").textContent = GE.msg || "";
  if (GE.view) $("#geWin").textContent = `${fmtDur(Math.max(0, GE.view.a))} → ${fmtDur(Math.min(GE.dur, GE.view.b))}`;
  if (GE.buf) {
    const pos = $("#gePos"), max = Math.max(1, Math.floor(GE.dur));
    pos.max = max;
    pos.value = Math.max(0, Math.min(max, Math.floor(GE.playhead)));
  }
}

function gridDraw(playPos = null) {
  if (!GE?.buf || !GE.view) return;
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
  if (playPos != null && playPos >= a && playPos <= b) { ctx.fillStyle = `rgba(${P},.9)`; ctx.fillRect(X(playPos) - 0.5, 0, 1, h); }
  // tête de lecture fixe au centre de la vue
  ctx.fillStyle = "#fff";
  ctx.fillRect(w / 2 - 0.75, 0, 1.5, h);
  syncControls();
}

/* écoute : la zone autour de la tête de lecture + clics du métronome sur la même horloge Web Audio */
function gridStop() {
  if (!GE) return;
  try { GE.srcNode?.stop(); } catch {}
  (GE.clicks || []).forEach(o => { try { o.stop(); } catch {} });
  GE.srcNode = null; GE.clicks = []; cancelAnimationFrame(GE.raf || 0);
  const btn = $("#gePlay");
  if (btn) btn.innerHTML = `${ic("play", "sm")}Écouter avec le métronome`;
}
function gridPlay() {
  gridStop();
  if (!GE?.buf || !GE.view) return;
  const ctx = gridCtx; ctx.resume();
  // au moins 4 mesures à l'écoute, même quand la vue est zoomée sur un kick
  const m = GE.model, P = m.period;
  const end = GE.buf.duration, need = 16 * P, c = GE.playhead;
  let from = Math.max(0, GE.view.a), to = Math.min(GE.view.b, end);
  if (to - from < need) { from = Math.max(0, Math.min(c - need / 2, end - need)); to = Math.min(end, from + need); }
  if (to <= from) return;
  const t0 = ctx.currentTime + 0.06;
  const src = ctx.createBufferSource();
  src.buffer = GE.buf; src.connect(ctx.destination);
  src.start(t0, from, to - from);
  GE.clicks = [];
  for (let k = m.beatAtOrAfter(from); m.beatTime(k) < to; k++) {
    const when = t0 + (m.beatTime(k) - from), o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = m.beatNum(k) === 1 ? 2000 : 1300;
    g.gain.setValueAtTime(0.0001, when); g.gain.exponentialRampToValueAtTime(0.5, when + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, when + 0.04);
    o.connect(g).connect(ctx.destination); o.start(when); o.stop(when + 0.05);
    GE.clicks.push(o);
  }
  GE.srcNode = src;
  src.onended = () => { if (GE?.srcNode === src) { if ($("#geLoop")?.checked) gridPlay(); else gridStop(); } };
  $("#gePlay").innerHTML = `${ic("pause", "sm")}Arrêter`;
  const frame = () => {
    if (GE?.srcNode !== src) return;
    gridDraw(Math.min(to, from + (ctx.currentTime - t0)));
    GE.raf = requestAnimationFrame(frame);
  };
  frame();
}
const gridReplay = () => { if (GE?.srcNode) gridPlay(); else gridDraw(); };

/* modifications de la grille : le modèle porte l'état, l'historique et les messages */
const gridAnchor = () => GE ? GE.playhead : 0;
function gridOp(op) {  // toute opération qui modifie la grille : relance l'écoute ou redessine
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
function undoGrid() {
  const msg = GE.model.undo();
  if (msg == null) return;
  GE.msg = msg;
  gridReplay();
}

gridDlg.addEventListener("click", async e => {
  if (!GE) return;
  const b = e.target.closest("[data-ge]");
  if (!b) return;
  const d = b.dataset, act = d.ge;
  if (act === "close") gridClose();
  else if (act === "play") { GE.srcNode ? gridStop() : gridPlay(); }
  else if (act === "prev" || act === "next") { gridStop(); gridMoveHead(GE.playhead + (act === "next" ? 1 : -1) * 64 * GE.model.period); gridDraw(); }
  else if (act === "wide") { gridSetSpan(GRID_WIDE_BARS * 4 * GE.model.period); gridReplay(); }
  else if (act === "loupe") { gridSetSpan(GRID_LOUPE_BEATS * GE.model.period); gridReplay(); }
  else if (act === "n") gridOp(() => GE.model.shift(+d.d));
  else if (act === "half") gridOp(() => GE.model.shiftHalfBeat());
  else if (act === "b") bpmOp(() => GE.model.nudgeBpm(+d.d, gridAnchor()));
  else if (act === "round") bpmOp(() => GE.model.roundBpm(gridAnchor()));
  else if (act === "x") bpmOp(() => GE.model.scaleBpm(+d.f, gridAnchor()));
  else if (act === "bar") gridOp(() => GE.model.moveBeatOne(+d.d));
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
  if (e.target.id === "geBpm") { const v = parseFloat(String(e.target.value).replace(",", ".")); if (isFinite(v)) bpmOp(() => GE.model.setBpm(v, gridAnchor())); else syncControls(); }
});
gridDlg.addEventListener("input", e => {
  if (!GE?.buf || e.target.id !== "gePos") return;
  if (GE.srcNode) gridStop();
  gridMoveHead(+e.target.value);
  gridDraw();
});
gridDlg.addEventListener("cancel", e => { e.preventDefault(); gridClose(); });
gridDlg.addEventListener("keydown", e => {
  e.stopPropagation();  // pas de raccourcis de la page derrière (Échap fermerait la fiche, espace lancerait le lecteur)
  const typing = /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
  if (GE && e.key === " " && !typing) { e.preventDefault(); if (!e.repeat) GE.srcNode ? gridStop() : gridPlay(); return; }
  if (GE && !typing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undoGrid(); return; }
  if (!GE || typing || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  const dlt = (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 0.01 : 0.001);
  gridOp(() => GE.model.shift(dlt));
});
gridDlg.addEventListener("keyup", e => {  // Espace = écoute partout : pas de clic sur le bouton qui a le focus
  if (e.key === " " && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) e.preventDefault();
});
gridDlg.addEventListener("pointerdown", e => {
  if (!GE?.buf || !GE.view || e.target.id !== "geCv" || e.button !== 0) return;
  const r = e.target.getBoundingClientRect();
  if (!r.width) return;
  gridDrag = {x0: e.clientX, r, span: GE.view.b - GE.view.a, head0: GE.playhead, moved: false, alt: e.altKey,
              wasPlaying: !!GE.srcNode, stopped: false};
  try { e.target.setPointerCapture(e.pointerId); } catch {}
});
gridDlg.addEventListener("pointermove", e => {
  if (!gridDrag || !GE?.buf) return;
  const dx = e.clientX - gridDrag.x0;
  if (!gridDrag.moved) {
    if (Math.abs(dx) < 5) return;  // clic sans glisser
    gridDrag.moved = true;
    if (gridDrag.wasPlaying) { gridStop(); gridDrag.stopped = true; }
  }
  gridMoveHead(gridDrag.head0 - dx / gridDrag.r.width * gridDrag.span);
  gridDraw();
});
gridDlg.addEventListener("pointerup", e => {
  if (!gridDrag || !GE?.buf) { gridDrag = null; return; }
  const d = gridDrag;
  gridDrag = null;
  if (d.moved) { if (d.stopped) gridPlay(); else gridDraw(); return; }  // le son reprend depuis la nouvelle position
  if (d.alt) {  // Alt+clic sur un temps : en faire le temps 1 (un clic simple ne modifie jamais la grille)
    const t = GE.view.a + (e.clientX - d.r.left) / d.r.width * (GE.view.b - GE.view.a);
    GE.msg = GE.model.setBeatOneAtBeat(GE.model.beatNear(t));
    return gridReplay();
  }
});
gridDlg.addEventListener("pointercancel", () => {
  const d = gridDrag;
  gridDrag = null;
  if (d?.stopped && GE?.buf) gridPlay();
});
gridDlg.addEventListener("wheel", e => {
  if (!GE?.buf || !GE.view || e.target.id !== "geCv") return;
  e.preventDefault();
  const f = e.deltaY > 0 ? 1.25 : 0.8;
  gridSetSpan((GE.view.b - GE.view.a) * f);
  gridReplay();
}, {passive: false});
new ResizeObserver(() => GE && gridDraw()).observe(gridDlg);

function gridClose() {
  if (GE?.model.dirty && !confirm("Fermer sans enregistrer la grille modifiée ?")) return;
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
    gridDrag = null;
    gridStop(); GE = null; gridDlg.close();
    renderSide(); renderRows(); renderTodo(); if (OPEN === t.id) renderDrawer(t.id);
    toast(reset ? "Grille : retour à celle de l'analyse" : `Grille enregistrée : ${fmtBpm(body.bpm)} BPM · envoyée à rekordbox.xml`);
    if (r.tag_error) toast(`BPM pas écrit dans le fichier (ouvert dans rekordbox ?) : ${r.tag_error}`, true);
  } catch (err) { toast(err.message, true); if ($("#geSave")) $("#geSave").disabled = false; }
}
