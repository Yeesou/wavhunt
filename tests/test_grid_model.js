/* Modèle de grille sans écran (ui/js/grid-model.js) : calculs, opérations, historique et conversion pour /api/grid,
suite des clics du métronome, et vue d'ensemble (un clic à une abscisse amène la tête de lecture à l'instant du son
correspondant ; la zone affichée par l'onde zoomée contient la tête de lecture).

    node --test tests/test_grid_model.js      (ou : node tests/test_grid_model.js)

Tests purs, sans DOM, sans Web Audio et sans fichier : le module est chargé directement dans node. Le lanceur intégré
de node (node:test) sort avec un code non nul si un test échoue. Les fonctions de lecture sont comparées à l'ancien
calcul de l'éditeur de grille sur quelques grilles de référence. */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const GridModel = require("../ui/js/grid-model.js");
const GridMetronome = GridModel.GridMetronome;

const near = (got, want, tol = 1e-9, label = "") =>
  assert.ok(Math.abs(got - want) <= tol, `${label || "écart"} : ${got} au lieu de ${want} (tolérance ${tol})`);
const same = (got, want, label = "") =>
  assert.ok(got === want, `${label || "valeur"} : ${String(got)} au lieu de ${String(want)}`);

function legacy(grid) {
  const P = () => 60 / grid.bpm;
  const beatTime = k => grid.inizio + k * P();
  const beatNear = t => Math.round((t - grid.inizio) / P());
  const beatNum = k => (((grid.battito - 1 + k) % 4) + 4) % 4 + 1;
  const firstBeat = () => Math.ceil(-grid.inizio / P() - 1e-9);
  const barNum = k => Math.floor((grid.battito - 1 + k) / 4) - Math.floor((grid.battito - 1 + firstBeat()) / 4) + 1;
  return {P, beatTime, beatNear, beatNum, firstBeat, barNum};
}

test("chargement dans la page (variable globale GridModel) et dans node", () => {
  const file = path.join(__dirname, "..", "ui", "js", "grid-model.js");
  const ctx = vm.createContext({});
  vm.runInContext(fs.readFileSync(file, "utf8"), ctx, {filename: file});
  const BrowserGrid = vm.runInContext("GridModel", ctx);
  assert.equal(typeof BrowserGrid, "function");
  assert.equal(typeof BrowserGrid.GridMetronome, "function");
  assert.equal(typeof BrowserGrid.GridOverview, "function");
  assert.equal(BrowserGrid.TAP_GAP_MS, 2000);
  assert.equal(BrowserGrid.fmtBpm(128), "128");
  assert.equal(BrowserGrid.fmtBpm(128.5), "128.50");
  assert.equal(BrowserGrid.fmtBpm(128.0004), "128");
  assert.equal(BrowserGrid.fmtBpm(null), "");
  assert.equal(GridModel.TAP_GAP_MS, 2000);
  assert.equal(GridModel.fmtBpm(128.456), "128.46");
  const g = new BrowserGrid({bpm: 140, inizio: 0.1, battito: 2});
  near(g.beatTime(1), 0.1 + 60 / 140);
  const index = fs.readFileSync(path.join(__dirname, "..", "ui", "index.html"), "utf8");
  assert.ok(index.indexOf('src="js/grid-model.js"') > 0 && index.indexOf('src="js/grid-model.js"') < index.indexOf('src="js/grid.js"'),
    "grid-model.js doit être chargé avant grid.js");
});

test("calculs de lecture identiques à l'ancien éditeur sur des grilles de référence", () => {
  const grids = [
    {bpm: 150, inizio: 0.1, battito: 1},
    {bpm: 128.5, inizio: 0.39995, battito: 3},
    {bpm: 174, inizio: -0.213, battito: 4},
    {bpm: 100, inizio: 0, battito: 2},
    {bpm: 120, inizio: 1.2345, battito: 2},
    {bpm: 90, inizio: 2.01, battito: 3},
  ];
  for (const ref of grids) {
    const m = new GridModel(ref), old = legacy(ref);
    near(m.period, old.P(), 0, "période");
    for (const k of [-13, -4, -1, 0, 1, 2, 7, 12, 31]) {
      near(m.beatTime(k), old.beatTime(k), 0, `position du temps ${k}`);
      same(m.beatNum(k), old.beatNum(k), `numéro du temps ${k}`);
      same(m.barNum(k), old.barNum(k), `numéro de mesure du temps ${k}`);
    }
    for (const t of [-0.5, 0, 0.08, 0.1, 0.37, 0.999, 1.25, 7.77]) {
      same(m.beatNear(t), old.beatNear(t), `temps le plus proche de ${t}`);
    }
    near(m.firstBeat(), old.firstBeat(), 0, "premier temps du fichier");
    for (const t of [-0.2, 0, 0.099, 0.1, 0.1001, 0.5, 1.2345]) {
      same(m.beatAtOrAfter(t), Math.ceil((t - ref.inizio) / (60 / ref.bpm)));
    }
  }
});

test("calage : ±1 et ±10 ms, ½ temps, et message court", () => {
  const ref = {bpm: 150, inizio: 0.1, battito: 2};
  const m = new GridModel(ref);
  const before = Array.from({length: 12}, (_, i) => m.beatTime(i - 4));

  same(m.shift(0.001), "Premier temps décalé de +1 ms");
  near(m.inizio, 0.101, 1e-12);
  for (let i = 0; i < 12; i++) near(m.beatTime(i - 4), before[i] + 0.001, 1e-12);

  same(m.shift(-0.01), "Premier temps décalé de −10 ms");
  near(m.inizio, 0.091, 1e-12);

  const bpmBefore = m.bpm, battitoBefore = m.battito;
  const beforeHalf = Array.from({length: 8}, (_, i) => m.beatTime(i - 2));
  same(m.shiftHalfBeat(), "Grille décalée d'un demi-temps");
  near(m.inizio, 0.091 + (60 / bpmBefore) / 2, 1e-12);
  for (let i = 0; i < 8; i++) near(m.beatTime(i - 2), beforeHalf[i] + (60 / bpmBefore) / 2, 1e-12);
  same(m.bpm, bpmBefore);
  same(m.battito, battitoBefore);
  same(m.history.length, 3);
  same(m.dirty, true);
  same(m.canUndo, true);
});

test("BPM fixé autour d'un instant d'ancrage : le temps le plus proche reste en place", () => {
  const m = new GridModel({bpm: 120, inizio: 0.25, battito: 2});
  const anchor = 0.8;
  const k = m.beatNear(anchor), locked = m.beatTime(k), num = m.beatNum(k);
  same(m.setBpm(60, anchor), "");
  same(m.bpm, 60);
  near(m.beatTime(k), locked, 1e-12);
  same(m.beatNum(k), num);
  same(m.history.length, 1);

  // même BPM après arrondi à 3 décimales : rien ne change, pas de message, pas d'historique
  same(m.setBpm(60.0004, anchor), null);
  same(m.history.length, 1);

  // l'ancrage à un autre endroit garde le temps qui y est
  const a2 = 2.1, k2 = m.beatNear(a2), t2 = m.beatTime(k2);
  same(m.nudgeBpm(-0.01, a2), "");
  same(m.bpm, 59.99);
  near(m.beatTime(k2), t2, 1e-12);
  same(m.history.length, 2);
  const a3 = 3.3, k3 = m.beatNear(a3), t3 = m.beatTime(k3);
  same(m.nudgeBpm(0.01, a3), "");
  same(m.bpm, 60);
  near(m.beatTime(k3), t3, 1e-12);
});

test("Arrondir, ×2 et ÷2 : ancrage, limites 40 à 300 et messages", () => {
  const m = new GridModel({bpm: 128.6, inizio: 0.2, battito: 1});
  const anchor = 4.2;
  let k = m.beatNear(anchor), locked = m.beatTime(k);

  same(m.roundBpm(anchor), "BPM arrondi à 129");
  same(m.bpm, 129);
  near(m.beatTime(k), locked, 1e-12);
  same(m.history.length, 1);

  same(m.roundBpm(anchor), null);  // déjà entier : rien ne change
  same(m.history.length, 1);

  k = m.beatNear(anchor);
  locked = m.beatTime(k);
  same(m.scaleBpm(0.5, anchor), "BPM divisé par deux : 64.50");
  same(m.bpm, 64.5);
  near(m.beatTime(k), locked, 1e-12);

  k = m.beatNear(anchor);
  locked = m.beatTime(k);
  same(m.scaleBpm(2, anchor), "BPM doublé : 129");
  same(m.bpm, 129);
  near(m.beatTime(k), locked, 1e-12);

  same(m.scaleBpm(2, anchor), "BPM doublé : 258");
  same(m.bpm, 258);
  same(m.history.length, 4);

  const state = m.snapshot(), hist = m.history.length;
  const high = new GridModel({bpm: 200, inizio: 0.1, battito: 1});
  same(high.scaleBpm(2, 1), "400 BPM : hors limites (40 à 300)");
  same(high.bpm, 200);
  same(high.history.length, 0);
  assert.deepEqual(m.snapshot(), state);
  same(m.history.length, hist);

  const low = new GridModel({bpm: 60, inizio: 0.1, battito: 1});
  same(low.scaleBpm(0.5, 1), "30 BPM : hors limites (40 à 300)");
  same(low.bpm, 60);
  same(low.history.length, 0);
  same(low.setBpm(39.5, 1), "39.50 BPM : hors limites (40 à 300)");
  same(low.setBpm(300.5, 1), "300.50 BPM : hors limites (40 à 300)");
  same(low.history.length, 0);
  same(low.dirty, false);
});

test("temps 1 un temps plus tôt ou plus tard, et Alt+clic sur un temps", () => {
  const ref = {bpm: 120, inizio: 0.2, battito: 1};
  const m = new GridModel(ref);
  const times = Array.from({length: 8}, (_, i) => m.beatTime(i - 2));

  same(m.moveBeatOne(-1), "Temps 1 de la mesure déplacé");
  same(m.battito, 2);
  for (let i = 0; i < 8; i++) near(m.beatTime(i - 2), times[i], 0, "le calage ne bouge pas");
  same(m.beatNum(-1), 1);  // temps 1 un temps plus tôt qu'avant (il était sur le temps 0)
  same(m.beatNum(0), 2);

  same(m.moveBeatOne(1), "Temps 1 de la mesure déplacé");
  same(m.battito, 1);
  same(m.beatNum(0), 1);
  same(m.moveBeatOne(1), "Temps 1 de la mesure déplacé");
  same(m.battito, 4);
  same(m.beatNum(1), 1);  // temps 1 un temps plus tard qu'avant
  same(m.beatNum(0), 4);
  same(m.history.length, 3);

  const a = new GridModel({bpm: 120, inizio: 0.2, battito: 1});
  same(a.setBeatOneAtBeat(5), "Temps 1 placé sur la mesure 3");
  same(a.battito, 4);
  same(a.beatNum(5), 1);
  same(a.beatAtOrAfter(0), 0);
  near(a.beatTime(5), 0.2 + 5 * 0.5, 0, "Alt+clic ne change ni le BPM ni le calage");

  // Alt+clic sur un temps déjà temps 1 : l'éditeur actuel pousse quand même une entrée d'historique
  const b = new GridModel({bpm: 120, inizio: 0.2, battito: 1});
  same(b.setBeatOneAtBeat(0), "Temps 1 placé sur la mesure 1");
  same(b.battito, 1);
  same(b.history.length, 1);
});

test("tap tempo : moyenne des taps, application au 4e tap, ancrage sur la tête de lecture et série après 2 s", () => {
  const m = new GridModel({bpm: 150, inizio: 0.25, battito: 2});
  const anchor = 1.3, k = m.beatNear(anchor), locked = m.beatTime(k), num = m.beatNum(k);

  // 1 à 3 taps : la grille ne change pas, mais la série compte les taps et calcule le BPM en cours
  same(m.tap(1000, anchor), null);
  same(m.bpm, 150);
  same(m.inizio, 0.25);
  same(m.history.length, 0);
  same(m.tapCount, 1);
  same(m.tapBpm, null);

  m.tap(1500, anchor);
  same(m.bpm, 150);
  same(m.inizio, 0.25);
  same(m.history.length, 0);
  same(m.tapCount, 2);
  near(m.tapBpm, 120, 1e-9, "BPM en cours après 2 taps");

  m.tap(2000, anchor);
  same(m.bpm, 150);
  same(m.inizio, 0.25);
  same(m.history.length, 0);
  same(m.tapCount, 3);
  near(m.tapBpm, 120, 1e-9, "BPM en cours après 3 taps");

  // 4e tap à 500 ms d'écart : 120,0 BPM s'applique, ancré sur la tête de lecture
  same(m.tap(2500, anchor), "BPM tapé : 120.0");
  same(m.bpm, 120);
  same(m.history.length, 1);
  same(m.dirty, true);
  near(m.beatTime(k), locked, 1e-12, "le temps sous la tête de lecture reste en place");
  same(m.beatNum(k), num);
  same(m.tapCount, 4);
  near(m.tapBpm, 120, 1e-9);

  // 5e tap de la même série : le BPM moyen se précise, sans nouvelle entrée d'historique
  same(m.tap(3300, anchor), "BPM tapé : 104.3");  // 60000 × 4 / 2300 = 104,3478…
  same(m.bpm, 104.3);
  near(m.beatTime(k), locked, 1e-12, "toujours ancré sur la tête de lecture");
  same(m.history.length, 1, "un seul historique pour toute la série");
  same(m.tapCount, 5);
  near(m.tapBpm, 104.3, 1e-9);

  // intervalles irréguliers : moyenne de tous les intervalles, arrondie au dixième
  const irr = new GridModel({bpm: 150, inizio: 0.1, battito: 1});
  for (const ms of [0, 450, 1000, 1400]) irr.tap(ms, 1);
  same(irr.bpm, 128.6);  // 60000 × 3 / 1400 = 128,5714…

  // exactement 2 s : même série ; plus de 2 s : nouvelle série
  const edge = new GridModel({bpm: 150, inizio: 0, battito: 1});
  edge.tap(0, 0);
  edge.tap(500, 0);
  edge.tap(1000, 0);
  same(edge.tap(3000, 0), "BPM tapé : 60.0");  // 2000 ms exactement : même série, 60000 × 3 / 3000
  same(edge.bpm, 60);

  const g = new GridModel({bpm: 150, inizio: 0, battito: 1});
  for (const ms of [0, 500, 1000, 1500]) g.tap(ms, 1);
  same(g.bpm, 120);
  same(g.history.length, 1);
  same(g.tap(3501, 1), null);  // 2001 ms sans tap : la série repart de zéro
  same(g.tapCount, 1);
  same(g.tapBpm, null);
  same(g.bpm, 120);
  same(g.history.length, 1);
  same(g.tap(3901, 1), null);
  same(g.tap(4301, 1), null);
  same(g.tap(4701, 1), "BPM tapé : 150.0");
  same(g.bpm, 150);
  same(g.history.length, 2, "le premier BPM de la nouvelle série ajoute une entrée");
});

test("tap tempo : hors limites refusé avec message, et un seul Ctrl+Z ramène le BPM d'avant la série", () => {
  // trop lent : 1600 ms d'écart = 37,5 BPM
  const slow = new GridModel({bpm: 150, inizio: 0.2, battito: 3});
  slow.tap(0, 0);
  slow.tap(1600, 0);
  slow.tap(3200, 0);
  same(slow.tap(4800, 0), "37.5 BPM : hors limites (40 à 300)");
  same(slow.bpm, 150);
  same(slow.inizio, 0.2);
  same(slow.battito, 3);
  same(slow.history.length, 0);
  same(slow.dirty, false);

  // trop rapide : 100 ms d'écart = 600,0 BPM
  const fast = new GridModel({bpm: 150, inizio: 0.2, battito: 3});
  fast.tap(0, 0);
  fast.tap(100, 0);
  fast.tap(200, 0);
  same(fast.tap(300, 0), "600.0 BPM : hors limites (40 à 300)");
  same(fast.bpm, 150);
  same(fast.inizio, 0.2);
  same(fast.history.length, 0);
  same(fast.dirty, false);

  // un seul « annuler » ramène le BPM d'avant la série, même après plusieurs taps appliqués
  const u = new GridModel({bpm: 150, inizio: 0.25, battito: 2});
  const anchor = 1.3;
  for (const ms of [0, 500, 1000, 1500]) u.tap(ms, anchor);
  same(u.bpm, 120);
  same(u.history.length, 1);
  u.tap(2100, anchor);  // 60000 × 4 / 2100 = 114,2857… → 114,3
  same(u.bpm, 114.3);
  same(u.history.length, 1, "les taps suivants de la série ne poussent pas d'historique");
  same(u.undo(), "Modification annulée");
  same(u.bpm, 150);
  near(u.inizio, 0.25, 1e-12);
  same(u.battito, 2);
  same(u.history.length, 0);
  same(u.dirty, false);
  same(u.tapCount, 0, "l'annulation referme la série");

  // après une annulation, une nouvelle série repousse une entrée et s'annule à nouveau d'un coup
  for (const ms of [5000, 5500, 6000, 6500]) u.tap(ms, anchor);
  same(u.bpm, 120);
  same(u.history.length, 1);
  same(u.undo(), "Modification annulée");
  same(u.bpm, 150);
  same(u.history.length, 0);

  // fin de série explicite (l'éditeur la vide après 2 s sans tap) : les taps suivants repartent de zéro
  const c = new GridModel({bpm: 150});
  c.tap(0, 0);
  c.tap(500, 0);
  same(c.tapCount, 2);
  near(c.tapBpm, 120, 1e-9);
  c.clearTaps();
  same(c.tapCount, 0);
  same(c.tapBpm, null);
  c.tap(1000, 0);
  same(c.tapCount, 1);
  same(c.tapBpm, null);
});

test("placer le temps 1 à un instant : un temps tombe à cet instant, numéro 1, BPM inchangé, annulable", () => {
  const m = new GridModel({bpm: 128, inizio: 0.2, battito: 3});
  const P = m.period, t = 4.321;
  same(m.placeBeatOneAt(t), "Temps 1 placé à 4.321 s");
  same(m.bpm, 128);
  near(m.beatTime(0), t, 0, "un temps tombe exactement à l'instant cliqué");
  same(m.beatNum(0), 1, "ce temps est le temps 1");
  same(m.battito, 1);
  for (const k of [-3, -1, 1, 4, 9]) near(m.beatTime(k), t + k * P, 1e-12, `temps ${k} espacé du BPM`);
  same(m.history.length, 1);
  same(m.dirty, true);

  same(m.undo(), "Modification annulée");
  same(m.bpm, 128);
  near(m.inizio, 0.2, 0, "calage restauré");
  same(m.battito, 3);
  same(m.history.length, 0);
  same(m.dirty, false);
});

test("annuler et revenir à l'analyse", () => {
  const auto = {bpm: 130, inizio: 0.15, battito: 2, sure: true, src: "auto"};
  const m = new GridModel(auto);
  same(m.undo(), null);
  same(m.dirty, false);

  m.setBpm(128, 1);
  m.moveBeatOne(1);
  m.shift(0.01);
  same(m.history.length, 3);
  same(m.bpm, 128);
  same(m.battito, 1);
  near(m.inizio, 0.14557692307692305, 1e-9, "état courant");  // ancrage à 1 s sur le temps 2, puis +10 ms

  same(m.undo(), "Modification annulée");
  same(m.history.length, 2);
  same(m.dirty, true);
  m.undo();
  same(m.undo(), "Modification annulée");
  same(m.history.length, 0);
  same(m.dirty, false);
  same(m.canUndo, false);
  same(m.bpm, 130);
  same(m.inizio, 0.15);
  same(m.battito, 2);
  same(m.undo(), null);

  m.shift(-0.001);
  same(m.resetToAnalysis(auto), "Grille de l'analyse rétablie");
  same(m.bpm, 130);
  same(m.inizio, 0.15);
  same(m.battito, 2);
  same(m.history.length, 0);
  same(m.dirty, false);
  same(m.canUndo, false);
});

test("conversion pour l'enregistrement : normalisation et cas de l'arrondi sur le temps suivant", () => {
  // 120 BPM : une période de 0,5 s. 0,49997 s s'arrondit à 0,5 s, soit le temps suivant.
  const m = new GridModel({bpm: 120, inizio: 0.49997, battito: 1});
  const saved = m.forSave();
  assert.deepEqual(saved, {bpm: 120, inizio: 0, battito: 4});
  assert.ok(40 <= saved.bpm && saved.bpm <= 300);
  assert.ok(0 <= saved.inizio && saved.inizio < 60 / saved.bpm + 0.001);
  assert.ok([1, 2, 3, 4].includes(saved.battito));

  const n = new GridModel({bpm: 150, inizio: -0.4321, battito: 3});
  const ns = n.forSave();
  same(ns.bpm, 150);
  near(ns.inizio, 0.3679, 0, "premier temps ramené dans la première période");
  assert.ok(ns.inizio >= 0 && ns.inizio < 60 / 150 + 0.001);
  assert.ok([1, 2, 3, 4].includes(ns.battito));

  // Même résultat que la conversion de l'ancien éditeur de grille, sur plusieurs états.
  const oldSave = (bpm, inizio, battito) => {
    const P = 60 / bpm;
    let k = Math.floor(inizio / P), first = Math.round((inizio - k * P) * 10000) / 10000;
    if (first >= P) { k += 1; first = Math.max(0, Math.round((first - P) * 10000) / 10000); }
    return {bpm, inizio: first, battito: (((battito - 1 - k) % 4) + 4) % 4 + 1};
  };
  for (const [bpm, inizio, battito] of [
    [120, 0.25, 1], [120, 0.49997, 1], [128.125, 0.39995, 3], [174, -0.213, 4],
    [150, 1.2345, 2], [60, 1.99996, 4], [129, 0.91523740460776, 4],
  ]) {
    assert.deepEqual(new GridModel({bpm, inizio, battito}).forSave(), oldSave(bpm, inizio, battito), `${bpm} BPM, ${inizio} s`);
  }
});

test("métronome : clics des temps à partir d'une position, accents du temps 1, et boucle de 16 temps", () => {
  const take = (seq, n) => Array.from({length: n}, () => seq.next());
  const nearBeats = (got, want, label) => got.forEach((c, i) => near(c.pos, want[i], 1e-9, `${label} clic ${i}`));

  // 120 BPM, temps 1 sur le temps 0 : un clic toutes les 0,5 s, plus aigu sur les temps 1 (toutes les 4)
  const m = new GridModel({bpm: 120, inizio: 0, battito: 1});
  const plain = new GridMetronome(m, {from: 0});
  const clicks = take(plain, 8);
  nearBeats(clicks, [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5], "sans boucle");
  assert.deepEqual(clicks.map(c => c.accent), [true, false, false, false, true, false, false, false]);

  // part d'une position quelconque : premier clic sur le premier temps à partir de là
  nearBeats(take(new GridMetronome(m, {from: 0.6}), 3), [1, 1.5, 2], "depuis 0,6 s");

  // boucle de 16 temps (8 s à 120 BPM) à partir de 0,2 s : 16 clics dans le tour, puis retour au premier
  const loop = new GridMetronome(m, {from: 0.2, loopLength: 8});
  const first = take(loop, 16);
  nearBeats(first, Array.from({length: 16}, (_, i) => 0.5 + i * 0.5), "boucle 16 temps");
  assert.deepEqual(first.filter(c => c.accent).map(c => c.pos), [2, 4, 6, 8]);
  const after = take(loop, 2);
  nearBeats(after, [0.5, 1], "tour suivant");
  assert.deepEqual(after.map(c => c.accent), [false, false]);

  // boucle dont le départ tombe pile sur un temps 1 : ce temps est cliqué à chaque tour
  const l2 = new GridMetronome(new GridModel({bpm: 120, inizio: 0.1, battito: 1}), {from: 0.1, loopLength: 8});
  const cycle = take(l2, 17);
  nearBeats(cycle.slice(0, 16), Array.from({length: 16}, (_, i) => 0.1 + i * 0.5), "boucle depuis un temps");
  near(cycle[16].pos, 0.1, 1e-9, "retour au temps 1 du début de boucle");
  assert.equal(cycle[0].accent, true);
  assert.equal(cycle[16].accent, true);
  assert.equal(cycle[16].pos, cycle[0].pos);

  // reprise en cours de boucle : repart du premier temps après la position sans changer le tour
  const l3 = new GridMetronome(m, {from: 0.2, loopLength: 8, at: 7.8});
  nearBeats(take(l3, 2), [8, 0.5], "reprise vers la fin du tour");
  assert.equal(take(new GridMetronome(m, {from: 0.2, loopLength: 8, at: 7.8}), 1)[0].accent, true);

  // lecture longue : sur 6 minutes, l'intervalle entre deux clics ne dérive pas et les accents restent sur les temps 1
  const long = new GridMetronome(new GridModel({bpm: 147, inizio: 0.1234, battito: 3}), {from: 0});
  const period = 60 / 147;
  let prev = long.next(), count = 0, maxDrift = 0, accents = 0;
  for (let i = 0; i < 900; i++) {
    const c = long.next();
    maxDrift = Math.max(maxDrift, Math.abs((c.pos - prev.pos) - period));
    if (c.accent) { accents++; assert.equal((i + 1) % 4, 2, `accent au clic ${i + 1}`); }
    prev = c;
    count++;
  }
  same(count, 900);
  assert.ok(maxDrift < 1e-9, `dérive max ${maxDrift}`);
  same(accents, 225);
  near(prev.pos, 0.1234 + 900 * period, 1e-9, "position après 900 clics");
});

test("aller-retour de l'enregistrement : mêmes positions à 0,1 ms près et mêmes numéros", () => {
  const grids = [
    {bpm: 120, inizio: 0.49997, battito: 1},   // arrondi sur le temps suivant
    {bpm: 128.125, inizio: 0.39995, battito: 3},
    {bpm: 174, inizio: -0.213, battito: 4},
    {bpm: 100, inizio: 0, battito: 2},
    {bpm: 90, inizio: 2.01, battito: 1},
    {bpm: 140, inizio: 0.1234, battito: 2},
    {bpm: 60, inizio: 1.99996, battito: 4},
  ];
  for (const ref of grids) {
    const before = new GridModel(ref);
    const saved = before.forSave();
    assert.ok(40 <= saved.bpm && saved.bpm <= 300, "BPM dans les limites serveur");
    assert.ok(0 <= saved.inizio && saved.inizio < 60 / saved.bpm + 0.001, "premier temps dans la première mesure");
    assert.ok([1, 2, 3, 4].includes(saved.battito), "battito de 1 à 4");
    const after = new GridModel(saved);  // relecture de ce que le serveur a enregistré
    for (let k = -8; k <= 24; k++) {
      const t = before.beatTime(k), num = before.beatNum(k);
      if (t < -0.001 || t > 30) continue;
      const k2 = after.beatNear(t);
      near(after.beatTime(k2), t, 0.0001, `position du temps ${k} de ${JSON.stringify(ref)}`);
      same(after.beatNum(k2), num, `numéro du temps ${k} de ${JSON.stringify(ref)}`);
    }
  }
});

test("vue d'ensemble : un clic à l'abscisse x amène la tête de lecture à l'instant correspondant, borné au son", () => {
  const ov = new GridModel.GridOverview({duration: 360, width: 800});  // son de 6 min sur 800 px
  same(ov.timeAt(0), 0, "bord gauche : début du son");
  same(ov.timeAt(800), 360, "bord droit : fin du son");
  near(ov.timeAt(400), 180, 1e-9, "milieu");
  near(ov.timeAt(720), 324, 1e-9, "outro (90 %)");
  // glisser au-delà de la vue d'ensemble : la tête reste au début ou à la fin du son
  same(ov.timeAt(-35), 0, "à gauche de la vue d'ensemble");
  same(ov.timeAt(1000), 360, "à droite de la vue d'ensemble");
  // son sans durée connue ou vue d'ensemble sans largeur : début du son, jamais NaN
  same(new GridModel.GridOverview({duration: 0, width: 800}).timeAt(400), 0);
  same(new GridModel.GridOverview({duration: 360, width: 0}).timeAt(400), 0);
});

test("vue d'ensemble : cliquer sur la tête de lecture ne la déplace pas", () => {
  const ov = new GridModel.GridOverview({duration: 240, width: 600});
  for (const t of [0, 12.5, 80, 199.99, 240]) near(ov.timeAt(ov.xAt(t)), t, 1e-9, `tête à ${t} s`);
  // tête hors du son : sa place est au bord, un clic dessus la ramène dans le son
  same(ov.timeAt(ov.xAt(-3)), 0, "avant le début");
  same(ov.timeAt(ov.xAt(250)), 240, "après la fin");
});

test("vue d'ensemble : la zone affichée va du début à la fin de ce que montre l'onde zoomée", () => {
  const ov = new GridModel.GridOverview({duration: 400, width: 800});
  const shown = view => { const z = ov.zone(view); return [ov.timeAt(z.x0), ov.timeAt(z.x1)]; };  // clic sur ses bords
  const ends = (view, from, to, label) => {
    const [a, b] = shown(view);
    near(a, from, 1e-9, `${label} : bord gauche`);
    near(b, to, 1e-9, `${label} : bord droit`);
  };
  ends({a: 100, b: 140}, 100, 140, "milieu du son");
  ends({a: -10, b: 30}, 0, 30, "tête au début du son (l'onde zoomée déborde avant 0)");
  ends({a: 380, b: 420}, 380, 400, "tête à la fin du son");
  ends({a: -150, b: 550}, 0, 400, "onde zoomée plus large que le son entier");
});

test("vue d'ensemble : la zone affichée contient la tête de lecture et reste dans la vue d'ensemble, même en Loupe sur un long son", () => {
  for (const [duration, width] of [[30, 800], [400, 800], [3600, 800], [400, 300]]) {
    const ov = new GridModel.GridOverview({duration, width});
    for (const span of [2 * 60 / 174, 30, 2 * duration]) {  // Loupe à 174 BPM, Vue large, plus large que le son
      for (const head of [0, 0.3, duration / 3, duration - 0.1, duration]) {
        const z = ov.zone({a: head - span / 2, b: head + span / 2}), x = ov.xAt(head);
        const label = `${duration} s sur ${width} px, ${span.toFixed(2)} s affichées, tête à ${head} s`;
        assert.ok(z.x0 >= 0 && z.x1 <= width, `${label} : zone dans la vue d'ensemble (${z.x0} → ${z.x1})`);
        assert.ok(z.x0 <= x && x <= z.x1, `${label} : la tête (${x}) est dans la zone (${z.x0} → ${z.x1})`);
        assert.ok(z.x1 > z.x0, `${label} : zone visible`);
      }
    }
  }
  // son sans durée connue : pas de zone affichée
  const empty = new GridModel.GridOverview({duration: 0, width: 800}).zone({a: 0, b: 10});
  same(empty.x1 - empty.x0, 0);
});
