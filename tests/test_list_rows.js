/* Liste des sons : une ligne par version, recherche, tri et compteurs, sur une bibliothèque en mémoire.

    node tests/test_list_rows.js

Charge les vrais ui/js/core.js et ui/js/tracks.js dans un contexte isolé (node:vm), avec une page factice : chaque
élément demandé par l'interface ($("#rows")…) garde ce qu'on y écrit. La bibliothèque est celle que renvoie l'API
(/api/library, une entrée par son avec ses versions). Aucun fichier n'est lu ni écrit, aucun appel réseau. Lit le
HTML des lignes et les compteurs affichés, et sort avec un code non nul si un test échoue. */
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
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, addEventListener() {},
    querySelector: s => el(`${sel} ${s}`), querySelectorAll: () => [],
  });
  return ELS.get(sel);
}
const ctx = vm.createContext({
  console, document: {querySelector: el, querySelectorAll: () => [], addEventListener() {}, body: el("body")},
  localStorage: {getItem: () => null, setItem() {}}, addEventListener() {}, HTMLImageElement: class {},
  audio: {paused: true}, PLAYING: null,                 // player.js
  updateOrphBadge() {}, renderRb() {},                  // files.js, app.js : hors de ce banc
});
for (const f of ["core.js", "tracks.js"]) {
  const file = path.join(__dirname, "..", "ui", "js", f);
  vm.runInContext(fs.readFileSync(file, "utf8"), ctx, {filename: file});
}
const run = code => vm.runInContext(code, ctx);

/* ── bibliothèque renvoyée par l'API ──────────────────── */
const S_ = "D:/Sons/";
const wav = (bits, khz, size) => ({ext: "wav", lossless: true, bits, sample_rate: khz * 1000, size, lq: false});
const ver = (p, main, mix, name, duration, file, key, bpm, extra = {}) => ({
  path: S_ + p, main, mix, state: mix ? "guessed" : "unnamed", name, mix_default: false, duration, file,
  key: key ? {camelot: key, src: main ? "manual" : "rekordbox"} : null,
  grid: bpm ? {bpm, inizio: 0.1, battito: 1, sure: true, src: "rekordbox"} : null, grid_error: null, ...extra});
const DEF = {mix_default: true};  // « Original Mix » par défaut de la principale : absent du nom de son fichier
function son(id, artist, title, status, versions, extra = {}) {
  const main = versions[0];
  return {id, artist, title, name: `${artist} - ${title}`, status, playlists: ["p1"], genre: "Hardstyle",
    created_at: "2026-11-0" + id + "T10:00:00Z", duration: 210, triage: false, ignored: false, removed: false,
    local_path: main ? main.path : null, alt_paths: versions.slice(1).map(v => v.path), file: main ? main.file : null,
    key: main ? main.key : null, grid: main ? main.grid : null, versions, ...extra};
}
const homicide = son(1, "beebo & Fyloh", "HOMICIDE", "local", [
  ver("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", true, "DJ Cut Mix", "HOMICIDE", 180, wav(16, 44.1, 31e6), "5A", 140),
  ver("beebo & Fyloh - HOMICIDE (Extended Mix).wav", false, "Extended Mix", "HOMICIDE (Extended Mix)", 300, wav(24, 48, 86e6), "8A", 150)]);
const alpha = son(2, "Nik Sitz", "Alpha", "local", [
  ver("Nik Sitz - Alpha.wav", true, "Original Mix", "Alpha", 240, wav(16, 44.1, 42e6), "1A", 150, DEF),
  ver("Nik Sitz - Alpha (Zed Mix).wav", false, "Zed Mix", "Alpha (Zed Mix)", 260, wav(16, 44.1, 46e6), "2A", 152)]);
const vip = son(3, "Nik Sitz", "Alpha (VIP)", "local", [
  ver("Nik Sitz - Alpha (VIP).wav", true, "Original Mix", "Alpha (VIP)", 250, wav(16, 44.1, 44e6), "3A", 155, DEF)]);
const rave = son(4, "KUKO", "RAVE ALARM", "buy", [], {acquire_url: "https://kuko.bandcamp.com/track/rave-alarm"});
const tunnel = son(5, "Restricted, Nik Sitz", "Tunnel Vision", "local", [
  ver("Restricted, Nik Sitz - Tunnel Vision (Extended Mix).wav", true, "Extended Mix", "Tunnel Vision", 277, wav(16, 44.1, 49e6), "9A", 160)]);
ctx.__lib = {tracks: [homicide, alpha, vip, rave, tunnel], playlists: [{slug: "p1", title: "Hardstyle", url: "", track_ids: [1, 2, 3, 4, 5]}],
  likes: null, config: {key_notation: "camelot"}, keys: {enabled: true}, last_sync: null, xml_path: "", orphans: []};
run("LIB = __lib; BYID = new Map(LIB.tracks.map(t => [t.id, t]));");

/* ── lecture du HTML affiché ──────────────────────────── */
const unesc = s => s == null ? s : s.replace(/&(amp|lt|gt|quot|#39);/g, (_, e) => ({amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'"})[e]);
const txt = h => unesc((h || "").replace(/<[^>]+>/g, "")).replace(/\s+/g, " ").trim();
const td = (h, cls) => (h.match(new RegExp(`<td class="${cls}">([\\s\\S]*?)</td>`)) || [])[1];
function rows() {
  return el("#rows").innerHTML.split("<tr ").slice(1).map(h => ({
    id: +(h.match(/data-id="(\d+)"/) || [])[1], path: unesc((h.match(/^[^>]*data-path="([^"]*)"/) || [])[1]),
    cls: (h.match(/^class="([^"]*)"/) || [])[1].split(/\s+/).filter(Boolean),
    name: txt((h.match(/<div class="tt">([\s\S]*?)<\/div>/) || [])[1]), artist: txt((h.match(/<div class="ta">([\s\S]*?)<\/div>/) || [])[1]),
    play: (h.match(/data-play="(\d+)" data-path="([^"]*)"/) || []).slice(1).map(unesc),
    pl: txt(td(h, "c-pl")), status: txt((h.match(/<td><span class="st[\s\S]*?<\/td>/) || [])[0]), dur: txt(td(h, "num c-dur")),
    key: txt(td(h, "c-key")), bpm: txt(td(h, "c-bpm")), genre: txt(td(h, "c-genre ta")), file: txt(td(h, "c-file")),
    date: txt(td(h, "num c-date")), cover: (h.match(/<img class="cover"[^>]*src="([^"]*)"/) || [])[1]}));
}
const names = () => rows().map(r => r.name);
const chip = k => +((el("#statusChips").innerHTML.match(new RegExp(`data-status="${k}"[^>]*>[\\s\\S]*?<b>(\\d+)</b>`)) || [])[1] || 0);
function show(state) {
  run(`Object.assign(S, ${JSON.stringify({q: "", statuses: [], sort: {key: "status", dir: 1}, ...state})}); renderTracksHead(); renderRows();`);
}

/* ── une ligne par version ────────────────────────────── */
show({});
const H = rows().filter(r => r.id === 1);
check("HOMICIDE : une ligne par version, la principale d'abord, avec leur nom affiché",
  H.map(r => r.name), ["HOMICIDE", "HOMICIDE (Extended Mix)"]);
check("chaque ligne est identifiée par l'id du son et le fichier de sa version",
  H.map(r => [r.id, r.path]), [[1, homicide.versions[0].path], [1, homicide.versions[1].path]]);
check("un son à une version, ou sans fichier : une seule ligne, à son nom",
  [3, 4].map(id => rows().filter(r => r.id === id).map(r => r.name)), [["Alpha (VIP)"], ["RAVE ALARM"]]);
check("chaque ligne montre la durée, la tonalité, le BPM et le fichier de sa version",
  H.map(r => [r.dur, r.key, r.bpm, r.file]), [["3:00", "5A", "140", "WAV 16/44.1"], ["5:00", "8A", "150", "WAV 24/48"]]);
check("cover, artiste, playlists, statut, genre et date : ceux du son, sur chaque ligne",
  H.map(r => [r.cover, r.artist, r.pl, r.status, r.genre, r.date]).every(x => JSON.stringify(x) === JSON.stringify(
    [H[0].cover, "beebo & Fyloh", "Hardstyle", "En local", "Hardstyle", H[0].date])), true);
check("le badge « +N versions » a disparu", rows().filter(r => /version/i.test(r.pl)).length, 0);
check("le bouton de lecture de chaque ligne joue sa version", H.map(r => r.play),
  homicide.versions.map(v => ["1", v.path]));
check("un son sans fichier n'a pas de bouton de lecture", rows().find(r => r.id === 4).play, []);

/* ── compteurs : les sons, pas les lignes ─────────────── */
check("total en bas de liste : 5 sons pour 7 lignes", [rows().length, el("#count").textContent], [7, "5 sons"]);
check("puces de statut : un par son", [chip("local"), chip("buy")], [4, 1]);
run("renderSide();");
check("barre latérale : un par son", ["#mLocal", "#mTotal", "#nAll"].map(s => String(el(s).textContent)), ["4", "5", "5"]);

/* ── fichier principal disparu : ses autres versions gardent leur ligne, jusqu'à la synchro ── */
rave.versions = [ver("KUKO - RAVE ALARM (Extended Mix).wav", false, "Extended Mix", "RAVE ALARM (Extended Mix)", 330, wav(16, 44.1, 58e6), "4A", 150),
  ver("KUKO - RAVE ALARM (Radio Edit).wav", false, "Radio Edit", "RAVE ALARM (Radio Edit)", 170, wav(16, 44.1, 30e6))];
Object.assign(rave, {alt_paths: rave.versions.map(v => v.path), missing_file: S_ + "KUKO - RAVE ALARM.wav"});
show({q: "rave"});
check("fichier principal disparu : la ligne du son, sans fichier, puis celles de ses autres versions, qui se jouent",
  rows().map(r => [r.name, r.play.length > 0, r.dur, r.key, r.bpm]),
  [["RAVE ALARM", false, "3:30", "", ""], ["RAVE ALARM (Extended Mix)", true, "5:30", "4A", "150"],
   ["RAVE ALARM (Radio Edit)", true, "2:50", "…", "…"]]);  // Radio Edit : analyse en attente
check("fichier principal disparu : compté pour un son", [el("#count").textContent, chip("buy")], ["1 son", 1]);
check("« Copier les manquants » : une fois chaque son", run("missingTracks().map(t => t.title)"), ["RAVE ALARM"]);
Object.assign(rave, {versions: [], alt_paths: []});
delete rave.missing_file;

/* ── recherche : nom affiché et artiste ───────────────── */
show({q: "extended"});
check("« extended » trouve les Extended Mix (autre version, ou version principale)", names(),
  ["HOMICIDE (Extended Mix)", "Tunnel Vision"]);
check("« extended » : compteurs sur les sons trouvés", [el("#count").textContent, chip("local")], ["2 sons", 2]);
show({q: "homicide"});
check("« homicide » montre toutes les versions de HOMICIDE, comptées pour un son",
  [names(), el("#count").textContent], [["HOMICIDE", "HOMICIDE (Extended Mix)"], "1 son"]);
show({q: "original"});
check("« original » : l'Original Mix par défaut, absent du nom du fichier, n'est pas cherché", names(), []);
show({q: "mix"});
check("« mix » : seulement les mix lus dans les noms de fichiers", names(),
  ["Alpha (Zed Mix)", "HOMICIDE", "HOMICIDE (Extended Mix)", "Tunnel Vision"]);
show({q: "fyloh extended"});
check("nom affiché et artiste ensemble", names(), ["HOMICIDE (Extended Mix)"]);
show({statuses: ["buy"]});
check("filtre par statut : par son", names(), ["RAVE ALARM"]);

/* ── tri des lignes ───────────────────────────────────── */
show({sort: {key: "status", dir: 1}});
check("à égalité (même statut) : les versions d'un son restent ensemble, la principale d'abord", names(),
  ["Alpha", "Alpha (Zed Mix)", "Alpha (VIP)", "HOMICIDE", "HOMICIDE (Extended Mix)", "Tunnel Vision", "RAVE ALARM"]);
show({sort: {key: "status", dir: -1}});
check("à égalité, tri inversé : toujours ensemble, la principale d'abord", names(),
  ["RAVE ALARM", "Alpha", "Alpha (Zed Mix)", "Alpha (VIP)", "HOMICIDE", "HOMICIDE (Extended Mix)", "Tunnel Vision"]);
show({sort: {key: "duration", dir: 1}});
check("le tri s'applique aux lignes : chaque version à sa durée", names(),
  ["HOMICIDE", "RAVE ALARM", "Alpha", "Alpha (VIP)", "Alpha (Zed Mix)", "Tunnel Vision", "HOMICIDE (Extended Mix)"]);
alpha.versions.forEach(v => { v.was = v.duration; v.duration = null; });  // fichiers qui ne donnent pas leur durée
show({sort: {key: "duration", dir: 1}, q: "alpha"});
check("durée inconnue : celle de SoundCloud pour la principale seulement, « — » (et inconnue au tri) pour une autre version",
  rows().map(r => [r.name, r.dur]), [["Alpha (Zed Mix)", "—"], ["Alpha", "3:30"], ["Alpha (VIP)", "4:10"]]);
alpha.versions.forEach(v => { v.duration = v.was; delete v.was; });
show({sort: {key: "bpm", dir: 1}, q: "alpha"});
check("tri par BPM : celui de chaque version", names(), ["Alpha", "Alpha (Zed Mix)", "Alpha (VIP)"]);
show({sort: {key: "title", dir: 1}});
check("tri par titre : le nom affiché de chaque ligne", names(),
  ["Alpha", "Alpha (VIP)", "Alpha (Zed Mix)", "HOMICIDE", "HOMICIDE (Extended Mix)", "RAVE ALARM", "Tunnel Vision"]);

/* ── version ouverte dans la fiche, version en lecture ── */
run(`OPEN = 1; OPEN_V = ${JSON.stringify(homicide.versions[1].path)}; PLAYING = {id: 1, path: ${JSON.stringify(homicide.versions[1].path)}};`);
show({});
check("fiche ouverte sur l'Extended Mix : seule sa ligne est sélectionnée",
  rows().filter(r => r.cls.includes("sel")).map(r => r.name), ["HOMICIDE (Extended Mix)"]);
check("Extended Mix en lecture : seule sa ligne est marquée",
  rows().filter(r => r.cls.includes("playing")).map(r => r.name), ["HOMICIDE (Extended Mix)"]);

console.log(`\n${RESULTS.PASS} PASS, ${RESULTS.FAIL} FAIL`);
process.exit(RESULTS.FAIL ? 1 : 0);
