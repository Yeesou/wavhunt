/* Wavhunt : modèle pur de la grille d'un son (BPM, calage, temps 1), sans DOM ni Web Audio.
   L'éditeur de grille ne fait que l'afficher et lui transmettre les gestes ; les tests le chargent dans node.

   État : bpm, inizio (temps d'un temps de référence, en secondes dans le son décodé), battito (numéro 1 à 4 de ce
   temps de référence), historique des états pour Ctrl+Z, série de taps en cours (horodatages en ms). Chaque opération
   qui modifie la grille pousse l'état précédent dans l'historique et renvoie le message court à afficher ("" pour
   effacer le message courant, null quand rien n'a changé et que le message doit rester tel quel, comme avant). Poser
   le temps 1 à un instant place un temps exactement à cet instant et en fait le temps 1, sans changer le BPM.
   Tap tempo : la série ouvre une nouvelle série après plus de 2 s sans tap ; le BPM est la moyenne de tous les
   intervalles (60000 × (n − 1) / (dernier − premier)), il s'applique dès le 4e tap arrondi au dixième, ancré sur la
   tête de lecture ; le premier BPM appliqué d'une série ajoute une seule entrée à l'historique, les taps suivants de
   la série remplacent l'état sans en ajouter. Les limites BPM sont celles validées par /api/grid : 40 à 300, premier
   temps dans la première mesure, battito de 1 à 4 (forSave).

   GridModel.TAP_GAP_MS : délai (ms) au-delà duquel une nouvelle série de taps commence (partagé avec la vue).
   GridModel.fmtBpm : formatage partagé du BPM (entier sans décimale, sinon deux décimales, vide pour null).

   GridModel.GridMetronome : la suite des clics du métronome (positions dans le son, accent du temps 1, boucle).
   GridModel.GridOverview : la correspondance, dans la vue d'ensemble, entre une abscisse et un instant du son (clic
   ou glisser vers la tête de lecture, place de la tête, zone affichée par l'onde zoomée). */
(function (root, factory) {
  "use strict";
  const GridModel = factory();
  if (typeof module === "object" && module.exports) module.exports = GridModel;
  else root.GridModel = GridModel;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const BPM_MIN = 40, BPM_MAX = 300;
  const TAP_GAP_MS = 2000;  // au-delà de TAP_GAP_MS sans tap, la série repart de zéro
  const ZONE_MIN = 3;  // largeur minimale (px) du cadre de la zone affichée dans la vue d'ensemble
  const mod4 = n => ((n % 4) + 4) % 4;
  const round = (x, digits) => Math.round(x * 10 ** digits) / 10 ** digits;
  const fmtMs = s => `${s >= 0 ? "+" : "−"}${Math.abs(s * 1000).toFixed(0)} ms`;
  const fmtBpm = b => b == null ? "" : Math.abs(b - Math.round(b)) < 0.001 ? String(Math.round(b)) : b.toFixed(2);
  const fmtTap = b => Number.isFinite(b) ? b.toFixed(1) : "—";

  class GridModel {
    constructor({bpm = 150, inizio = 0, battito = 1} = {}) {
      this.bpm = bpm;
      this.inizio = inizio;
      this.battito = battito;
      this.history = [];  // états précédents, du plus ancien au plus récent
      this.taps = [];     // horodatages (ms) de la série de taps en cours
      this._tapPushed = false;  // la série a déjà ajouté son entrée d'historique
    }

    get period() { return 60 / this.bpm; }
    get dirty() { return this.history.length > 0; }
    get canUndo() { return this.history.length > 0; }
    get tapCount() { return this.taps.length; }
    get tapBpm() {  // moyenne de tous les intervalles de la série, arrondie au dixième (null avant 2 taps)
      const n = this.taps.length;
      if (n < 2) return null;
      const ms = this.taps[n - 1] - this.taps[0];
      return ms > 0 ? round(60000 * (n - 1) / ms, 1) : Infinity;
    }

    snapshot() { return {bpm: this.bpm, inizio: this.inizio, battito: this.battito}; }

    /* calculs de lecture */
    beatTime(k) { return this.inizio + k * this.period; }
    beatNear(t) { return Math.round((t - this.inizio) / this.period); }
    beatNum(k) { return mod4(this.battito - 1 + k) + 1; }
    firstBeat() {  // premier temps du fichier (≥ 0 s)
      const k = Math.ceil(-this.inizio / this.period - 1e-9);
      return k === 0 ? 0 : k;
    }
    barNum(k) {
      return Math.floor((this.battito - 1 + k) / 4) - Math.floor((this.battito - 1 + this.firstBeat()) / 4) + 1;
    }
    beatAtOrAfter(t) {
      const k = Math.ceil((t - this.inizio) / this.period);
      return k === 0 ? 0 : k;
    }

    _push() { this.history.push(this.snapshot()); this._endTaps(); }
    _endTaps() { this.taps = []; this._tapPushed = false; }
    clearTaps() { this._endTaps(); }

    /* calage */
    shift(seconds) {
      this._push();
      this.inizio += seconds;
      return `Premier temps décalé de ${fmtMs(seconds)}`;
    }
    shiftHalfBeat() {
      this._push();
      this.inizio += this.period / 2;
      return "Grille décalée d'un demi-temps";
    }

    /* temps 1 de la mesure */
    moveBeatOne(steps) {  // +1 : le temps 1 arrive un temps plus tard ; -1 : un temps plus tôt
      this._push();
      this.battito = mod4(this.battito - 1 - steps) + 1;
      return "Temps 1 de la mesure déplacé";
    }
    setBeatOneAtBeat(k) {  // Alt+clic : le temps k devient le temps 1 (même BPM)
      this._push();
      this.battito = mod4(-k) + 1;
      return `Temps 1 placé sur la mesure ${this.barNum(k)}`;
    }
    placeBeatOneAt(t) {  // bouton « Placer le temps 1 » : un temps tombe à l'instant t et il est le temps 1
      this._push();
      this.inizio = t;
      this.battito = 1;
      return `Temps 1 placé à ${round(t, 3)} s`;
    }

    /* BPM : le temps le plus proche de l'instant d'ancrage reste en place */
    _applyBpm(bpm, anchor) {
      const k = this.beatNear(anchor), t = this.beatTime(k);
      this.bpm = bpm;
      this.inizio = t - k * this.period;
    }
    _setBpm(bpm, anchor, message) {
      const next = round(bpm, 3);
      if (!(next >= BPM_MIN && next <= BPM_MAX)) return `${fmtBpm(next)} BPM : hors limites (40 à 300)`;
      if (next === this.bpm) return null;
      this._push();
      this._applyBpm(next, anchor);
      return message;
    }
    setBpm(bpm, anchor = 0) { return this._setBpm(bpm, anchor, ""); }
    nudgeBpm(delta, anchor = 0) { return this._setBpm(this.bpm + delta, anchor, ""); }
    roundBpm(anchor = 0) {
      const target = Math.round(this.bpm);
      return this._setBpm(target, anchor, `BPM arrondi à ${fmtBpm(target)}`);
    }
    scaleBpm(factor, anchor = 0) {
      const target = this.bpm * factor;
      return this._setBpm(target, anchor, `BPM ${factor > 1 ? "doublé" : "divisé par deux"} : ${fmtBpm(target)}`);
    }
    /* tap tempo : horodatage `ms` (à l'appui), ancré sur la tête de lecture `anchor` (s) */
    tap(ms, anchor = 0) {
      if (this.taps.length && ms - this.taps[this.taps.length - 1] > TAP_GAP_MS) this._endTaps();
      this.taps.push(ms);
      if (this.taps.length < 4) return null;
      const bpm = this.tapBpm;
      if (!(bpm >= BPM_MIN && bpm <= BPM_MAX)) return `${fmtTap(bpm)} BPM : hors limites (40 à 300)`;
      if (bpm === this.bpm) return null;
      if (!this._tapPushed) {  // une seule entrée d'historique par série
        this.history.push(this.snapshot());
        this._tapPushed = true;
      }
      this._applyBpm(bpm, anchor);
      return `BPM tapé : ${fmtTap(bpm)}`;
    }

    /* historique et retour à l'analyse */
    undo() {
      const prev = this.history.pop();
      if (!prev) return null;
      this.bpm = prev.bpm;
      this.inizio = prev.inizio;
      this.battito = prev.battito;
      this._endTaps();
      return "Modification annulée";
    }
    resetToAnalysis(auto) {
      this.bpm = auto.bpm;
      this.inizio = auto.inizio;
      this.battito = auto.battito;
      this.history = [];
      this._endTaps();
      return "Grille de l'analyse rétablie";
    }

    /* conversion pour /api/grid : premier temps ramené dans la première mesure, battito recalculé */
    forSave() {
      const P = this.period;
      let k = Math.floor(this.inizio / P);
      let first = Math.max(0, Math.round((this.inizio - k * P) * 10000) / 10000);
      if (first >= P) {  // l'arrondi tombe sur le temps suivant
        k += 1;
        first = Math.max(0, Math.round((first - P) * 10000) / 10000);
      }
      return {bpm: this.bpm, inizio: first, battito: mod4(this.battito - 1 - k) + 1};
    }
  }

  /* Suite des clics du métronome, en secondes dans le son (sans Web Audio) : chaque appel à next() donne le
     prochain {pos, accent}. Avec loopLength > 0, la suite tourne dans [from, from + loopLength) : le premier
     clic d'un tour est le premier temps à partir de `from` ; `at` démarre la suite à la position courante. */
  class GridMetronome {
    constructor(model, {from = 0, loopLength = 0, at = from} = {}) {
      this.model = model;
      this.from = from;
      this.loopLength = loopLength > 0 ? loopLength : 0;
      this.k = model.beatAtOrAfter(at);
    }
    get loopEnd() { return this.from + this.loopLength; }
    next() {
      const m = this.model;
      if (this.loopLength > 0 && m.beatTime(this.k) >= this.loopEnd - 1e-9) this.k = m.beatAtOrAfter(this.from);
      const k = this.k++;
      return {pos: m.beatTime(k), accent: m.beatNum(k) === 1};
    }
  }

  /* Vue d'ensemble : le son entier sur la largeur de la vue (en px). Correspondance entre une abscisse et un instant
     du son, bornée au son. */
  class GridOverview {
    constructor({duration = 0, width = 0} = {}) {
      this.duration = duration > 0 ? duration : 0;
      this.width = width > 0 ? width : 0;
    }
    timeAt(x) {  // abscisse → instant du son (début du son tant que rien n'est chargé)
      if (!this.duration || !this.width) return 0;
      return Math.max(0, Math.min(1, x / this.width)) * this.duration;
    }
    xAt(t) {  // instant du son → abscisse (place de la tête de lecture)
      if (!this.duration) return 0;
      return Math.max(0, Math.min(1, t / this.duration)) * this.width;
    }
    zone({a, b}) {  // zone affichée par l'onde zoomée [a, b] (s) → {x0, x1} (px) ; jamais moins de ZONE_MIN px
      if (!this.duration) return {x0: 0, x1: 0};
      let x0 = this.xAt(a), x1 = this.xAt(b);
      const min = Math.min(ZONE_MIN, this.width);
      if (x1 - x0 < min) {  // Loupe sur un long son : centré sur la tête de lecture, dans la vue d'ensemble
        const c = this.xAt((a + b) / 2);
        x0 = Math.max(0, Math.min(this.width - min, c - min / 2));
        x1 = x0 + min;
      }
      return {x0, x1};
    }
  }

  GridModel.fmtBpm = fmtBpm;
  GridModel.TAP_GAP_MS = TAP_GAP_MS;
  GridModel.GridMetronome = GridMetronome;
  GridModel.GridOverview = GridOverview;
  return GridModel;
});
