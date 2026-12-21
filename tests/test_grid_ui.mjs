/* Recette navigateur de l'éditeur de grille : lance Wavhunt sur des données jetables et Chrome headless via
   tests/ui/harness.mjs, puis exerce les parcours clés (navigation, déplacement clavier, lecture Web Audio, volumes,
   tap tempo, saisie BPM, temps 1, sauvegarde) avec de vrais événements souris et clavier. Aucune donnée réelle n'est
   utilisée.

       node tests/test_grid_ui.mjs

   Affiche un compteur PASS/FAIL et sort avec un code non nul en cas d'échec (ou si Chrome manque). */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";
import { startHarness, HarnessError, sleep } from "./ui/harness.mjs";

let pass = 0, fail = 0;
function check(name, ok, detail = "") {
  if (ok) pass++; else fail++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? "  (" + detail + ")" : ""}`);
}
function near(got, want, tol, label) {
  check(label, typeof got === "number" && typeof want === "number" && Math.abs(got - want) <= tol,
        `${got} au lieu de ${want} ±${tol}`);
}
const gainIs = (a, b) => typeof a === "number" && Math.abs(a - b) < 1e-6;  // GainNode.gain.value est un float32
const sha256 = file => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");

let harness = null;
let exitCode = 0;
try {
  harness = await startHarness();
  const {page, appUrl, tracks, root, dataDir} = harness;
  const trackCount = harness.list.length;
  console.log(`Harnais prêt : ${harness.list.map(t => `#${t.id} ${t.format} ${t.sampleRate} Hz`).join(", ")}`);

  async function waitReady() {
    return page.waitFor(
      `typeof BYID !== "undefined" && BYID && BYID.size === ${trackCount} && document.querySelectorAll("#rows tr[data-id]").length >= ${trackCount}`,
      {timeoutMs: 15000, label: "chargement de la bibliothèque"},
    );
  }

  async function installAudioSpy() {
    await page.evalv(`(() => {
      if (window.__audioSpy) return true;
      window.__audioSpy = true;
      window.__conn = [];
      const orig = AudioNode.prototype.connect;
      AudioNode.prototype.connect = function(dest, ...args) {
        window.__conn.push({node: this, target: dest});
        return orig.call(this, dest, ...args);
      };
      return true;
    })()`);
  }

  async function reloadApp() {
    const token = crypto.randomBytes(6).toString("hex");
    await page.evalv(`window.__reloadToken = ${JSON.stringify(token)}`);
    await page.goto(`${appUrl}?r=${token}`);
    await page.waitFor(
      `typeof BYID !== "undefined" && BYID && BYID.size === ${trackCount} && window.__reloadToken !== ${JSON.stringify(token)} && document.querySelectorAll("#rows tr[data-id]").length >= ${trackCount}`,
      {timeoutMs: 15000, label: "rechargement de la bibliothèque"},
    );
    await installAudioSpy();
    await sleep(80);
  }

  async function waitLoaded() {
    const end = Date.now() + 30000;
    while (Date.now() < end) {
      const s = await page.evalv(`(() => {
        const load = document.querySelector("#geLoad");
        return {ready: typeof GE !== "undefined" && !!GE && !!GE.buf && !!load && load.hidden,
                hasGe: typeof GE !== "undefined" && !!GE, text: load?.textContent || ""};
      })()`);
      if (s.ready) return;
      if (s.hasGe && s.text && /illisible|indisponible|erreur/i.test(s.text)) throw new Error("chargement du son : " + s.text);
      await sleep(50);
    }
    throw new Error("chargement du son trop long");
  }

  async function openTrack(track) {
    await page.click(`#rows [data-grid="${track.id}"]`, {settle: 100});
    await page.waitFor(`typeof GE !== "undefined" && !!GE && !!document.querySelector("#geLoad")`,
                      {timeoutMs: 5000, label: "ouverture de l'éditeur de grille"});
    await waitLoaded();
    await page.waitFor(`(() => { const g = typeof GE !== "undefined" ? GE : null; return !!g && Array.isArray(g.peaks) && g.peaks.length > 0; })()`,
                      {timeoutMs: 15000, label: "chargement de l'onde et de la vue d'ensemble"});
    await sleep(120);
  }

  async function closeEditor() {
    await page.key("Escape", "Escape", 27, 0, {settle: 80});
    await page.waitFor(`!document.querySelector("dialog.dlg-grid[open]")`,
                      {timeoutMs: 4000, label: "fermeture de l'éditeur de grille"});
  }

  async function scrollEditorTop() {
    await page.evalv(`(() => { const d = document.querySelector(".dlg-grid"); if (d) d.scrollTop = 0; return true; })()`);
    await sleep(60);
  }

  async function scrollTo(selector) {
    await page.evalv(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (e) e.scrollIntoView({block: "center", inline: "nearest"}); return true; })()`);
    await sleep(60);
  }

  async function waitPlaying() {
    await page.waitFor(
      `typeof GE !== "undefined" && !!GE && !!GE.play && GE.play.clicks.length > 0 && typeof gridCtx !== "undefined" && !!gridCtx && gridCtx.state === "running"`,
      {timeoutMs: 6000, label: "lecture Web Audio et clics programmés"},
    );
  }

  async function state() {
    return page.evalv(`(() => {
      const g = typeof GE !== "undefined" ? GE : null;
      const m = g && g.model, p = g && g.play, n = gridNodes, ctx = gridCtx;
      const el = id => document.getElementById(id);
      return {
        open: document.querySelectorAll("dialog.dlg-grid[open]").length,
        id: g && g.t.id,
        header: document.querySelector(".dlg-file b")?.textContent || "",
        dur: g && g.dur, sr: g && g.sr,
        ctxRate: ctx && ctx.sampleRate, ctxState: ctx && ctx.state,
        buf: g && g.buf ? {channels: g.buf.numberOfChannels, length: g.buf.length, sampleRate: g.buf.sampleRate, duration: g.buf.duration} : null,
        loadHidden: el("geLoad")?.hidden, loadText: el("geLoad")?.textContent || "",
        peaks: g && Array.isArray(g.peaks) ? g.peaks.length : 0,
        ovH: el("geOv")?.getBoundingClientRect().height,
        ovCanvasH: el("geOvCv")?.getBoundingClientRect().height,
        waveW: el("geCv")?.getBoundingClientRect().width,
        waveH: el("geCv")?.getBoundingClientRect().height,
        armed: g && g.armed, msg: g && g.msg,
        playhead: g && g.playhead,
        view: g && g.view ? {a: g.view.a, b: g.view.b} : null,
        bpm: m && m.bpm, inizio: m && m.inizio, battito: m && m.battito,
        dirty: m && m.dirty, history: m && m.history.length,
        snap: m ? m.snapshot() : null,
        tapCount: m ? m.tapCount : 0, tapBpm: m ? m.tapBpm : null,
        tapInfo: el("geTapInfo")?.textContent || "",
        playing: !!p, clicks: p ? p.clicks.length : 0, playT0: p ? p.t0 : null,
        playLabel: el("gePlay")?.textContent || "",
        soundVal: el("geVolSound")?.value ?? null, metroVal: el("geVolMetro")?.value ?? null,
        soundOut: el("geVolSoundOut")?.textContent ?? null, metroOut: el("geVolMetroOut")?.textContent ?? null,
        soundGain: n ? n.sound.gain.value : null, metGain: n ? n.metronome.gain.value : null,
        nodesCtxMatch: !!(n && ctx && n.ctx === ctx && n.sound.context === ctx && n.metronome.context === ctx),
        storage: {
          sound: localStorage.getItem("hq:gridSoundVolume"),
          metro: localStorage.getItem("hq:gridMetronomeVolume"),
          vol: localStorage.getItem("hq:volume"),
        },
        player: {vol: audio.volume, muted: audio.muted, level: VOL.level, range: el("volRange")?.value},
        input: el("geBpm")?.value ?? null,
        active: document.activeElement?.id || document.activeElement?.tagName || "",
        saveDisabled: el("geSave")?.disabled,
      };
    })()`);
  }

  async function graphInfo() {
    return page.evalv(`(() => {
      const g = gridNodes, ctx = gridCtx, p = GE?.play, conn = window.__conn || [];
      const targets = n => conn.filter(e => e.node === n).map(e => e.target);
      const res = {
        hasNodes: !!(g && g.sound && g.metronome),
        sameCtx: !!(g && ctx && g.ctx === ctx && g.sound.context === ctx && g.metronome.context === ctx),
        distinct: !!(g && g.sound !== g.metronome),
        soundToDest: !!(g && ctx && targets(g.sound).includes(ctx.destination)),
        metToDest: !!(g && ctx && targets(g.metronome).includes(ctx.destination)),
        soundGain: g && g.sound ? g.sound.gain.value : null,
        metGain: g && g.metronome ? g.metronome.gain.value : null,
      };
      if (p && g && ctx) {
        const srcTargets = targets(p.src);
        res.srcToSound = srcTargets.includes(g.sound);
        res.srcToDest = srcTargets.includes(ctx.destination);
        const clicks = p.clicks.slice();
        res.clickCount = clicks.length;
        const envs = clicks.map(o => targets(o)[0]);
        res.allClicksToEnv = clicks.length > 0 && envs.every(Boolean);
        res.allEnvsToMet = clicks.length > 0 && envs.every(env => env && targets(env).includes(g.metronome));
        res.anyEnvToDest = envs.some(env => env && targets(env).includes(ctx.destination));
        res.anyClickDirectDest = clicks.some(o => targets(o).includes(ctx.destination));
      }
      return res;
    })()`);
  }

  await waitReady();
  check("application chargée sur les données temporaires", true);
  await installAudioSpy();

  const pv0 = await page.evalv(`(() => {
    const r = document.querySelector("#volRange");
    r.value = "55"; r.dispatchEvent(new Event("input", {bubbles: true}));
    return {vol: audio.volume, level: VOL.level, range: r.value, stored: localStorage.getItem("hq:volume"), muted: audio.muted};
  })()`);
  check("volume du lecteur réglé à 55 % dans le profil Chrome temporaire",
        pv0.vol === 0.55 && pv0.level === 0.55 && pv0.range === "55" && pv0.stored === "0.55" && pv0.muted === false,
        JSON.stringify(pv0));

  console.log("\n== WAV 44,1 kHz : ouverture, vue d'ensemble, navigation sans modifier la grille ==");
  await openTrack(tracks.wav44);
  let st = await state();
  check("WAV 44,1 kHz ouvert : son entier décodé (stéréo, 44,1 kHz, 60 s)",
        st.open === 1 && st.id === tracks.wav44.id && st.buf && st.buf.channels === 2 &&
        st.buf.sampleRate === 44100 && st.sr === 44100 && Math.abs(st.dur - 60) < 0.1 &&
        st.loadHidden === true && st.header.includes("Fixture WAV"),
        JSON.stringify({id: st.id, header: st.header, dur: st.dur, sr: st.sr, buf: st.buf, load: st.loadText}));
  check("onde du lecteur et vue d'ensemble chargées, vue d'ensemble d'au moins 48 px en 1280×800",
        st.peaks > 0 && st.ovH >= 48 && st.ovCanvasH >= 46 && st.waveW > 500 && st.waveH >= 220,
        JSON.stringify({peaks: st.peaks, ovH: st.ovH, ovCanvasH: st.ovCanvasH, waveW: st.waveW, waveH: st.waveH}));
  check("grille initiale propre (150 BPM, temps 1 à 0, temps 1 de mesure 1)",
        st.bpm === 150 && st.inizio === 0 && st.battito === 1 && st.dirty === false && st.history === 0 && st.armed === false,
        JSON.stringify({bpm: st.bpm, inizio: st.inizio, battito: st.battito, dirty: st.dirty, history: st.history}));
  const baseGrid = st.snap;

  console.log("\n== Aide repliable et contrôles de l'éditeur ==");
  const help0 = await page.evalv(`(() => {
    const p = document.querySelector("#geHelp"), b = document.querySelector("#geHelpBtn"), d = document.querySelector(".dlg-grid");
    return {hidden: p.hidden, expanded: b.getAttribute("aria-expanded"), groups: p.querySelectorAll(".ge-help-grp").length,
            text: p.textContent.replace(/\\s+/g, " ").trim(), cards: document.querySelectorAll(".ge-card").length,
            overflowX: d.scrollWidth > d.clientWidth + 1};
  })()`);
  check("aide repliée à l'ouverture : 4 groupes courts prêts à déplier, 3 cartes de réglage",
        help0.hidden === true && help0.expanded === "false" && help0.groups === 4 && help0.cards === 3 &&
        help0.text.length > 200 && help0.text.length < 1400 && !help0.overflowX,
        JSON.stringify({...help0, text: help0.text.length}));
  await page.click("#geHelpBtn", {settle: 120});
  const help1 = await page.evalv(`(() => {
    const p = document.querySelector("#geHelp"), b = document.querySelector("#geHelpBtn"), d = document.querySelector(".dlg-grid");
    const r = p.getBoundingClientRect();
    return {hidden: p.hidden, expanded: b.getAttribute("aria-expanded"), h: Math.round(r.height),
            overflowX: d.scrollWidth > d.clientWidth + 1};
  })()`);
  check("clic sur Aide : le panneau se déplie (4 groupes) sans débordement horizontal",
        help1.hidden === false && help1.expanded === "true" && help1.h >= 120 && !help1.overflowX,
        JSON.stringify(help1));
  await page.key("Escape", "Escape", 27, 0, {settle: 120});
  st = await state();
  const help2 = await page.evalv(`(() => {
    const p = document.querySelector("#geHelp"), b = document.querySelector("#geHelpBtn");
    return {hidden: p.hidden, expanded: b.getAttribute("aria-expanded")};
  })()`);
  check("Échap replie l'aide sans fermer l'éditeur ni toucher à la grille",
        help2.hidden === true && help2.expanded === "false" && st.open === 1 && st.dirty === false &&
        st.history === 0 && st.armed === false,
        JSON.stringify({...help2, open: st.open, dirty: st.dirty, history: st.history}));
  await page.click("#geHelpBtn", {settle: 80});
  await page.click("#geHelpBtn", {settle: 80});
  const help3 = await page.evalv(`document.querySelector("#geHelp").hidden`);
  check("un second clic sur Aide replie le panneau", help3 === true, String(help3));

  await scrollEditorTop();
  let ov = await page.rectOf("#geOvCv");
  await page.clickAt(ov.left + ov.width * 0.6, ov.cy);
  await sleep(160);
  st = await state();
  near(st.playhead, st.dur * 0.6, 0.2, "clic dans la vue d'ensemble : la tête de lecture va à 60 %");
  check("clic dans la vue d'ensemble : grille intacte",
        st.dirty === false && st.history === 0 && st.bpm === baseGrid.bpm && st.inizio === baseGrid.inizio && st.battito === baseGrid.battito,
        JSON.stringify({snap: st.snap, baseGrid, dirty: st.dirty, history: st.history}));

  ov = await page.rectOf("#geOvCv");
  await page.mouse("mousePressed", ov.left + ov.width * 0.6, ov.cy, {button: "left", buttons: 1});
  for (let i = 1; i <= 5; i++) {
    await page.mouse("mouseMoved", ov.left + ov.width * (0.6 - i * 0.04), ov.cy, {button: "left", buttons: 1});
  }
  await page.mouse("mouseReleased", ov.left + ov.width * 0.4, ov.cy, {button: "left", buttons: 0});
  await sleep(160);
  st = await state();
  near(st.playhead, st.dur * 0.4, 0.2, "glisser dans la vue d'ensemble : la tête de lecture va à 40 %");
  check("glisser dans la vue d'ensemble : grille intacte",
        st.dirty === false && st.history === 0 && st.inizio === baseGrid.inizio && st.battito === baseGrid.battito,
        JSON.stringify({snap: st.snap, baseGrid}));

  await scrollTo("#geCv");
  const wave = await page.rectOf("#geCv");
  const headBeforeDrag = st.playhead, spanBeforeDrag = st.view.b - st.view.a;
  await page.mouse("mousePressed", wave.cx, wave.cy, {button: "left", buttons: 1});
  for (let i = 1; i <= 6; i++) {
    await page.mouse("mouseMoved", wave.cx - i * 20, wave.cy, {button: "left", buttons: 1});
  }
  await page.mouse("mouseReleased", wave.cx - 120, wave.cy, {button: "left", buttons: 0});
  await sleep(160);
  st = await state();
  const expectedDrag = Math.min(st.dur, headBeforeDrag + 120 / wave.width * spanBeforeDrag);
  near(st.playhead, expectedDrag, 0.15, "glisser l'onde vers la gauche fait avancer la tête de lecture");
  check("glisser l'onde : grille intacte",
        st.dirty === false && st.history === 0 && st.bpm === baseGrid.bpm && st.inizio === baseGrid.inizio && st.battito === baseGrid.battito,
        JSON.stringify({snap: st.snap, baseGrid}));

  const headBeforeClick = st.playhead;
  await page.clickAt(wave.left + wave.width * 0.5, wave.cy);
  await sleep(120);
  st = await state();
  check("clic simple sur l'onde sans bouton armé : tête et grille intactes",
        Math.abs(st.playhead - headBeforeClick) < 1e-9 && st.dirty === false && st.history === 0 &&
        st.bpm === baseGrid.bpm && st.inizio === baseGrid.inizio,
        JSON.stringify({headBeforeClick, head: st.playhead, snap: st.snap}));

  console.log("\n== Déplacement clavier de la tête de lecture ==");
  await page.key("End", "End", 35);
  await sleep(120);
  st = await state();
  near(st.playhead, st.dur, 0.01, "Fin amène la tête à la fin du son");
  await page.key("Home", "Home", 36);
  await sleep(120);
  st = await state();
  near(st.playhead, 0, 0.01, "Origine ramène la tête au début");
  const wideStep = 16 * 4 * 60 / st.bpm;  // vue large : 16 mesures de 4 temps
  await page.key("PageDown", "PageDown", 34);
  await sleep(120);
  st = await state();
  near(st.playhead, wideStep, 0.01, "Page suivante avance d'une vue large");
  near((st.view.a + st.view.b) / 2, st.playhead, 1e-9, "Page suivante recentre la vue sur la tête");
  await page.key("PageUp", "PageUp", 33);
  await sleep(120);
  st = await state();
  near(st.playhead, 0, 0.01, "Page précédente recule d'une vue large");
  check("déplacement clavier : grille intacte",
        st.dirty === false && st.history === 0 && st.bpm === baseGrid.bpm && st.inizio === baseGrid.inizio &&
        st.battito === baseGrid.battito,
        JSON.stringify({snap: st.snap, baseGrid, history: st.history, dirty: st.dirty}));
  await page.evalv(`document.querySelector("#geBpm").focus()`);
  const headInField = (await state()).playhead;
  await page.key("PageDown", "PageDown", 34);
  await sleep(120);
  st = await state();
  check("touches de déplacement ignorées dans un champ de saisie",
        st.playhead === headInField && st.active === "geBpm",
        JSON.stringify({headInField, head: st.playhead, active: st.active}));
  await page.evalv(`document.querySelector("#gePlay").focus()`);

  console.log("\n== Lecture Web Audio, volumes en direct, indépendance et persistance ==");
  st = await state();
  check("gains Son et Métronome distincts à 80 % par défaut pour l'AudioContext du son",
        gainIs(st.soundGain, 0.8) && gainIs(st.metGain, 0.8) && st.nodesCtxMatch && st.ctxState === "running",
        JSON.stringify({soundGain: st.soundGain, metGain: st.metGain, match: st.nodesCtxMatch, state: st.ctxState}));
  const graph0 = await graphInfo();
  check("câblage initial : gain Son et gain Métronome vers la sortie, sans ancre de lecture",
        graph0.hasNodes && graph0.sameCtx && graph0.distinct && graph0.soundToDest && graph0.metToDest,
        JSON.stringify(graph0));

  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 40});
  await waitPlaying();
  const headPlay = (await state()).playhead;
  await sleep(350);
  st = await state();
  check("Écouter joue le WAV : AudioContext actif, clics programmés, la tête avance",
        st.playing === true && st.ctxState === "running" && st.clicks > 0 && st.playhead > headPlay + 0.1 &&
        st.playLabel.includes("Arrêter"),
        JSON.stringify({playing: st.playing, clicks: st.clicks, headPlay, head: st.playhead, label: st.playLabel}));
  const graph1 = await graphInfo();
  check("graphe en lecture : source → gain Son → sortie, sans chemin direct",
        graph1.srcToSound === true && graph1.srcToDest === false && graph1.soundToDest === true,
        JSON.stringify(graph1));
  check("graphe en lecture : clic → enveloppe → gain Métronome → sortie, sans chemin direct",
        graph1.clickCount > 0 && graph1.allClicksToEnv && graph1.allEnvsToMet &&
        graph1.anyEnvToDest === false && graph1.anyClickDirectDest === false && graph1.metToDest === true,
        JSON.stringify(graph1));
  const kbPlay = await state();
  const kbStep = 16 * 4 * 60 / kbPlay.bpm;
  await page.key("PageDown", "PageDown", 34);
  await waitPlaying();
  st = await state();
  const kbTarget = kbPlay.playhead + kbStep;
  check("Page suivante pendant la lecture : la tête saute d'une vue large et la lecture reprend",
        st.playing === true && st.playT0 > kbPlay.playT0 && Math.abs(st.playhead - kbTarget) < 1.2 &&
        st.playLabel.includes("Arrêter"),
        JSON.stringify({before: kbPlay.playhead, after: st.playhead, target: kbTarget, t0: [kbPlay.playT0, st.playT0], playing: st.playing}));
  const beforeHome = await state();
  await page.key("Home", "Home", 36);
  await waitPlaying();
  st = await state();
  check("Origine pendant la lecture : retour au début et lecture reprise",
        st.playing === true && st.playT0 > beforeHome.playT0 && st.playhead < 0.8,
        JSON.stringify({before: beforeHome.playhead, after: st.playhead, t0: [beforeHome.playT0, st.playT0], playing: st.playing}));
  await page.key("End", "End", 35);
  await sleep(120);
  st = await state();
  check("Fin pendant la lecture : tête à la fin du son, lecture arrêtée",
        st.playing === false && Math.abs(st.playhead - st.dur) < 0.01 && st.playLabel.includes("Écouter"),
        JSON.stringify({playing: st.playing, head: st.playhead, dur: st.dur, label: st.playLabel}));
  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 40});
  await waitPlaying();
  await page.evalv(`window.__volRefs = {src: GE.play.src, t0: GE.play.t0, sound: gridNodes.sound, met: gridNodes.metronome, click: GE.play.clicks[0]}; true`);

  await page.evalv(`document.querySelector("#geVolMetro").focus()`);
  for (let i = 0; i < 5; i++) await page.key("ArrowLeft", "ArrowLeft", 37, 0, {settle: 30});
  await sleep(80);
  st = await state();
  check("flèches sur le curseur Métronome pendant la lecture : 75 %, gain immédiat, lecture continue",
        st.metroVal === "75" && st.metroOut === "75 %" && gainIs(st.metGain, 0.75) && gainIs(st.soundGain, 0.8) &&
        st.storage.metro === "0.75" && st.storage.sound === null && st.playing === true && st.playLabel.includes("Arrêter"),
        JSON.stringify({ui: [st.metroVal, st.metroOut], gains: [st.soundGain, st.metGain], storage: st.storage, playing: st.playing}));
  const live1 = await page.evalv(`(() => {
    const r = window.__volRefs, g = gridNodes, p = GE.play, conn = window.__conn;
    const targets = n => conn.filter(e => e.node === n).map(e => e.target);
    const env = targets(r.click)[0];
    return {sameSrc: p.src === r.src, sameT0: p.t0 === r.t0, sameMet: g.metronome === r.met, sameSound: g.sound === r.sound,
            clickToMet: !!env && targets(env).includes(g.metronome), clickDirect: targets(r.click).includes(gridCtx.destination)};
  })()`);
  check("le clic déjà programmé reste branché sur le même gain Métronome, sans relancer la lecture",
        live1.sameSrc && live1.sameT0 && live1.sameMet && live1.sameSound && live1.clickToMet && !live1.clickDirect,
        JSON.stringify(live1));

  await page.evalv(`(() => { const r = document.getElementById("geVolSound"); r.value = "30"; r.dispatchEvent(new Event("input", {bubbles: true})); return r.value; })()`);
  await sleep(90);
  st = await state();
  check("Son abaissé à 30 % pendant la lecture : affichage, gain et stockage immédiats",
        st.soundVal === "30" && st.soundOut === "30 %" && gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75) &&
        st.storage.sound === "0.3" && st.storage.metro === "0.75" && st.playing === true,
        JSON.stringify({ui: [st.soundVal, st.soundOut], gains: [st.soundGain, st.metGain], storage: st.storage, playing: st.playing}));
  const live2 = await page.evalv(`(() => {
    const r = window.__volRefs, g = gridNodes, p = GE.play;
    return {sameSrc: p.src === r.src, sameT0: p.t0 === r.t0, sameSound: g.sound === r.sound, sameMet: g.metronome === r.met};
  })()`);
  check("baisser le Son ne coupe ni ne relance la lecture en cours",
        live2.sameSrc && live2.sameT0 && live2.sameSound && live2.sameMet && st.playing === true, JSON.stringify(live2));
  check("le volume du lecteur reste à 55 % après les réglages de l'éditeur",
        st.player.vol === 0.55 && st.player.level === 0.55 && st.player.range === "55" &&
        st.storage.vol === "0.55" && st.player.muted === false,
        JSON.stringify({player: st.player, vol: st.storage.vol}));

  const pv1 = await page.evalv(`(() => {
    const r = document.querySelector("#volRange");
    r.value = "40"; r.dispatchEvent(new Event("input", {bubbles: true}));
    return {vol: audio.volume, level: VOL.level, range: r.value, stored: localStorage.getItem("hq:volume")};
  })()`);
  st = await state();
  check("régler le volume du lecteur à 40 % ne change ni les curseurs ni les gains de l'éditeur",
        pv1.vol === 0.4 && pv1.level === 0.4 && pv1.range === "40" && pv1.stored === "0.4" &&
        st.soundVal === "30" && st.metroVal === "75" && gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75) && st.playing === true,
        JSON.stringify({pv: pv1, ui: [st.soundVal, st.metroVal], gains: [st.soundGain, st.metGain]}));
  await page.evalv(`document.querySelector("#volBtn").click()`);
  st = await state();
  check("couper le son du lecteur ne touche pas au son de l'éditeur",
        st.player.muted === true && st.player.vol === 0.4 && st.soundVal === "30" && st.metroVal === "75" &&
        gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75) && st.playing === true,
        JSON.stringify({player: st.player, gains: [st.soundGain, st.metGain]}));
  await page.evalv(`document.querySelector("#volBtn").click()`);
  await sleep(60);
  st = await state();
  check("remettre le son du lecteur : toujours indépendant",
        st.player.muted === false && st.player.vol === 0.4 && gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75),
        JSON.stringify({player: st.player, gains: [st.soundGain, st.metGain]}));

  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 80});
  st = await state();
  check("Arrêter coupe la lecture de l'éditeur", st.playing === false, JSON.stringify({playing: st.playing}));
  await closeEditor();
  await page.key("PageDown", "PageDown", 34);
  st = await state();
  check("éditeur fermé : les touches de déplacement ne font rien",
        st.open === 0 && !st.id, JSON.stringify({open: st.open, id: st.id}));

  await reloadApp();
  st = await state();
  check("après rechargement : stockage local conservé, clés du lecteur et de l'éditeur distinctes",
        st.storage.sound === "0.3" && st.storage.metro === "0.75" && st.storage.vol === "0.4" &&
        st.player.vol === 0.4 && st.player.range === "40",
        JSON.stringify({storage: st.storage, player: st.player}));
  await openTrack(tracks.wav44);
  st = await state();
  check("réouverture du WAV : Son 30 % et Métronome 75 % retrouvés, lecteur toujours à 40 %",
        st.soundVal === "30" && st.metroVal === "75" && st.soundOut === "30 %" && st.metroOut === "75 %" &&
        gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75) && st.player.vol === 0.4 && st.player.range === "40",
        JSON.stringify({ui: [st.soundVal, st.metroVal], gains: [st.soundGain, st.metGain], player: st.player}));

  console.log("\n== Tap tempo avec de vrais appuis pendant la lecture ==");
  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 40});
  await waitPlaying();
  await page.evalv(`(() => {
    window.__tapTimes = [];
    document.querySelector("#geTap").addEventListener("pointerdown", () => window.__tapTimes.push(performance.now()), {capture: true});
    return true;
  })()`);
  const tapBtn = await page.rectOf("#geTap");
  for (let i = 0; i < 4; i++) {
    await page.mouse("mousePressed", tapBtn.cx, tapBtn.cy, {button: "left", buttons: 1});
    await page.mouse("mouseReleased", tapBtn.cx, tapBtn.cy, {button: "left", buttons: 0});
    if (i < 3) await sleep(500);
  }
  await sleep(120);
  const tapTimes = await page.evalv(`window.__tapTimes`);
  const expectedTap = Math.round(60000 * 3 / (tapTimes[3] - tapTimes[0]) * 10) / 10;
  st = await state();
  check("TAP pendant la lecture : 4 appuis réels appliquent la moyenne mesurée (arrondie au dixième)",
        st.tapCount === 4 && Math.abs(st.tapBpm - expectedTap) <= 0.11 && st.tapBpm > 90 && st.tapBpm < 160 &&
        Math.abs(st.bpm - st.tapBpm) < 1e-9 && /^4 taps · \d+\.\d BPM$/.test(st.tapInfo) &&
        st.history === 1 && st.dirty === true && st.playing === true,
        JSON.stringify({tapCount: st.tapCount, bpm: st.bpm, tapBpm: st.tapBpm, expectedTap, tapTimes, info: st.tapInfo, history: st.history}));
  await page.key("z", "KeyZ", 90, 2);
  await sleep(120);
  st = await state();
  check("un seul Ctrl+Z annule toute la série de taps pendant la lecture",
        st.bpm === 150 && st.inizio === 0 && st.battito === 1 && st.history === 0 && st.dirty === false &&
        st.tapCount === 0 && st.tapInfo === "" && st.playing === true,
        JSON.stringify({snap: st.snap, history: st.history, dirty: st.dirty, tapCount: st.tapCount, info: st.tapInfo, playing: st.playing}));

  console.log("\n== Saisie BPM pendant la lecture : valeur gardée, appliquée, refus hors limites ==");
  await page.evalv(`(() => { const b = document.querySelector("#geBpm"); b.focus(); b.select(); return document.activeElement.id; })()`);
  await sleep(120);
  st = await state();
  check("champ BPM focalisé pendant la lecture", st.active === "geBpm" && st.playing === true, JSON.stringify({active: st.active, playing: st.playing}));
  await page.insertText("128");
  await sleep(180);
  st = await state();
  check("pendant la lecture, le champ BPM garde la saisie « 128 »",
        st.input === "128" && st.active === "geBpm" && st.playing === true && st.bpm === 150,
        JSON.stringify({input: st.input, active: st.active, playing: st.playing, bpm: st.bpm}));
  await page.key("Tab", "Tab", 9);
  await sleep(180);
  st = await state();
  check("« 128 » s'applique à la validation : BPM 128, une entrée, lecture continue",
        st.bpm === 128 && st.input === "128" && st.history === 1 && st.dirty === true && st.playing === true && st.active !== "geBpm",
        JSON.stringify({bpm: st.bpm, input: st.input, history: st.history, playing: st.playing, active: st.active, msg: st.msg}));
  await page.evalv(`(() => { const b = document.querySelector("#geBpm"); b.focus(); b.select(); return document.activeElement.id; })()`);
  await page.insertText("600");
  await sleep(180);
  st = await state();
  check("saisie hors limites « 600 » : le champ garde la saisie pendant qu'on tape",
        st.input === "600" && st.active === "geBpm", JSON.stringify({input: st.input, active: st.active}));
  await page.key("Tab", "Tab", 9);
  await sleep(180);
  st = await state();
  check("BPM hors limites refusé : BPM reste 128, champ remis à 128, message clair, pas d'entrée en plus",
        st.bpm === 128 && st.input === "128" && st.history === 1 && st.playing === true &&
        String(st.msg || "").includes("hors limites"),
        JSON.stringify({bpm: st.bpm, input: st.input, history: st.history, playing: st.playing, msg: st.msg}));
  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 80});
  st = await state();
  check("arrêt de la lecture après la saisie BPM", st.playing === false, JSON.stringify({playing: st.playing}));

  console.log("\n== Placer le temps 1 : clic armé dans la vue d'ensemble, puis pendant la lecture ==");
  await reloadApp();
  await openTrack(tracks.wav44);
  st = await state();
  const initialGrid = st.snap;
  await page.click("#gePlace", {settle: 100});
  st = await state();
  check("« Placer le temps 1 » armé", st.armed === true, JSON.stringify({armed: st.armed}));
  await scrollEditorTop();
  ov = await page.rectOf("#geOvCv");
  await page.clickAt(ov.left + ov.width * 0.6, ov.cy);
  await sleep(160);
  st = await state();
  check("clic armé dans la vue d'ensemble : la grille reste intacte, le bouton reste armé, inizio fini",
        st.armed === true && st.bpm === initialGrid.bpm && st.inizio === initialGrid.inizio &&
        st.battito === initialGrid.battito && st.history === 0 && st.dirty === false &&
        Number.isFinite(st.inizio) && !String(st.msg || "").includes("NaN"),
        JSON.stringify({armed: st.armed, snap: st.snap, initialGrid, msg: st.msg, history: st.history}));

  await scrollTo("#geCv");
  const wave2 = await page.rectOf("#geCv");
  const expectedArmed = st.view.a + 0.35 * (st.view.b - st.view.a);
  await page.clickAt(wave2.left + wave2.width * 0.35, wave2.cy);
  await sleep(160);
  st = await state();
  near(st.inizio, expectedArmed, 0.02, "clic armé sur l'onde : le temps 1 est posé à l'endroit cliqué");
  check("clic armé sur l'onde : temps 1 = 1, bouton désarmé, une entrée d'historique",
        st.battito === 1 && st.armed === false && st.history === 1 && st.dirty === true,
        JSON.stringify({battito: st.battito, armed: st.armed, history: st.history, dirty: st.dirty}));
  await page.key("z", "KeyZ", 90, 2);
  await sleep(120);
  st = await state();
  check("Ctrl+Z annule la pose du temps 1",
        st.inizio === initialGrid.inizio && st.battito === initialGrid.battito && st.history === 0 && st.dirty === false,
        JSON.stringify({snap: st.snap, initialGrid, history: st.history, dirty: st.dirty}));

  await page.click("#gePlace", {settle: 100});
  st = await state();
  check("bouton armé de nouveau avant la lecture", st.armed === true && st.playing === false, JSON.stringify({armed: st.armed, playing: st.playing}));
  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 40});
  await waitPlaying();
  await sleep(150);
  await scrollTo("#geCv");
  const wave3 = await page.rectOf("#geCv");
  const px = wave3.left + wave3.width * 0.7, py = wave3.cy;
  await page.evalv(`(() => {
    window.__expectedPlace = null;
    window.addEventListener("pointerup", e => {
      const r = document.getElementById("geCv").getBoundingClientRect();
      window.__expectedPlace = GE.view.a + (e.clientX - r.left) / r.width * (GE.view.b - GE.view.a);
    }, {capture: true, once: true});
    return true;
  })()`);
  const playBefore = await state();
  await page.mouse("mousePressed", px, py, {button: "left", buttons: 1});
  await sleep(500);
  const playMid = await state();
  check("appui maintenu sans glisser pendant la lecture : la lecture continue et la vue défile",
        playMid.playing === true && playMid.view.a > playBefore.view.a + 0.25,
        JSON.stringify({playing: playMid.playing, a0: playBefore.view.a, a1: playMid.view.a}));
  await page.mouse("mouseReleased", px, py, {button: "left", buttons: 0});
  await sleep(200);
  const expectedRelease = await page.evalv(`window.__expectedPlace`);
  st = await state();
  near(st.inizio, expectedRelease, 0.01, "temps 1 posé exactement à l'instant affiché sous la souris au relâchement");
  check("temps 1 posé au relâchement : bouton désarmé, une entrée, lecture toujours en cours",
        st.armed === false && st.battito === 1 && st.history === 1 && st.dirty === true && st.playing === true &&
        String(st.msg || "").startsWith("Temps 1 placé à"),
        JSON.stringify({armed: st.armed, battito: st.battito, history: st.history, dirty: st.dirty,
                        playing: st.playing, msg: st.msg, inizio: st.inizio, expectedRelease}));
  await page.key("z", "KeyZ", 90, 2);
  await sleep(120);
  st = await state();
  check("Ctrl+Z restaure la grille d'origine après la pose pendant la lecture",
        st.inizio === initialGrid.inizio && st.battito === initialGrid.battito && st.history === 0 &&
        st.dirty === false && st.playing === true,
        JSON.stringify({snap: st.snap, initialGrid, history: st.history, dirty: st.dirty, playing: st.playing}));
  await scrollTo("#gePlay");
  await page.click("#gePlay", {settle: 80});
  st = await state();
  check("arrêt de la lecture après la pose du temps 1", st.playing === false, JSON.stringify({playing: st.playing}));
  await closeEditor();

  console.log("\n== Enregistrement sur la bibliothèque temporaire et fermeture ==");
  await openTrack(tracks.wav44);
  const audioHashBefore = sha256(tracks.wav44.path);
  await page.click('[data-ge="n"][data-d="0.01"]', {settle: 120});
  st = await state();
  check("modification +10 ms avant enregistrement", Math.abs(st.inizio - 0.01) < 1e-9 && st.history === 1 && st.dirty === true,
        JSON.stringify({inizio: st.inizio, history: st.history, dirty: st.dirty}));
  await page.click("#geSave", {settle: 100});
  await page.waitFor(`!document.querySelector("dialog.dlg-grid[open]")`, {timeoutMs: 5000, label: "fermeture après enregistrement"});
  await sleep(250);
  const savedLib = JSON.parse(fs.readFileSync(path.join(dataDir, "library.json"), "utf8"));
  const saved = savedLib.tracks.find(t => t.id === tracks.wav44.id);
  check("enregistrement : la grille est écrite dans library.json du dossier temporaire (150 BPM, +10 ms)",
        !!saved?.grid_manual && saved.grid_manual.bpm === 150 && Math.abs(saved.grid_manual.inizio - 0.01) <= 0.0001 &&
        saved.grid_manual.battito === 1 && saved.grid_manual.file === path.resolve(tracks.wav44.path).toLowerCase(),
        JSON.stringify(saved?.grid_manual));
  check("enregistrement : éditeur fermé et fichier audio temporaire non modifié (write_tags désactivé)",
        sha256(tracks.wav44.path) === audioHashBefore, "empreinte audio modifiée");

  console.log("\n== Formats générés : FLAC, WAV 48 kHz, MP3 si disponible ==");
  await openTrack(tracks.flac);
  st = await state();
  check("FLAC ouvert : son entier décodé, onde et vue d'ensemble, volumes 30 % / 75 % retrouvés",
        st.open === 1 && st.id === tracks.flac.id && st.buf && st.buf.sampleRate === 44100 && Math.abs(st.dur - 60) < 0.3 &&
        st.peaks > 0 && st.ovH >= 48 && st.soundVal === "30" && st.metroVal === "75" &&
        gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75) && st.nodesCtxMatch,
        JSON.stringify({id: st.id, dur: st.dur, sr: st.sr, peaks: st.peaks, ovH: st.ovH, vals: [st.soundVal, st.metroVal], gains: [st.soundGain, st.metGain]}));
  await closeEditor();

  await openTrack(tracks.wav48);
  st = await state();
  check("WAV 48 kHz ouvert : AudioContext recréé à 48 000 Hz, gains et volumes 30 % / 75 %",
        st.open === 1 && st.id === tracks.wav48.id && st.sr === 48000 && st.ctxRate === 48000 && st.nodesCtxMatch &&
        st.peaks > 0 && st.ovH >= 48 && st.soundVal === "30" && st.metroVal === "75" &&
        gainIs(st.soundGain, 0.3) && gainIs(st.metGain, 0.75),
        JSON.stringify({id: st.id, sr: st.sr, ctxRate: st.ctxRate, match: st.nodesCtxMatch, vals: [st.soundVal, st.metroVal], gains: [st.soundGain, st.metGain]}));
  const graph48 = await graphInfo();
  check("WAV 48 kHz : nouveaux gains connectés à la sortie du nouvel AudioContext",
        graph48.hasNodes && graph48.sameCtx && graph48.distinct && graph48.soundToDest && graph48.metToDest &&
        gainIs(graph48.soundGain ?? 0, 0.3) && gainIs(graph48.metGain ?? 0, 0.75),
        JSON.stringify(graph48));
  await closeEditor();

  if (tracks.mp3) {
    await openTrack(tracks.mp3);
    st = await state();
    check("MP3 ouvert : son entier décodé, onde et vue d'ensemble chargées",
          st.open === 1 && st.id === tracks.mp3.id && st.buf && Math.abs(st.dur - 60) < 0.6 && st.peaks > 0 && st.ovH >= 48,
          JSON.stringify({id: st.id, dur: st.dur, sr: st.sr, peaks: st.peaks, ovH: st.ovH, load: st.loadText}));
    await closeEditor();
  } else {
    console.log(`SKIP  MP3 non testé : ${harness.mp3Skipped || "encodeur indisponible"}`);
  }

  console.log("\n== Console et erreurs ==");
  await sleep(180);
  check("aucune erreur dans la console", page.consoleErrors.length === 0, JSON.stringify(page.consoleErrors.slice(0, 8)));
  check("aucune exception de page", page.pageErrors.length === 0, JSON.stringify(page.pageErrors.slice(0, 8)));
  check("dossier de travail temporaire utilisé (données de la bibliothèque enregistrées dedans, hors données réelles)",
        fs.existsSync(path.join(root, "data", "library.json")) && fs.existsSync(path.join(dataDir, "library.json")) &&
        path.resolve(dataDir).startsWith(path.resolve(os.tmpdir()) + path.sep) &&
        !path.resolve(dataDir).startsWith(path.resolve(process.env.APPDATA || "\\__absent__", "Wavhunt") + path.sep),
        root);
} catch (e) {
  fail++;
  console.log(`FAIL  ${e.message}`);
  if (!(e instanceof HarnessError) && e.exitCode !== 2 && e.stack) console.error(e.stack);
  exitCode = e.exitCode ?? 1;
} finally {
  if (harness) {
    try { await harness.close(); } catch (e) { console.error(`Nettoyage du harnais : ${e.message}`); exitCode = exitCode || 1; }
  }
  console.log(`\n${pass} PASS, ${fail} FAIL`);
  process.exitCode = exitCode || (fail ? 1 : 0);
}
