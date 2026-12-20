/* Wavhunt : lecture Web Audio de l'éditeur de grille (ui/js/grid.js) : AudioContext et gains du son et du métronome,
   position de lecture, programmation des clics du métronome par fenêtres glissantes, lecture, arrêt, boucle, reprise
   et reprogrammation des clics après une modification de la grille.
   État partagé : `gridCtx` et `gridNodes` (AudioContext et gains courants, lus aussi par le harnais de recette).
   GridAudio.decode(bytes, vol) et GridAudio.applyVol(vol) gèrent l'AudioContext et ses gains ; play/stop/restart/replay
   reçoivent l'état de l'éditeur `g` (GE) et les callbacks `ui` fournis par grid.js :
   {loopChecked(), setPlaying(playing), span(g), draw()}. Dépend de GridModel (grid-model.js). Aucun accès direct au
   DOM de l'éditeur ni à GE ici. */
"use strict";
let gridCtx = null;          // AudioContext (réutilisé)
let gridNodes = null;        // gains Web Audio du son et du métronome (recréés avec l'AudioContext)
const GridAudio = (() => {
  const GRID_LOOP_BEATS = 16;      // « en boucle » : 4 mesures
  const GRID_CLICK_HORIZON = 1.2;  // fenêtre glissante des clics programmés (secondes d'horloge Web Audio)
  const GRID_CLICK_TICK = 250;     // période de programmation (ms)

  function gains() {  // gains du son et du métronome pour l'AudioContext courant
    if (!gridCtx) return null;
    if (!gridNodes || gridNodes.ctx !== gridCtx) {
      const sound = gridCtx.createGain(), metronome = gridCtx.createGain();
      sound.connect(gridCtx.destination);
      metronome.connect(gridCtx.destination);
      gridNodes = {ctx: gridCtx, sound, metronome};
    }
    return gridNodes;
  }
  function applyVol(vol) {  // appliqué tout de suite, y compris aux clics déjà programmés
    const n = gains();
    if (!n) return;
    n.sound.gain.value = vol.sound;
    n.metronome.gain.value = vol.metronome;
  }
  function sampleRate(bytes) {  // fréquence d'échantillonnage lue dans le bloc « fmt » du WAV
    const v = new DataView(bytes);
    for (let o = 12; o + 8 <= v.byteLength; o += 8 + v.getUint32(o + 4, true) + (v.getUint32(o + 4, true) & 1)) {
      if (v.getUint32(o, false) === 0x666d7420) return v.getUint32(o + 12, true);  // "fmt "
    }
    return 0;
  }
  async function decode(bytes, vol) {  // décodé à la fréquence du fichier : mêmes échantillons que l'analyse
    const sr = sampleRate(bytes);
    if (!gridCtx || (sr && gridCtx.sampleRate !== sr)) { try { gridCtx?.close(); } catch {} gridCtx = new AudioContext(sr ? {sampleRate: sr} : {}); }
    applyVol(vol);  // gains du son et du métronome pour cet AudioContext
    return gridCtx.decodeAudioData(bytes);
  }

  function playPos(g, now = gridCtx?.currentTime ?? 0) {
    const p = g?.play;
    if (!p) return g?.playhead ?? 0;
    const el = Math.max(0, now - p.t0);
    if (p.loopLen > 0) return p.start + ((p.anchor - p.start) + el) % p.loopLen;
    return Math.min(g.dur, p.anchor + el);
  }
  function clearClicks(p) {
    p.clicks.forEach(o => { try { o.stop(); } catch {} });
    p.clicks = [];
    p.pending = null;
  }
  function click(p, when, accent) {
    const ctx = gridCtx, o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = accent ? 2000 : 1300;  // le temps 1 reste plus aigu
    g.gain.setValueAtTime(0.0001, when);
    g.gain.exponentialRampToValueAtTime(0.5, when + 0.002);
    g.gain.exponentialRampToValueAtTime(0.0001, when + 0.04);
    o.connect(g).connect(gains().metronome);  // volume du métronome appliqué aussi aux clics déjà programmés
    o.start(when); o.stop(when + 0.05);
    p.clicks.push(o);
    o.onended = () => { const i = p.clicks.indexOf(o); if (i >= 0) p.clicks.splice(i, 1); };
  }
  function planClicks(g, at, when, p) {  // (re)part des clics depuis la position `at` du son, à l'instant `when`
    clearClicks(p);
    p.seq = new GridModel.GridMetronome(g.model, {from: p.start, loopLength: p.loopLen, at});
    p.lastPos = at;
    p.nextWhen = when;
    scheduleClicks(g, p);
  }
  function scheduleClicks(g, p) {  // programme les clics des ~1 prochaines secondes d'horloge Web Audio
    if (!p || g?.play !== p) return;
    const ctx = gridCtx, now = ctx.currentTime, horizon = now + GRID_CLICK_HORIZON;
    const pos = playPos(g, now);
    if (p.loopLen === 0 && pos >= g.dur) return;  // fin du son : plus rien à programmer
    if (p.nextWhen < now - 0.5) { planClicks(g, pos, now, p); return; }  // onglet ralenti : on se recale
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
      if (when >= now - 0.005) click(p, when, c.accent);
    }
  }
  function stop(g, ui) {
    const p = g?.play;
    if (p) {
      g.playhead = playPos(g);  // à l'arrêt, la tête reste à la position atteinte
      clearInterval(p.timer);
      cancelAnimationFrame(p.raf);
      clearClicks(p);
      try { p.src.onended = null; p.src.stop(); } catch {}
      try { p.src.disconnect(); } catch {}
      g.play = null;
      ui.span(g);
    }
    ui.setPlaying(false);
    if (g?.buf) ui.draw();
  }
  function play(g, ui) {
    stop(g, ui);
    if (!g?.buf || !g.view) return;
    const ctx = gridCtx;
    ctx.resume().catch(() => {});
    const m = g.model;
    let from = Math.max(0, Math.min(g.dur, g.playhead));
    if (from >= g.dur - 0.01) from = 0;  // au bout du son, on repart du début
    let loopLen = ui.loopChecked() ? Math.min(GRID_LOOP_BEATS * m.period, g.dur - from) : 0;
    if (loopLen < m.period / 4) loopLen = 0;  // pas la place de boucler 4 mesures
    const t0 = ctx.currentTime + 0.06;
    const src = ctx.createBufferSource();
    src.buffer = g.buf; src.connect(gains().sound);
    if (loopLen > 0) { src.loop = true; src.loopStart = from; src.loopEnd = from + loopLen; }
    const p = {src, t0, start: from, anchor: from, loopLen, clicks: [], seq: null, pending: null,
               lastPos: from, nextWhen: t0, timer: 0, raf: 0};
    g.play = p;
    src.start(t0, from);
    planClicks(g, from, t0, p);
    p.timer = setInterval(() => scheduleClicks(g, p), GRID_CLICK_TICK);
    src.onended = () => {
      if (g.play !== p) return;
      g.playhead = g.dur;
      stop(g, ui);
    };
    ui.setPlaying(true);
    const frame = () => {
      if (g.play !== p) return;
      g.playhead = playPos(g);
      ui.span(g);  // vue recentrée : l'onde défile sous la tête de lecture fixe
      ui.draw();
      p.raf = requestAnimationFrame(frame);
    };
    frame();
  }
  function restart(g, ui) {  // relance depuis la position courante (« en boucle » changé pendant la lecture)
    if (!g?.play) return;
    stop(g, ui);
    play(g, ui);
  }
  function restartSource(g, ui, p, pos, loopLen, now) {  // BPM changé en boucle : nouvelles bornes de boucle
    const ctx = gridCtx, src = ctx.createBufferSource();
    try { p.src.onended = null; p.src.stop(); } catch {}
    try { p.src.disconnect(); } catch {}
    src.buffer = g.buf; src.connect(gains().sound);
    const t0 = now + 0.02;
    if (loopLen > 0) { src.loop = true; src.loopStart = p.start; src.loopEnd = p.start + loopLen; }
    src.start(t0, pos);
    p.src = src; p.t0 = t0; p.anchor = pos; p.loopLen = loopLen;
    src.onended = () => {
      if (g.play !== p) return;
      g.playhead = g.dur;
      stop(g, ui);
    };
  }
  function replay(g, ui) {  // modification de la grille : les clics à venir sont reprogrammés tout de suite
    if (!g) return;
    const p = g.play;
    if (!p) { ui.draw(); return; }
    const now = gridCtx.currentTime, pos = playPos(g, now);
    let when = now;
    if (p.loopLen > 0) {
      const loopLen = Math.min(GRID_LOOP_BEATS * g.model.period, g.dur - p.start);
      if (Math.abs(loopLen - p.loopLen) > 1e-9) {
        restartSource(g, ui, p, pos, Math.max(0, loopLen), now);
        when = p.t0;
      }
    }
    planClicks(g, pos, when, p);
  }

  return {decode, applyVol, play, stop, restart, replay};
})();
