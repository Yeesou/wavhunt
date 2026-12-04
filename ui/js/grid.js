/* Wavhunt : caler la grille d'un son (BPM, premier temps, temps 1 de la mesure) à l'écoute, avant rekordbox.
   L'extrait est joué en Web Audio avec un métronome sur la même horloge : si la grille est juste, chaque clic tombe
   pile sur le kick ; sinon on entend un « flam ». Clic sur un kick : la ligne de grille la plus proche s'y cale.
   La grille est dans le temps du son décodé ; le décalage des MP3 « gapless » est ajouté à l'export (keys.grid). */
"use strict";

const gridDlg = document.createElement("dialog");
gridDlg.className = "dlg dlg-grid";
gridDlg.setAttribute("aria-labelledby", "gridDlgT");
document.body.appendChild(gridDlg);
const GRID_WIN = 24;      // secondes d'audio chargées autour de la position
let GE = null;            // état de l'éditeur
let gridCtx = null;       // AudioContext (réutilisé)

const gP = () => 60 / GE.bpm;
const beatTime = k => GE.inizio + k * gP();
const beatNear = t => Math.round((t - GE.inizio) / gP());
const beatNum = k => (((GE.battito - 1 + k) % 4) + 4) % 4 + 1;
const firstBeat = () => Math.ceil(-GE.inizio / gP() - 1e-9);  // premier temps du fichier (≥ 0 s)
const barNum = k => Math.floor((GE.battito - 1 + k) / 4) - Math.floor((GE.battito - 1 + firstBeat()) / 4) + 1;
const fmtMs = s => `${s >= 0 ? "+" : "−"}${Math.abs(s * 1000).toFixed(0)} ms`;

function openGrid(t) {
  const g = t.grid || t.grid_auto;
  const dur = t.file?.duration || t.duration || 0;
  GE = {t, bpm: g?.bpm || 150, inizio: g?.inizio || 0, battito: g?.battito || 1, src0: t.grid?.src || "none",
        auto: t.grid_auto, dirty: false, dur, buf: null, mono: null, bufStart: 0, view: null, loop: true, msg: ""};
  GE.orig = GE.cur = {bpm: GE.bpm, inizio: GE.inizio, battito: GE.battito};
  GE.hist = [];  // états précédents (Ctrl+Z)
  gridDlg.innerHTML = `
    <div class="dlg-head"><div><h2 id="gridDlgT">Caler la grille</h2>
      <div class="dlg-file">${ic("disc", "sm")}<b>${esc(t.artist)} - ${esc(t.title)}</b><span class="num" id="geSrc"></span></div></div>
      <button class="btn-icon" data-ge="close" aria-label="Fermer (Échap)">${ic("x")}</button></div>
    <p class="ge-help">Écoute avec le métronome : si la grille est juste, chaque clic tombe <b>pile sur le kick</b>. Sinon, <b>clique sur un kick</b> dans la forme d'onde : la ligne la plus proche s'y cale. <kbd>←</kbd> <kbd>→</kbd> décale de 1 ms (<kbd>Maj</kbd> : 10 ms), molette : zoom, <kbd>Alt</kbd>+clic sur un temps : en faire le temps 1, <kbd>Ctrl</kbd>+<kbd>Z</kbd> : annuler, <kbd>Espace</kbd> : écouter.</p>
    <div class="ge-nav">
      <button class="btn sm" data-ge="prev" title="16 mesures avant">${ic("play", "sm flip")}16 mesures</button>
      <input type="range" id="gePos" min="0" max="${Math.max(1, Math.floor(dur))}" step="1" aria-label="Position dans le son">
      <button class="btn sm" data-ge="next" title="16 mesures après">16 mesures${ic("play", "sm")}</button>
      <span class="num" id="geWin"></span>
    </div>
    <div class="ge-wave"><canvas id="geCv"></canvas><div class="ge-load" id="geLoad">Chargement de l'extrait…</div></div>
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
  loadAt(null);
}
function wavRate(bytes) {  // fréquence d'échantillonnage lue dans le bloc « fmt » du WAV
  const v = new DataView(bytes);
  for (let o = 12; o + 8 <= v.byteLength; o += 8 + v.getUint32(o + 4, true) + (v.getUint32(o + 4, true) & 1)) {
    if (v.getUint32(o, false) === 0x666d7420) return v.getUint32(o + 12, true);  // "fmt "
  }
  return 0;
}

async function loadAt(start) {
  gridStop();
  const id = GE.t.id, seg = (s, d) => fetch(`/api/segment?id=${id}&start=${s.toFixed(3)}&dur=${d}`);
  $("#geLoad").hidden = false;
  $("#geLoad").textContent = "Chargement de l'extrait…";
  try {
    const total = r => { const v = parseFloat(r.headers.get("X-Duration")); if (GE && isFinite(v) && v > 0) { GE.dur = v; $("#gePos").max = Math.max(1, Math.floor(v)); } };
    if (start == null) {  // ouverture : durée du fichier d'abord, puis un extrait vers le premier tiers (là où le kick tourne)
      if (!GE.dur) { const r0 = await seg(0, 1); if (!r0.ok) throw new Error((await r0.json().catch(() => ({}))).error || r0.statusText); total(r0); }
      start = Math.max(0, Math.min(GE.dur * 0.3, GE.dur - GRID_WIN));
    }
    start = Math.max(0, Math.min(start, Math.max(0, GE.dur - 4)));
    const r = await seg(start, GRID_WIN);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    total(r);
    const bytes = await r.arrayBuffer(), sr = wavRate(bytes);
    // décodé à la fréquence du fichier : mêmes échantillons que l'analyse (pas de rééchantillonnage)
    if (!gridCtx || (sr && gridCtx.sampleRate !== sr)) { try { gridCtx?.close(); } catch {} gridCtx = new AudioContext(sr ? {sampleRate: sr} : {}); }
    const buf = await gridCtx.decodeAudioData(bytes);
    if (!GE || GE.t.id !== id) return;
    const n = buf.length, mono = new Float32Array(n);
    for (let c = 0; c < buf.numberOfChannels; c++) { const d = buf.getChannelData(c); for (let i = 0; i < n; i++) mono[i] += d[i] / buf.numberOfChannels; }
    const a0 = Math.floor(+start.toFixed(3) * buf.sampleRate);  // 1er échantillon de l'extrait, comme le serveur
    Object.assign(GE, {buf, mono, sr: buf.sampleRate, a0, bufStart: a0 / buf.sampleRate, view: {a: a0 / buf.sampleRate, b: a0 / buf.sampleRate + buf.duration}});
    $("#gePos").value = Math.floor(start);
    $("#geLoad").hidden = true;
    gridDraw();
  } catch (e) { $("#geLoad").textContent = "Extrait illisible : " + e.message; }
}

function syncControls() {
  if (!GE) return;
  $("#geBpm").value = (+GE.bpm.toFixed(3)).toString();
  $("#geBar").textContent = `premier temps du fichier = temps ${beatNum(firstBeat())}`;
  const unsure = GE.src0 === "auto" && !GE.t.grid.sure;
  $("#geState").innerHTML = GE.dirty ? "<b>Modifiée</b> : pas encore enregistrée"
    : GE.src0 === "manual" ? "Grille calée à la main"
    : GE.src0 === "rekordbox" ? `Grille reprise de rekordbox${GE.t.grid.markers > 1 ? ` (<b>${GE.t.grid.markers} marqueurs</b> : l'enregistrer ici la remplace par une grille à tempo fixe)` : ""}`
    : unsure ? "<b>Grille de l'analyse incertaine</b> (kick irrégulier) : vérifie-la, puis enregistre pour l'envoyer à rekordbox"
    : GE.src0 === "auto" ? "Grille de l'analyse (calée sur le kick)" : "Aucune grille : règle le BPM et cale le premier temps";
  $("#geSrc").textContent = `${fmtBpm(GE.bpm)} BPM`;
  $("#geReset").hidden = !(GE.src0 === "manual" || GE.src0 === "rekordbox" || (GE.dirty && GE.auto));
  $("#geSave").disabled = !(GE.dirty || unsure || GE.src0 === "none");
  $("#geUndo").disabled = !GE.hist.length;
  $("#geMsg").textContent = GE.msg || "";
  if (GE.view) $("#geWin").textContent = `${fmtDur(GE.view.a)} → ${fmtDur(GE.view.b)}`;
}

function gridDraw(playhead = null) {
  if (!GE?.buf) return;
  const cv = $("#geCv"), box = cv.parentElement, dpr = window.devicePixelRatio || 1;
  const w = box.clientWidth, h = box.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const {a, b} = GE.view, span = b - a, X = t => (t - a) / span * w, mid = h / 2;
  const P = getComputedStyle(document.documentElement).getPropertyValue("--p-rgb").trim() || "198,255,61";
  // forme d'onde (min/max par colonne)
  const sr = GE.sr, m = GE.mono, i0 = Math.max(0, Math.floor((a - GE.bufStart) * sr)), i1 = Math.min(m.length, Math.ceil((b - GE.bufStart) * sr));
  const per = Math.max(1, (i1 - i0) / w);
  ctx.fillStyle = "#6b6b78";
  for (let x = 0; x < w; x++) {
    let lo = 0, hi = 0;
    const s0 = Math.floor(i0 + x * per), s1 = Math.min(i1, Math.floor(i0 + (x + 1) * per) + 1);
    for (let i = s0; i < s1; i++) { const v = m[i]; if (v < lo) lo = v; if (v > hi) hi = v; }
    ctx.fillRect(x, mid - hi * (mid - 14), 1, Math.max(1, (hi - lo) * (mid - 14)));
  }
  // grille de l'analyse (repères discrets en bas), si on l'a modifiée
  if (GE.auto && (GE.dirty || GE.src0 === "manual" || GE.src0 === "rekordbox")) {
    const Pa = 60 / GE.auto.bpm;
    ctx.fillStyle = "rgba(255,255,255,.28)";
    for (let k = Math.ceil((a - GE.auto.inizio) / Pa); GE.auto.inizio + k * Pa <= b; k++) ctx.fillRect(X(GE.auto.inizio + k * Pa) - 0.5, h - 9, 1, 9);
  }
  // grille : temps 1 de la mesure en couleur d'accent, avec le numéro de mesure
  ctx.font = "600 11px Consolas, monospace";
  for (let k = Math.ceil((a - GE.inizio) / gP()); beatTime(k) <= b; k++) {
    const x = X(beatTime(k)), one = beatNum(k) === 1;
    ctx.fillStyle = one ? `rgba(${P},.95)` : "rgba(255,255,255,.35)";
    ctx.fillRect(x - (one ? 1 : 0.5), 12, one ? 2 : 1, h - 24);
    if (one && span < 40) { ctx.fillStyle = `rgb(${P})`; ctx.fillText(String(barNum(k)), x + 3, 10); }
    else if (span < 3) { ctx.fillStyle = "rgba(255,255,255,.55)"; ctx.fillText(String(beatNum(k)), x + 3, 10); }
  }
  if (playhead != null && playhead >= a && playhead <= b) { ctx.fillStyle = "#fff"; ctx.fillRect(X(playhead), 0, 1.5, h); }
  syncControls();
}

/* écoute : extrait + clics du métronome sur la même horloge Web Audio */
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
  if (!GE?.buf) return;
  const ctx = gridCtx; ctx.resume();
  // au moins 4 mesures à l'écoute, même quand la vue est zoomée sur un kick
  const end = GE.bufStart + GE.buf.duration, need = 16 * gP(), c = (GE.view.a + GE.view.b) / 2;
  let from = GE.view.a, to = Math.min(GE.view.b, end);
  if (to - from < need) { from = Math.max(GE.bufStart, Math.min(c - need / 2, end - need)); to = Math.min(end, from + need); }
  const t0 = ctx.currentTime + 0.06;
  const src = ctx.createBufferSource();
  src.buffer = GE.buf; src.connect(ctx.destination);
  src.start(t0, from - GE.bufStart, to - from);
  GE.clicks = [];
  for (let k = Math.ceil((from - GE.inizio) / gP()); beatTime(k) < to; k++) {
    const when = t0 + (beatTime(k) - from), o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = beatNum(k) === 1 ? 2000 : 1300;
    g.gain.setValueAtTime(0.0001, when); g.gain.exponentialRampToValueAtTime(0.5, when + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, when + 0.04);
    o.connect(g).connect(ctx.destination); o.start(when); o.stop(when + 0.05);
    GE.clicks.push(o);
  }
  GE.srcNode = src;
  src.onended = () => { if (GE?.srcNode === src) { if ($("#geLoop")?.checked) gridPlay(); else gridStop(); } };
  $("#gePlay").innerHTML = `${ic("pause", "sm")}Arrêter`;
  const frame = () => { if (GE?.srcNode !== src) return; gridDraw(from + (ctx.currentTime - t0)); GE.raf = requestAnimationFrame(frame); };
  frame();
}
const gridReplay = () => { if (GE?.srcNode) gridPlay(); else gridDraw(); };

/* modifications de la grille */
const gridState = () => ({bpm: GE.bpm, inizio: GE.inizio, battito: GE.battito});
function gridChanged(msg) { GE.hist.push(GE.cur); GE.cur = gridState(); GE.dirty = true; GE.msg = msg || ""; gridReplay(); }
function gridUndo() {
  if (!GE.hist.length) return;
  GE.cur = GE.hist.pop();
  Object.assign(GE, GE.cur, {dirty: GE.hist.length > 0, msg: "Modification annulée"});
  gridReplay();
}
function setBpm(newBpm, msg) {  // le temps le plus proche du centre de la vue reste en place
  newBpm = Math.round(newBpm * 1000) / 1000;
  if (!(newBpm >= 40 && newBpm <= 300)) { GE.msg = `${fmtBpm(newBpm)} BPM : hors limites (40 à 300)`; return gridDraw(); }
  if (newBpm === GE.bpm) return gridDraw();
  const c = GE.view ? (GE.view.a + GE.view.b) / 2 : 0, k = beatNear(c), tk = beatTime(k);
  GE.bpm = newBpm;
  GE.inizio = tk - k * gP();
  gridChanged(msg);
}
/* attaque du kick : même mesure que l'analyse (beatgrid.py) — flux spectral 120–4000 Hz, fenêtre de Hann de 512,
   pas de 64 échantillons alignés sur le début du fichier, pic interpolé, ligne 2 ms après le pic */
const N_FFT = 512, HOP = 64, BAND = [120, 4000], BIAS = 0.002;
const HANN = Float32Array.from({length: N_FFT}, (_, n) => 0.5 - 0.5 * Math.cos(2 * Math.PI * n / (N_FFT - 1)));
function fftMag(re) {  // module de la FFT réelle (radix 2, en place sur une copie)
  const n = re.length, im = new Float32Array(n);
  for (let i = 1, j = 0; i < n; i++) { let b = n >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; } }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = -2 * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang);
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) {
        const a = i + k, b = a + len / 2, tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
        re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
        const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
      }
    }
  }
  return k => Math.hypot(re[k], im[k]);
}
function specAt(t) {  // spectre (log, bande 120–4000 Hz) de la trame centrée sur t (s)
  const sr = GE.sr, m = GE.mono, k0 = Math.ceil(BAND[0] * N_FFT / sr), k1 = Math.ceil(BAND[1] * N_FFT / sr);
  const fr = new Float32Array(N_FFT), c = Math.round((t - GE.bufStart) * sr) - N_FFT / 2;
  for (let i = 0; i < N_FFT; i++) { const s = c + i; fr[i] = s >= 0 && s < m.length ? m[s] * HANN[i] : 0; }
  const mag = fftMag(fr), out = new Float32Array(k1 - k0);
  for (let k = k0; k < k1; k++) out[k - k0] = Math.log1p(100 * mag(k));
  return out;
}
// temps pris de chaque côté du clic ; netteté minimale du kick (pic / médiane). Mesuré sur 3 sons : calage à ±1,5 ms
// de l'analyse jusqu'à 1,9 ; à 1,5 (fondu de fin, sans kick net) le calage dérive
const SNAP_BEATS = 8, SNAP_MIN = 1.7;
/* Le kick revient à chaque temps : on additionne le flux des 2×8 temps autour du clic, à la même position dans le
   temps (comme l'analyse, qui replie tout le morceau). Un charley, une caisse ou un break isolé ne l'emportent pas.
   Renvoie le décalage (s) qui amène les lignes sur ce kick, et sa netteté. */
function kickOffset(tc) {
  const P = gP(), sr = GE.sr, kc = beatNear(tc), phc = tc - beatTime(kc), half = Math.min(P / 4, 0.1);
  const step = HOP / sr, nF = Math.ceil(2 * half / step) + 1, prof = new Float64Array(nF), end = GE.bufStart + GE.buf.duration;
  let used = 0;
  for (let k = kc - SNAP_BEATS; k <= kc + SNAP_BEATS; k++) {
    const t0 = beatTime(k) + phc - half;
    if (t0 - 0.02 < GE.bufStart || t0 + 2 * half + 0.02 > end) continue;
    let prev = specAt(t0 - step);
    for (let i = 0; i < nF; i++) {
      const s = specAt(t0 + i * step);
      let f = 0; for (let j = 0; j < s.length; j++) f += Math.max(0, s[j] - prev[j]);
      prof[i] += f / s.length; prev = s;
    }
    used++;
  }
  if (used < 4) return null;
  let b = 1;
  for (let i = 1; i < nF - 1; i++) if (prof[i] > prof[b]) b = i;
  const y0 = prof[b - 1], y1 = prof[b], y2 = prof[b + 1], den = y0 - 2 * y1 + y2;
  const med = [...prof].sort((x, y) => x - y)[nF >> 1] || 1e-9;
  return {d: phc - half + (b + (den < 0 ? 0.5 * (y0 - y2) / den : 0)) * step + BIAS, sharp: y1 / med, used};
}
function snapAt(t) {  // les lignes se calent sur le kick régulier le plus proche du clic
  const r = kickOffset(t);
  if (!r || r.sharp < SNAP_MIN) {
    GE.msg = r ? "Pas de kick régulier autour du clic (break ?) : va sur un passage avec kick" : "Trop près du bord de l'extrait : clique plus au centre";
    return gridDraw();
  }
  const ta = beatTime(beatNear(t)) + r.d;
  GE.view = {a: ta - 1.5 * gP(), b: ta + 1.5 * gP()};  // loupe sur ce kick pour vérifier
  if (Math.abs(r.d) < 0.0002) { GE.msg = "Déjà calée sur le kick (écart < 0,2 ms)"; return gridReplay(); }
  GE.inizio += r.d;
  gridChanged(`Lignes calées sur le kick : ${fmtMs(r.d)}`);
}

gridDlg.addEventListener("click", async e => {
  if (!GE) return;
  const b = e.target.closest("[data-ge]");
  if (!b) return;
  const d = b.dataset, act = d.ge;
  if (act === "close") gridClose();
  else if (act === "play") { GE.srcNode ? gridStop() : gridPlay(); }
  else if (act === "prev" || act === "next") loadAt(GE.bufStart + (act === "next" ? 1 : -1) * 64 * gP());
  else if (act === "wide") { GE.view = {a: GE.bufStart, b: GE.bufStart + GE.buf.duration}; gridReplay(); }
  else if (act === "loupe") { const c = (GE.view.a + GE.view.b) / 2, k = beatNear(c); GE.view = {a: beatTime(k) - gP(), b: beatTime(k) + gP()}; gridReplay(); }
  else if (act === "n") { GE.inizio += +d.d; gridChanged(`Premier temps décalé de ${fmtMs(+d.d)}`); }
  else if (act === "half") { GE.inizio += gP() / 2; gridChanged("Grille décalée d'un demi-temps"); }
  else if (act === "b") setBpm(GE.bpm + +d.d);
  else if (act === "round") setBpm(Math.round(GE.bpm), `BPM arrondi à ${fmtBpm(Math.round(GE.bpm))}`);
  else if (act === "x") setBpm(GE.bpm * +d.f, `BPM ${+d.f > 1 ? "doublé" : "divisé par deux"} : ${fmtBpm(GE.bpm * +d.f)}`);
  else if (act === "bar") { GE.battito = ((GE.battito - 1 - +d.d) % 4 + 4) % 4 + 1; gridChanged("Temps 1 de la mesure déplacé"); }
  else if (act === "reset" && (GE.src0 === "auto" || GE.src0 === "none")) {  // rien d'enregistré : on revient juste à l'analyse
    Object.assign(GE, {bpm: GE.auto.bpm, inizio: GE.auto.inizio, battito: GE.auto.battito, dirty: false, msg: "Grille de l'analyse rétablie"});
    GE.cur = gridState(); GE.hist = [];
    gridReplay();
  }
  else if (act === "undo") gridUndo();
  else if (act === "reset") gridSave(true);
  else if (act === "save") gridSave(false);
});
gridDlg.addEventListener("change", e => {
  if (!GE) return;
  if (e.target.id === "geBpm") { const v = parseFloat(String(e.target.value).replace(",", ".")); if (isFinite(v)) setBpm(v); else syncControls(); }
  if (e.target.id === "gePos") loadAt(+e.target.value);
});
gridDlg.addEventListener("cancel", e => { e.preventDefault(); gridClose(); });
gridDlg.addEventListener("keydown", e => {
  e.stopPropagation();  // pas de raccourcis de la page derrière (Échap fermerait la fiche, espace lancerait le lecteur)
  const typing = /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
  if (GE && e.key === " " && !typing) { e.preventDefault(); if (!e.repeat) GE.srcNode ? gridStop() : gridPlay(); return; }
  if (GE && !typing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); gridUndo(); return; }
  if (!GE || typing || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  const dlt = (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 0.01 : 0.001);
  GE.inizio += dlt; gridChanged(`Premier temps décalé de ${fmtMs(dlt)}`);
});
gridDlg.addEventListener("keyup", e => {  // Espace = écoute partout : pas de clic sur le bouton qui a le focus
  if (e.key === " " && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) e.preventDefault();
});
gridDlg.addEventListener("pointerdown", e => {
  if (!GE?.buf || e.target.id !== "geCv" || e.button !== 0) return;
  const r = e.target.getBoundingClientRect(), t = GE.view.a + (e.clientX - r.left) / r.width * (GE.view.b - GE.view.a);
  if (e.altKey) {  // Alt+clic sur un temps : en faire le temps 1
    const k = beatNear(t);
    GE.battito = ((1 - 1 - k) % 4 + 4) % 4 + 1;
    return gridChanged(`Temps 1 placé sur la mesure ${barNum(k)}`);
  }
  snapAt(t);
});
gridDlg.addEventListener("wheel", e => {
  if (!GE?.buf || e.target.id !== "geCv") return;
  e.preventDefault();
  const r = e.target.getBoundingClientRect(), {a, b} = GE.view, t = a + (e.clientX - r.left) / r.width * (b - a);
  const f = e.deltaY > 0 ? 1.25 : 0.8, lo = GE.bufStart, hi = GE.bufStart + GE.buf.duration;
  const span = Math.max(0.2, Math.min(hi - lo, (b - a) * f));
  let na = t - (t - a) / (b - a) * span;
  na = Math.max(lo, Math.min(hi - span, na));
  GE.view = {a: na, b: na + span};
  gridReplay();
}, {passive: false});
new ResizeObserver(() => GE && gridDraw()).observe(gridDlg);

function gridClose() {
  if (GE?.dirty && !confirm("Fermer sans enregistrer la grille modifiée ?")) return;
  gridStop(); GE = null; gridDlg.close();
}
async function gridSave(reset) {
  const t = GE.t;
  let body = {id: t.id, reset: true};
  if (!reset) {  // premier temps ramené dans la première mesure, avec son numéro de temps
    const P = gP();
    let k = Math.floor(GE.inizio / P), first = Math.round((GE.inizio - k * P) * 10000) / 10000;
    if (first >= P) { k += 1; first = Math.max(0, Math.round((first - P) * 10000) / 10000); }  // arrondi tombé sur le temps suivant
    body = {id: t.id, bpm: GE.bpm, inizio: first, battito: (((GE.battito - 1 - k) % 4) + 4) % 4 + 1};
  }
  $("#geSave").disabled = true;
  try {
    const r = await api("/api/grid", body);
    Object.assign(BYID.get(t.id), r.track);
    GE.dirty = false; gridStop(); GE = null; gridDlg.close();
    renderSide(); renderRows(); renderTodo(); if (OPEN === t.id) renderDrawer(t.id);
    toast(reset ? "Grille : retour à celle de l'analyse" : `Grille enregistrée : ${fmtBpm(body.bpm)} BPM · envoyée à rekordbox.xml`);
    if (r.tag_error) toast(`BPM pas écrit dans le fichier (ouvert dans rekordbox ?) : ${r.tag_error}`, true);
  } catch (err) { toast(err.message, true); if ($("#geSave")) $("#geSave").disabled = false; }
}
