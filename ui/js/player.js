/* Wavhunt : lecteur (deck), forme d'onde et volume */
"use strict";

/* ── lecteur (deck) + forme d'onde ──────────────────────── */
let PLAYING = null, PEAKS = null, raf = 0;
let SEL = null;           // passage sélectionné {id, path, start, end} (secondes) : analyse de tonalité d'un passage
let PENDING_SEEK = null, STOP_AT = null;
const audio = $("#audio");
function play(path, title, sub, cover, id = null, autoplay = true, coverFallback = "") {
  PLAYING = {path, id}; PEAKS = null;
  document.body.classList.add("playing");
  $("#player").hidden = false;
  $("#plTitle").textContent = title; $("#plSub").textContent = sub || "";
  const img = $("#plCover");
  img.src = cover || coverFallback || "";
  if (cover && coverFallback) img.dataset.coverFallback = coverFallback;
  else delete img.dataset.coverFallback;
  img.style.visibility = (cover || coverFallback) ? "visible" : "hidden";
  audio.preload = autoplay ? "none" : "metadata";  // chargé sans jouer : il faut la durée pour afficher un passage
  audio.src = media(path);
  if (autoplay) audio.play().catch(() => {});
  else audio.load();
  fetchPeaks(path).then(peaks => {
    if (PLAYING?.path !== path || !peaks) return;
    PEAKS = peaks;
    drawWave();
  });
  syncRowPlay();
  drawWave();
}
/* forme d'onde servie au lecteur (tous formats) et son rendu, partagés avec la vue d'ensemble de l'éditeur de grille */
function fetchPeaks(path) {  // crêtes/RMS normalisées, ou null si l'onde n'est pas disponible
  return fetch("/api/peaks?path=" + encodeURIComponent(path)).then(r => r.json()).then(j => {
    if (!j.peaks) return null;
    const mx = Math.max(...j.peaks.map(p => p[0]), 0.01);
    return j.peaks.map(([p, r]) => [p / mx, r / mx]);
  }).catch(() => null);
}
const accentRgb = () => getComputedStyle(document.documentElement).getPropertyValue("--p-rgb").trim() || "198,255,61";
/* Forme d'onde : `peaks` ([crête, RMS] normalisées, ou null : un trait), dessinée dans `ctx` sur `w` × `h` px ;
   la partie jouée va jusqu'à `px` ; `P` : couleur d'accent RGB (lue une fois si omise). */
function drawPeaks({ctx, peaks, w, h, px, P = accentRgb()}) {
  const mid = h / 2;
  if (peaks) {
    const n = peaks.length, cols = Math.max(1, Math.floor(w / 2));
    for (let c = 0; c < cols; c++) {
      const a = Math.floor(c * n / cols), b = Math.max(a + 1, Math.floor((c + 1) * n / cols));
      let pk = 0, rms = 0;
      for (let i = a; i < b; i++) { pk = Math.max(pk, peaks[i][0]); rms = Math.max(rms, peaks[i][1]); }
      const x = c * w / cols, played = x < px;
      ctx.fillStyle = played ? `rgba(${P},.38)` : "#2f2f38";
      ctx.fillRect(x, mid - pk * (mid - 3), 1.4, pk * (h - 6));
      ctx.fillStyle = played ? `rgb(${P})` : "#5f5f6c";
      ctx.fillRect(x, mid - rms * (mid - 3), 1.4, rms * (h - 6));
    }
  } else {
    ctx.fillStyle = "#2a2a33"; ctx.fillRect(0, mid - 1, w, 2);
    ctx.fillStyle = `rgb(${P})`; ctx.fillRect(0, mid - 1, px, 2);
  }
}
/* un son, ou une de ses versions `v` (t.versions) : le lecteur affiche le nom de la version */
function playTrack(t, autoplay = true, v = null) {
  play(v ? v.path : t.local_path, v ? v.name : t.title, t.artist, thumb(t), t.id, autoplay, t.cover_path ? remoteCover(t) : "");
}
function setSelection(sel, from = "code") {
  SEL = sel;
  drawWave();
  document.dispatchEvent(new CustomEvent("wh:selection", {detail: {sel, from}}));
}
function seekTo(sec) { if (audio.readyState >= 1) { audio.currentTime = sec; drawWave(); } else PENDING_SEEK = sec; }
/* charge le son dans le lecteur (sans le lancer) et affiche le passage ; play = true : l'écoute jusqu'à la fin du passage.
   `path` : le fichier de la version (défaut : la principale). */
function showPassage(t, sel, playIt = false, path = null) {
  const vp = path || t.local_path;
  if (PLAYING?.id !== t.id || PLAYING.path !== vp) playTrack(t, false, (t.versions || []).find(v => v.path === vp) || null);
  setSelection({id: t.id, path: vp, start: sel.start, end: sel.end});
  seekTo(sel.start);
  STOP_AT = playIt ? sel.end : null;
  if (playIt) audio.play().catch(() => {});
}
function drawWave() {
  const box = $("#wave"), cv = $("#waveCv");
  if ($("#player").hidden) return;
  const dpr = window.devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const prog = audio.duration ? audio.currentTime / audio.duration : 0, px = w * prog;
  const P = accentRgb();
  drawPeaks({ctx, peaks: PEAKS, w, h, px, P});
  if (SEL && PLAYING && SEL.id === PLAYING.id && SEL.path === PLAYING.path && audio.duration) {  // passage sélectionné
    const x0 = w * SEL.start / audio.duration, x1 = w * SEL.end / audio.duration;
    ctx.fillStyle = `rgba(${P},.16)`; ctx.fillRect(x0, 0, x1 - x0, h);
    ctx.fillStyle = `rgba(${P},.9)`; ctx.fillRect(x0, 0, 1.5, h); ctx.fillRect(Math.max(x0, x1 - 1.5), 0, 1.5, h);
  }
  ctx.fillStyle = "#fff"; ctx.fillRect(Math.min(px, w - 1.5), 0, 1.5, h);
  $("#plCur").textContent = fmtDur(audio.currentTime);
  $("#plDur").textContent = fmtDur(audio.duration);
  box.setAttribute("aria-valuenow", Math.round(prog * 100));
}
function tick() { drawWave(); if (!audio.paused) raf = requestAnimationFrame(tick); }
audio.addEventListener("play", () => { $("#plPlay use").setAttribute("href", "#i-pause"); syncRowPlay(); cancelAnimationFrame(raf); tick(); });
audio.addEventListener("pause", () => { $("#plPlay use").setAttribute("href", "#i-play"); syncRowPlay(); drawWave(); });
audio.addEventListener("loadedmetadata", () => { if (PENDING_SEEK != null) { audio.currentTime = PENDING_SEEK; PENDING_SEEK = null; } drawWave(); });
audio.addEventListener("timeupdate", () => { if (STOP_AT != null && audio.currentTime >= STOP_AT) { audio.pause(); STOP_AT = null; } });
audio.addEventListener("ended", () => { $("#plPlay use").setAttribute("href", "#i-play"); syncRowPlay(); drawWave(); });
$("#plPlay").addEventListener("click", () => audio.paused ? audio.play().catch(() => {}) : audio.pause());
/* clic : aller à cet endroit ; glisser : sélectionner un passage (pour l'analyse de tonalité) */
let waveDrag = null;
const waveTime = (x, r) => Math.max(0, Math.min(1, (x - r.left) / r.width)) * audio.duration;
$("#wave").addEventListener("pointerdown", e => {
  if (!audio.duration || e.button !== 0) return;
  waveDrag = {x0: e.clientX, r: e.currentTarget.getBoundingClientRect(), moved: false};
  e.currentTarget.setPointerCapture(e.pointerId);
});
$("#wave").addEventListener("pointermove", e => {
  if (!waveDrag) return;
  if (Math.abs(e.clientX - waveDrag.x0) > 5) waveDrag.moved = true;
  if (waveDrag.moved && PLAYING?.id) {
    const a = waveTime(waveDrag.x0, waveDrag.r), b = waveTime(e.clientX, waveDrag.r);
    SEL = {id: PLAYING.id, path: PLAYING.path, start: Math.min(a, b), end: Math.max(a, b)};
    drawWave();
  }
});
$("#wave").addEventListener("pointerup", e => {
  if (!waveDrag) return;
  const d = waveDrag;
  waveDrag = null;
  if (d.moved && SEL && PLAYING?.id) return setSelection(SEL, "drag");
  STOP_AT = null;
  audio.currentTime = waveTime(e.clientX, d.r);
  drawWave();
});
$("#wave").addEventListener("pointercancel", () => { waveDrag = null; });
$("#wave").addEventListener("keydown", e => {
  if (!audio.duration || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  audio.currentTime = Math.max(0, Math.min(audio.duration, audio.currentTime + (e.key === "ArrowRight" ? 10 : -10)));
  drawWave();
});
$("#plClose").addEventListener("click", () => {
  audio.pause(); audio.removeAttribute("src"); PLAYING = null; PEAKS = null;
  $("#player").hidden = true; document.body.classList.remove("playing");
  syncRowPlay();
});
new ResizeObserver(() => drawWave()).observe($("#wave"));

/* volume : niveau + coupure mémorisés */
const VOL = {level: store.get("volume", 0.8), muted: store.get("muted", false)};
function applyVol() {
  VOL.level = Math.max(0, Math.min(1, Math.round(VOL.level * 100) / 100));
  audio.volume = VOL.level;
  audio.muted = VOL.muted || VOL.level === 0;
  const eff = audio.muted ? 0 : VOL.level, r = $("#volRange"), b = $("#volBtn");
  r.value = Math.round(eff * 100);
  r.style.setProperty("--v", eff * 100 + "%");
  r.setAttribute("aria-valuetext", Math.round(eff * 100) + " %");
  $("use", b).setAttribute("href", eff === 0 ? "#i-vol-x" : eff < 0.5 ? "#i-vol-1" : "#i-vol-2");
  b.classList.toggle("muted", eff === 0);
  b.setAttribute("aria-label", eff === 0 ? "Remettre le son" : "Couper le son");
  $("#vol").title = `Volume ${Math.round(eff * 100)} % (molette pour régler, M pour couper)`;
  store.set("volume", VOL.level); store.set("muted", VOL.muted);
}
const toggleMute = () => {
  if (audio.muted) { VOL.muted = false; if (VOL.level === 0) VOL.level = 0.5; } else VOL.muted = true;
  applyVol();
};
$("#volRange").addEventListener("input", e => { VOL.level = e.target.value / 100; VOL.muted = false; applyVol(); });
$("#volBtn").addEventListener("click", toggleMute);
$("#vol").addEventListener("wheel", e => {
  e.preventDefault();
  VOL.level = (audio.muted ? 0 : VOL.level) + (e.deltaY < 0 ? 0.05 : -0.05);
  VOL.muted = false;
  applyVol();
}, {passive: false});
applyVol();
