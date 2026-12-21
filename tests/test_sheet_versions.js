/* Fiche d'un son : section « Versions » (nom du mix modifiable, à nommer, Écouter, Principale, « Ce n'est pas une
   version… »), aperçus de perte (réglages des versions, fichiers/copies et tailles) et « Retirer de ma liste », sur
   une bibliothèque en mémoire.

    node tests/test_sheet_versions.js

Charge les vrais ui/js/core.js, ui/js/grid-model.js, ui/js/tracks.js et ui/js/drawer.js dans un contexte isolé (node:vm), avec une page
factice : chaque élément demandé par l'interface ($("#drawer")…) garde ce qu'on y écrit. La bibliothèque est celle que
renvoie l'API (/api/library). Les appels à l'API, la confirmation et le rechargement sont remplacés par des fonctions
qui notent ce qu'elles reçoivent : aucun fichier n'est lu ni écrit, aucun appel réseau. Sort avec un code non nul si
un test échoue. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const RESULTS = {PASS: 0, FAIL: 0};
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  RESULTS[ok ? "PASS" : "FAIL"]++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}` + (ok ? "" : `\n        obtenu  : ${JSON.stringify(got)}\n        attendu : ${JSON.stringify(want)}`));
}

/* ── page factice ─────────────────────────────────────── */
const ELS = new Map();
function el(sel) {
  if (!ELS.has(sel)) ELS.set(sel, {
    innerHTML: "", textContent: "", hidden: false, checked: false, value: "", title: "", placeholder: "", dataset: {},
    style: {setProperty() {}}, classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, addEventListener() {}, scrollIntoView() {},
    querySelector: s => el(`${sel} ${s}`), querySelectorAll: () => [],
    appendChild: d => { if (sel === "#toast") CALLS.toast.push(d.textContent); },  // toast() de core.js
  });
  return ELS.get(sel);
}
const CALLS = {api: [], confirm: [], act: 0, toast: []};
const ctx = vm.createContext({
  console, setTimeout: () => 0,
  document: {querySelector: el, querySelectorAll: () => [], addEventListener() {}, body: el("body"),
             createElement: () => ({textContent: "", className: "", remove() {}})},
  localStorage: {getItem: () => null, setItem() {}}, addEventListener() {}, HTMLImageElement: class {},
  audio: {paused: true}, PLAYING: null, SEL: null,       // player.js
  updateOrphBadge() {}, renderRb() {},                  // files.js, app.js : hors de ce banc
  CALLS, CONFIRM: true,
  confirm: msg => { CALLS.confirm.push(msg); return ctx.CONFIRM; },
  act: async (fn, okMsg) => { CALLS.act++; const r = await fn(); CALLS.ok = typeof okMsg === "function" ? okMsg(r) : okMsg; },  // app.js
  update() {}, setWanted() {}, showPassage() {}, playTrack() {},
});
for (const f of ["grid-model.js", "core.js", "tracks.js", "drawer.js"]) {
  const file = path.join(__dirname, "..", "ui", "js", f);
  vm.runInContext(fs.readFileSync(file, "utf8"), ctx, {filename: file});
}
const run = code => vm.runInContext(code, ctx);
ctx.REPLY = () => null;  // réponse préparée d'une route (sinon {ok: true}) ; elle lève une erreur : la route refuse
run(`api = async (p, body) => { CALLS.api.push([p, body]); return REPLY(p, body) || {ok: true}; };`);

/* ── bibliothèque renvoyée par l'API ──────────────────── */
const S_ = "D:/Sons/";
const wav = {ext: "wav", lossless: true, bits: 16, sample_rate: 44100, size: 31e6, lq: false};
const ver = (p, main, mix, state, guess, name, duration) => ({path: S_ + p, main, mix, state, guess, name, duration,
  mix_default: false, file: wav, key: null, grid: null, grid_error: null});
const FX = "HARDSOK - FOREVER X SAY MY NAME";
const forever = {id: 1, artist: "Restricted, HARDSOK", title: "FOREVER X SAY MY NAME", name: "HARDSOK - FOREVER X SAY MY NAME",
  status: "local", playlists: ["p1"], duration: 210, triage: false, ignored: false, removed: false, notes: "",
  local_path: S_ + `${FX} (RESTRICTED EDIT).wav`, file: wav, key: null, grid: null,
  alt_paths: [S_ + `${FX} (without predrop).wav`, S_ + `${FX} (2).wav`],
  versions: [ver(`${FX} (RESTRICTED EDIT).wav`, true, "RESTRICTED EDIT", "guessed", "RESTRICTED EDIT", "FOREVER X SAY MY NAME", 210),
             ver(`${FX} (without predrop).wav`, false, "No Predrop", "named", "without predrop", "FOREVER X SAY MY NAME (No Predrop)", 195),
             ver(`${FX} (2).wav`, false, null, "unnamed", null, "FOREVER X SAY MY NAME (2)", null)]};
const single = {...forever, id: 2, title: "No Sleep", name: "Vlace - No Sleep", local_path: S_ + "No Sleep.wav", alt_paths: [],
  versions: [ver("No Sleep.wav", true, "Original Mix", "guessed", "Original Mix", "No Sleep", 200)]};
const taken = {...forever, id: 3, title: "LOW", name: "KUKO - LOW", status: "none", local_path: null, file: null,
  missing_file: S_ + "KUKO - LOW.wav", alt_paths: [S_ + "KUKO - LOW (Extended Mix).wav"],
  versions: [ver("KUKO - LOW (Extended Mix).wav", false, "Extended Mix", "guessed", "Extended Mix", "LOW (Extended Mix)", 300)]};
const fugue = {...forever, id: 4, title: "Fugue 451", name: "Fugue 451", local_path: S_ + "Fugue 451.flac", alt_paths: [S_ + "Fugue 451 (VIP).flac"],
  versions: [{...ver("Fugue 451.flac", true, "Original Mix", "guessed", "Original Mix", "Fugue 451", 303), mix_default: true},
             ver("Fugue 451 (VIP).flac", false, "VIP", "guessed", "VIP", "Fugue 451 (VIP)", 223)]};
ctx.__lib = {tracks: [forever, single, taken, fugue], playlists: [{slug: "p1", title: "Hardstyle", url: "", track_ids: [1, 2, 3]}],
  likes: null, config: {key_notation: "camelot", export_grid: true}, keys: {enabled: true}, last_sync: null, xml_path: "", orphans: [],
  mix_max: 64};  // longueur d'un nom de mix gardée par le serveur (versions.MIX_MAX)
run("LIB = __lib; BYID = new Map(LIB.tracks.map(t => [t.id, t]));");

/* ── lecture du HTML de la fiche ──────────────────────── */
const unesc = s => s == null ? s : s.replace(/&(amp|lt|gt|quot|#39);/g, (_, e) => ({amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'"})[e]);
const txt = h => unesc((h || "").replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();
const attr = (h, name) => unesc((h.match(new RegExp(`${name}="([^"]*)"`)) || [])[1]);
function sheet(id, p) {
  run(`renderDrawer(${id}${p === undefined ? "" : ", " + JSON.stringify(p)})`);
  return el("#drawer").innerHTML;
}
/* section « Versions » de la fiche : une entrée par version (sa ligne) */
function versionsOf(h) {
  const sec = (h.match(/<section class="d-sec ver-sec">([\s\S]*?)<\/section>/) || [])[1];
  if (sec === undefined) return null;
  return sec.split('<div class="ver-row').slice(1).map(r => ({
    sel: /^ sel"/.test(r),
    mix: attr((r.match(/<input [^>]*class="mix-in"[^>]*>/) || [""])[0], "value"),
    placeholder: attr((r.match(/<input [^>]*class="mix-in"[^>]*>/) || [""])[0], "placeholder"),
    maxlength: attr((r.match(/<input [^>]*class="mix-in"[^>]*>/) || [""])[0], "maxlength"),
    input: [attr(r, "data-mix-id"), attr(r, "data-mix-path")],
    unnamed: /class="tag unnamed"/.test(r),
    sub: txt((r.match(/<div class="sub">([\s\S]*?)<\/div>/) || [])[1]),
    play: [attr(r, "data-play"), attr((r.match(/data-play="[^"]*" data-path="[^"]*"/) || [""])[0], "data-path")],
    main: (r.match(/data-alt-main="([^"]*)"/) || [])[1] ? "bouton" : /class="tag">principale</.test(r) ? "principale" : null,
    notVersion: unesc((r.match(/data-alt-remove="([^"]*)"/) || [])[1]) || null,
    labels: [...r.matchAll(/<button class="btn sm"[^>]*>([\s\S]*?)<\/button>/g)].map(m => txt(m[1])),
  }));
}

/* ── section « Versions » ─────────────────────────────── */
let h = sheet(1);
const V = versionsOf(h);
check("la section « Versions » remplace « Autres versions en local »",
  [V !== null, /Autres versions en local/.test(h), txt((h.match(/<section class="d-sec ver-sec"><h3>([\s\S]*?)<\/h3>/) || [])[1])],
  [true, false, "Versions 3"]);
check("une ligne par version, la principale d'abord, avec son nom de mix modifiable (vide : à nommer)",
  V.map(v => v.mix), ["RESTRICTED EDIT", "No Predrop", ""]);
check("le badge « à nommer » seulement sur la version dont le mix n'a pas pu être deviné", V.map(v => v.unnamed), [false, false, true]);
check("le champ montre la devinette en filigrane (ce que remet un nom vide)", V.map(v => v.placeholder),
  ["RESTRICTED EDIT", "without predrop", "Nom du mix"]);
check("chaque champ sait quelle version il nomme", V.map(v => v.input), forever.versions.map(v => ["1", v.path]));
check("le champ s'arrête à la longueur que le serveur garde (LIB.mix_max)", V.map(v => v.maxlength), ["64", "64", "64"]);
check("chaque ligne montre le nom affiché et la durée de sa version (inconnue : —)", V.map(v => v.sub),
  ["FOREVER X SAY MY NAME · 3:30 · WAV 16/44.1", "FOREVER X SAY MY NAME (No Predrop) · 3:15 · WAV 16/44.1",
   "FOREVER X SAY MY NAME (2) · — · WAV 16/44.1"]);
check("Écouter joue cette version", V.map(v => v.play), forever.versions.map(v => ["1", v.path]));
check("Principale : un bouton sur les autres versions, une étiquette sur la principale", V.map(v => v.main),
  ["principale", "bouton", "bouton"]);
check("« Ce n'est pas une version… » sur chaque autre version, pas sur la principale",
  [V.map(v => v.notVersion), V.map(v => v.labels)],
  [[null, forever.versions[1].path, forever.versions[2].path],
   [[], ["Principale", "Ce n'est pas une version…"], ["Principale", "Ce n'est pas une version…"]]]);
check("plus de bouton « Retirer » ailleurs dans la fiche", /data-alt-remove/.test(h.replace(/<section class="d-sec ver-sec">[\s\S]*?<\/section>/, "")), false);
check("fiche ouverte sur une version : sa ligne est marquée", versionsOf(sheet(1, forever.versions[1].path)).map(v => v.sel),
  [false, true, false]);
check("un son à une seule version : pas de section « Versions »", versionsOf(sheet(2)), null);
const T = versionsOf(sheet(3));
check("un son dont le fichier principal a été pris : ses autres versions, chacune avec Principale",
  T && T.map(v => [v.mix, v.main, !!v.notVersion]), [["Extended Mix", "bouton", true]]);

const F = versionsOf(sheet(4));
check("l'« Original Mix » par défaut de la principale (absent du nom de son fichier) reste en filigrane, pas saisi",
  F.map(v => [v.mix, v.placeholder]), [["", "Original Mix"], ["VIP", "VIP"]]);

/* ── actions : nom du mix, « Ce n'est pas une version… » ─ */
(async () => {
  await run(`saveMix(1, ${JSON.stringify(forever.versions[1].path)}, "  No Predrop VIP ")`);
  check("nom du mix modifié : enregistré pour cette version (le serveur le nettoie)", CALLS.api.at(-1),
    ["/api/version-mix", {id: 1, path: forever.versions[1].path, mix: "  No Predrop VIP "}]);
  const n = CALLS.api.length;
  await run(`saveMix(1, ${JSON.stringify(forever.versions[1].path)}, "No Predrop")`);
  check("nom inchangé : rien n'est envoyé", CALLS.api.length, n);
  await run(`saveMix(4, ${JSON.stringify(fugue.versions[0].path)}, "")`);
  check("champ de l'« Original Mix » par défaut laissé vide : rien n'est envoyé", CALLS.api.length, n);
  await run(`saveMix(1, ${JSON.stringify(forever.versions[1].path)}, " No  Predrop ")`);
  check("le client ne nettoie pas le nom : il l'envoie tel quel, le serveur le nettoie (et ne change rien si c'est le même)",
    CALLS.api.slice(n), [["/api/version-mix", {id: 1, path: forever.versions[1].path, mix: " No  Predrop "}]]);
  CALLS.api.length = n;
  const p2 = forever.versions[2].path, copy = "D:/Sons AIFF/HARDSOK - FOREVER X SAY MY NAME (2).aiff";
  const preview = {preview: true, path: p2, name: "FOREVER X SAY MY NAME (Copie)", title: "FOREVER X SAY MY NAME", mix: "Copie", copy};
  ctx.REPLY = (p, body) => p === "/api/not-version" && body.preview !== false ? preview : null;
  ctx.CONFIRM = false;
  await run(`notVersion(1, ${JSON.stringify(p2)})`);
  check("« Ce n'est pas une version… » : l'aperçu du serveur d'abord (par défaut, il ne touche à rien)",
    CALLS.api.slice(n), [["/api/not-version", {id: 1, path: p2}]]);
  check("« Ce n'est pas une version… » annulé : rien d'autre n'est envoyé", CALLS.api.length, n + 1);
  let msg = CALLS.confirm.at(-1) || "";
  check("la confirmation dit ce qui se passe : Fichiers non liés, fichier conservé, plus rattaché par la synchro",
    ["Fichiers non liés", "ni déplacé ni supprimé", "ne le rattachera plus", "« FOREVER X SAY MY NAME (Copie) »"].map(w => msg.includes(w)),
    [true, true, true, true]);
  check("la confirmation dit ce qui est perdu : le nom de mix saisi, le lien avec la copie AIFF (la copie reste)",
    ["« Copie »", "HARDSOK - FOREVER X SAY MY NAME (2).aiff", "la copie reste"].map(w => msg.includes(w)), [true, true, true]);
  check("la confirmation dit que c'est définitif : il faudra lier le fichier de nouveau",
    ["définitif", "lier ce fichier de nouveau"].map(w => msg.includes(w)), [true, true]);
  ctx.CONFIRM = true;
  await run(`notVersion(1, ${JSON.stringify(p2)})`);
  check("« Ce n'est pas une version… » confirmé : l'action, que le serveur recalcule", CALLS.api.at(-1),
    ["/api/not-version", {id: 1, path: p2, preview: false}]);
  preview.mix = preview.copy = null;
  await run(`notVersion(1, ${JSON.stringify(p2)})`);
  msg = CALLS.confirm.at(-1) || "";
  check("rien de saisi ni de copié : la confirmation n'annonce pas de perte", [/nom de mix saisi/.test(msg), /AIFF/.test(msg)],
    [false, false]);
  preview.grid = {bpm: 128, inizio: 0.125, battito: 2};
  preview.key = "7A";
  ctx.CONFIRM = false;
  await run(`notVersion(1, ${JSON.stringify(p2)})`);
  msg = CALLS.confirm.at(-1) || "";
  check("la confirmation dit ce qui est perdu : la grille calée à la main, la tonalité corrigée",
    [/grille calée à la main \(128 BPM, premier temps à 125 ms\)/, /tonalité corrigée \(7A\)/].map(w => w.test(msg)), [true, true]);
  check("la confirmation dit ce qu'il faudra refaire : la grille et la tonalité",
    /et recaler sa grille, refaire sa tonalité\./.test(msg), true);
  ctx.CONFIRM = true;
  preview.grid = preview.key = null;
  ctx.REPLY = () => { throw new Error("Ce fichier n'est pas une autre version de ce son"); };
  const c = CALLS.confirm.length, m = CALLS.api.length;
  await run(`notVersion(1, ${JSON.stringify(p2)})`);
  check("aperçu refusé par le serveur : son message, pas de confirmation, pas d'action",
    [CALLS.toast.at(-1), CALLS.confirm.length - c, CALLS.api.length - m], ["Ce fichier n'est pas une autre version de ce son", 0, 1]);

  /* « Retirer de ma liste » : l'aperçu dit les réglages des versions perdus et les fichiers/cover/copies conservés avec leur taille */
  const hsc = {id: 9, name: "Zed & Co - New"};
  const rmPreview = {preview: true, name: "Zed & Co - New",
    lost: {artist: "Zed & Co", title: "New", notes: "note perdue", key: "7A", grid: {bpm: 137, inizio: 0.1, battito: 2},
      versions: [{name: "New (Club Mix)", mix: "Club Mix", grid: {bpm: 142}, key: "8B"}]},
    remain: {files: [{name: "Zed - Old.wav", exists: true, size: 1048576},
                     {name: "Zed - Old (Extended Mix).wav", exists: false, size: 0}],
      cover: {name: "Zed & Co - New (2).png", exists: true, size: 2097152},
      copies: [{name: "Zed - Old (Extended Mix).aiff", exists: true, size: 3145728}]}};
  ctx.REPLY = (p, body) => p === "/api/hors-sc-remove" && body.preview !== false ? rmPreview : null;
  ctx.CONFIRM = false;
  const nApi = CALLS.api.length;
  await run(`removeHorsSc(${JSON.stringify(hsc)})`);
  msg = CALLS.confirm.at(-1) || "";
  check("Retirer de ma liste : la confirmation montre la grille et la tonalité de la principale perdues",
    [/Grille calée à la main de la principale : 137 BPM/.test(msg), /Tonalité corrigée de la principale : 7A/.test(msg)],
    [true, true]);
  check("Retirer de ma liste : elle montre les réglages de chaque autre version perdus",
    [/New \(Club Mix\) : nom de mix saisi « Club Mix », grille calée à la main 142 BPM, tonalité corrigée 8B/.test(msg)], [true]);
  check("Retirer de ma liste : elle montre les fichiers restants avec leur taille, le fichier introuvable et les copies AIFF",
    [/Zed - Old\.wav \(1\.0 Mo\)/.test(msg), /Zed - Old \(Extended Mix\)\.wav \(introuvable sur le disque\)/.test(msg),
     /Zed & Co - New \(2\)\.png \(2\.0 Mo\)/.test(msg), /Zed - Old \(Extended Mix\)\.aiff \(3\.0 Mo\)/.test(msg)],
    [true, true, true, true]);
  check("Retirer de ma liste annulé : l'action n'est pas envoyée", CALLS.api.length, nApi + 1);
  ctx.CONFIRM = true;
  await run(`removeHorsSc(${JSON.stringify(hsc)})`);
  check("Retirer de ma liste confirmé : l'action réelle est envoyée",
    CALLS.api.at(-1), ["/api/hors-sc-remove", {id: 9, preview: false}]);
  console.log(`\n${RESULTS.PASS} PASS, ${RESULTS.FAIL} FAIL`);
  process.exit(RESULTS.FAIL ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
