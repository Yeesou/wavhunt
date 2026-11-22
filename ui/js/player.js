/* Wavhunt : lecteur (deck), forme d'onde et volume */
"use strict";

/* ── lecteur (deck) + forme d'onde ──────────────────────── */
let PLAYING = null, PEAKS = null, raf = 0;
const audio = $("#audio");
function play(path, title, sub, cover, id = null) {
  PLAYING = {path, id}; PEAKS = null;
  document.body.classList.add("playing");
  $("#player").hidden = false;
  $("#plTitle").textContent = title; $("#plSub").textContent = sub || "";
  $("#plCover").src = cover || ""; $("#plCover").style.visibility = cover ? "visible" : "hidden";
  audio.src = media(path);
  audio.play().catch(() => {});
  fetch("/api/peaks?path=" + encodeURIComponent(path)).then(r => r.json()).then(j => {
    if (PLAYING?.path !== path || !j.peaks) return;
    const mx = Math.max(...j.peaks.map(p => p[0]), 0.01);
    PEAKS = j.peaks.map(([p, r]) => [p / mx, r / mx]);
    drawWave();
  }).catch(() => {});
  syncRowPlay();
  drawWave();
}
function playTrack(t) { play(t.local_path, t.title, t.artist, thumb(t), t.id); }
function drawWave() {
  const box = $("#wave"), cv = $("#waveCv");
  if ($("#player").hidden) return;
  const dpr = window.devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const prog = audio.duration ? audio.currentTime / audio.duration : 0, px = w * prog, mid = h / 2;
  const P = getComputedStyle(document.documentElement).getPropertyValue("--p-rgb").trim() || "198,255,61";
  if (PEAKS) {
    const n = PEAKS.length, cols = Math.max(1, Math.floor(w / 2));
    for (let c = 0; c < cols; c++) {
      const a = Math.floor(c * n / cols), b = Math.max(a + 1, Math.floor((c + 1) * n / cols));
      let pk = 0, rms = 0;
      for (let i = a; i < b; i++) { pk = Math.max(pk, PEAKS[i][0]); rms = Math.max(rms, PEAKS[i][1]); }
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
  ctx.fillStyle = "#fff"; ctx.fillRect(Math.min(px, w - 1.5), 0, 1.5, h);
  $("#plCur").textContent = fmtDur(audio.currentTime);
  $("#plDur").textContent = fmtDur(audio.duration);
  box.setAttribute("aria-valuenow", Math.round(prog * 100));
}
function tick() { drawWave(); if (!audio.paused) raf = requestAnimationFrame(tick); }
audio.addEventListener("play", () => { $("#plPlay use").setAttribute("href", "#i-pause"); syncRowPlay(); cancelAnimationFrame(raf); tick(); });
audio.addEventListener("pause", () => { $("#plPlay use").setAttribute("href", "#i-play"); syncRowPlay(); drawWave(); });
audio.addEventListener("loadedmetadata", drawWave);
audio.addEventListener("ended", () => { $("#plPlay use").setAttribute("href", "#i-play"); syncRowPlay(); drawWave(); });
$("#plPlay").addEventListener("click", () => audio.paused ? audio.play().catch(() => {}) : audio.pause());
$("#wave").addEventListener("click", e => {
  if (!audio.duration) return;
  const r = e.currentTarget.getBoundingClientRect();
  audio.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * audio.duration;
  drawWave();
});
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
