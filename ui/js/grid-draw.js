/* Wavhunt : rendu de l'éditeur de grille (ui/js/grid.js) : vue d'ensemble (onde du lecteur, tête de lecture, cadre
   de la zone affichée), onde zoomée (forme d'onde du son décodé), grille et numéros de mesure, repère « 1 » armé
   qui suit la souris et tête de lecture fixe.
   Sans état propre : GridDraw.overview(g) et GridDraw.draw(g, sync) reçoivent l'état `g` de l'éditeur (GE) et, pour
   draw, le rappel `sync` qui remet les contrôles à jour. Dépend de `$` (core.js), GridModel (grid-model.js),
   drawPeaks et accentRgb (player.js). */
"use strict";
const GridDraw = (() => {
  function overview(g) {  // vue d'ensemble : son entier, tête de lecture et zone affichée par l'onde zoomée
    const cv = g && $("#geOvCv");
    if (!cv) return;
    const box = cv.parentElement, dpr = window.devicePixelRatio || 1;
    const w = box.clientWidth, h = box.clientHeight;
    if (!w || !h) return;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const ov = new GridModel.GridOverview({duration: g.dur, width: w}), px = ov.xAt(g.playhead);
    drawPeaks({ctx, peaks: g.peaks, w, h, px});  // même rendu que le lecteur (un trait si l'onde n'est pas disponible)
    if (g.buf && g.view && g.dur) {  // cadre de la zone affichée, seulement quand l'onde zoomée montre le son
      const {x0, x1} = ov.zone(g.view);
      ctx.fillStyle = "rgba(255,255,255,.12)"; ctx.fillRect(x0, 0, x1 - x0, h);
      ctx.fillStyle = "rgba(255,255,255,.7)"; ctx.fillRect(x0, 0, 1, h); ctx.fillRect(Math.max(x0, x1 - 1), 0, 1, h);
    }
    ctx.fillStyle = "#fff"; ctx.fillRect(Math.max(0, Math.min(px - 0.75, w - 1.5)), 0, 1.5, h);
  }

  function draw(g, sync) {  // onde zoomée, grille, repère « 1 » armé et tête de lecture
    overview(g);
    if (!g?.buf || !g.view) { if (g) sync(); return; }
    const cv = $("#geCv"), box = cv.parentElement, dpr = window.devicePixelRatio || 1;
    const w = box.clientWidth, h = box.clientHeight;
    if (!w || !h) return;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const {a, b} = g.view, span = b - a, X = t => (t - a) / span * w, mid = h / 2;
    const P = accentRgb();
    // forme d'onde du son décodé (min/max par colonne, tous canaux confondus, sans copie mono)
    const sr = g.sr, buf = g.buf, n = buf.length;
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
    const v0 = Math.max(a, 0), v1 = Math.min(b, g.dur);
    const model = g.model;
    if (g.autoModel && (model.dirty || g.src0 === "manual" || g.src0 === "rekordbox")) {
      const am = g.autoModel;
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
    if (g.armed && g.armX != null) {
      const x = Math.max(0, Math.min(w, g.armX));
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
    sync();
  }
  return {overview, draw};
})();
