/* Liste des sons : une ligne par version, recherche, tri et compteurs, sur une bibliothèque en mémoire ; et ce que la
fiche (drawer.js), l'écran Doublons (dups.js), Fichiers non liés (files.js) et la liaison à SoundCloud (sc-find.js)
montrent ou annoncent des sons hors SoundCloud et des réglages de version perdus.

    node tests/test_list_rows.js

Charge les vrais ui/js/core.js, grid-model.js, tracks.js, drawer.js, dups.js, files.js et sc-find.js dans un contexte
isolé (node:vm), avec une page factice : chaque élément demandé par l'interface ($("#rows")…) garde ce qu'on y écrit.
La bibliothèque est celle que renvoie l'API (/api/library, une entrée par son avec ses versions). Aucun fichier n'est
lu ni écrit, aucun appel réseau. Lit le HTML des lignes, les compteurs affichés, les confirmations et les toasts, et
sort avec un code non nul si un test échoue. */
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
const CALLS = {api: [], confirm: [], toast: [], toastErr: [], act: 0};
function elem(tag = "div") {
  return {
    tagName: String(tag).toUpperCase(), innerHTML: "", textContent: "", hidden: false, checked: false, value: "", title: "",
    placeholder: "", disabled: false, dataset: {}, children: [], style: {},
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, addEventListener() {}, removeEventListener() {},
    appendChild(c) { this.children.push(c); return c; }, remove() {},
    querySelector: () => null, querySelectorAll: () => [], contains: () => false,
    closest: () => null, matches: () => false, focus() {}, blur() {}, scrollIntoView() {}, dispatchEvent() { return true; },
    showModal() {}, close() {}, select() {},
    getBoundingClientRect: () => ({left: 0, top: 0, bottom: 0, width: 0, height: 0, right: 0}),
  };
}
const ELS = new Map();
function el(sel) {
  if (!ELS.has(sel)) ELS.set(sel, {
    innerHTML: "", textContent: "", hidden: false, checked: false, value: "", title: "", placeholder: "", dataset: {},
    style: {setProperty() {}}, classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, addEventListener() {},
    querySelector: s => el(`${sel} ${s}`), querySelectorAll: () => [],
    appendChild: d => { if (sel === "#toast") { CALLS.toast.push(d.textContent); CALLS.toastErr.push(d.className); } },
  });
  return ELS.get(sel);
}
const ctx = vm.createContext({
  console, URL, setTimeout: () => 0, clearTimeout: () => 0, innerWidth: 1200, innerHeight: 800, MouseEvent: class {},
  document: {querySelector: el, querySelectorAll: () => [], addEventListener() {}, body: el("body"),
             createElement: tag => elem(tag), contains: () => false, hidden: false, activeElement: null},
  localStorage: {getItem: () => null, setItem() {}}, addEventListener() {}, HTMLImageElement: class {},
  audio: {paused: true}, PLAYING: null, SEL: null,      // player.js
  CALLS, CONFIRM: true,
  confirm: msg => { CALLS.confirm.push(msg); return ctx.CONFIRM; },
  act: async (fn, okMsg) => { CALLS.act++; const r = await fn(); CALLS.ok = typeof okMsg === "function" ? okMsg(r) : okMsg; },
  load: async () => {},
  updateOrphBadge() {}, renderRb() {},                  // files.js, app.js : hors de ce banc
});
for (const f of ["grid-model.js", "core.js", "tracks.js", "drawer.js", "dups.js", "files.js", "sc-find.js"]) {
  const file = path.join(__dirname, "..", "ui", "js", f);
  vm.runInContext(fs.readFileSync(file, "utf8"), ctx, {filename: file});
}
const run = code => vm.runInContext(code, ctx);
ctx.REPLY = () => null;
run(`REPLY = () => null; api = async (p, body) => { CALLS.api.push([p, body]); return REPLY(p, body) || {ok: true}; };`);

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
  return {id, artist, title, name: `${artist} - ${title}`, status, playlists: ["p1"], genre: "Hardstyle", url: `https://soundcloud.com/x/${id}`,
    page_url: `https://soundcloud.com/x/${id}`,  // la page du son, donnée par l'API (library.page_url)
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
    id: +(h.match(/data-id="(-?\d+)"/) || [])[1], path: unesc((h.match(/^[^>]*data-path="([^"]*)"/) || [])[1]),
    cls: (h.match(/^class="([^"]*)"/) || [])[1].split(/\s+/).filter(Boolean),
    name: txt((h.match(/<div class="tt">([\s\S]*?)<\/div>/) || [])[1]), artist: txt((h.match(/<div class="ta">([\s\S]*?)<\/div>/) || [])[1]),
    play: (h.match(/data-play="(\d+)" data-path="([^"]*)"/) || []).slice(1).map(unesc),
    pl: txt(td(h, "c-pl")), status: txt((h.match(/<td><span class="st[\s\S]*?<\/td>/) || [])[0]), dur: txt(td(h, "num c-dur")),
    key: txt(td(h, "c-key")), bpm: txt(td(h, "c-bpm")), genre: txt(td(h, "c-genre ta")), file: txt(td(h, "c-file")),
    date: txt(td(h, "num c-date")), cover: (h.match(/<img class="cover"[^>]*src="([^"]*)"/) || [])[1],
    link: (h.match(/<td class="row-act">[\s\S]*?<\/td>/) || [""])[0].match(/href="([^"]*)"[^>]*aria-label="([^"]*)"/)?.slice(1).map(unesc) || null}));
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
check("sans son hors SoundCloud : pas d'entrée « Hors SoundCloud » dans la barre latérale", el("[data-nav='__hsc']").hidden, true);
check("un son SoundCloud : « Ouvrir sur SoundCloud » mène à sa page", rows().find(r => r.id === 3).link, [vip.page_url, "Ouvrir sur SoundCloud"]);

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

/* ── sons hors SoundCloud ─────────────────────────────── */
const BANDCAMP = "https://abelardo.bandcamp.com/track/y-que-fue";
const yque = son(-1, "Abelardo", "Y Que Fue", "local", [
  ver("Abelardo - Y Que Fue.wav", true, null, "Y Que Fue", 200, wav(16, 44.1, 35e6), "4A", 150)],
  {hors_sc: true, playlists: [], url: null, page_url: BANDCAMP, source_url: BANDCAMP, created_at: null, duration: null, release_date: "2021"});
const nuit = son(-2, "Rêverie", "Nuit Blanche", "local", [
  ver("Rêverie - Nuit Blanche.wav", true, null, "Nuit Blanche", 190, wav(16, 44.1, 33e6), "6A", 148)],
  {hors_sc: true, playlists: [], url: null, page_url: null, created_at: null, duration: null});
run(`OPEN = null; OPEN_V = null; PLAYING = null; LIB.tracks.push(...${JSON.stringify([yque, nuit])}); BYID = new Map(LIB.tracks.map(t => [t.id, t]));`);
show({});
const hs = id => rows().find(r => r.id === id);
check("liste : tag « hors SoundCloud », jamais « retiré »", [hs(-1).pl, hs(-2).pl], ["hors SoundCloud", "hors SoundCloud"]);
check("« Ouvrir sur SoundCloud » remplacé par le lien d'origine, ou rien s'il n'en a pas",
  [hs(-1).link, hs(-2).link], [[BANDCAMP, "Ouvrir la page d'origine (abelardo.bandcamp.com)"], null]);
check("sa durée est celle de son fichier (pas de durée SoundCloud)", hs(-1).dur, "3:20");
run("renderSide();");
check("barre latérale : entrée « Hors SoundCloud » avec ses sons en local / total, comptés dans ta liste",
  [el("[data-nav='__hsc']").hidden, String(el("#nHorsSc").textContent), String(el("#mTotal").textContent), String(el("#nAll").textContent)],
  [false, "2/2", "7", "7"]);
show({playlist: "__hsc"});
check("entrée « Hors SoundCloud » : seulement ces sons, avec son titre", [names(), el("#viewTitle").textContent],
  [["Nuit Blanche", "Y Que Fue"], "Hors SoundCloud"]);
show({playlist: "__manual"});
check("« Hors playlists » ne les montre pas (ils n'ont pas été ajoutés depuis SoundCloud)", names(), []);
show({q: "abelardo", playlist: null});
check("recherche : trouvés comme les autres", names(), ["Y Que Fue"]);

run(`S.todoPl = HORS_SC`);  // ancien réglage : le filtre « Hors SoundCloud » d'À acheter / Introuvables n'existe plus
check("À acheter / Introuvables : pas de filtre « Hors SoundCloud » (ces sons y sont par leur statut)",
  run("LIB.tracks.filter(t => t.hors_sc).filter(inTodoPl).length"), 0);
run(`S.todoPl = ""`);

/* un son hors SoundCloud sans fichier : dans À acheter / Introuvables selon le statut de son lien d'origine */
const wishBuy = son(-3, "Wishlist", "Bandcamp Thing", "buy", [],
  {hors_sc: true, playlists: [], url: null, page_url: "https://shop.bandcamp.com/track/thing",
   source_url: "https://shop.bandcamp.com/track/thing", created_at: null, duration: null,
   acquire_url: "https://shop.bandcamp.com/track/thing",
   stores: [{name: "Bandcamp", url: "https://shop.bandcamp.com/track/thing", kind: "store"}]});
const wishNone = son(-4, "Wishlist", "Nowhere", "none", [],
  {hors_sc: true, playlists: [], url: null, page_url: null, source_url: null, created_at: null, duration: null});
run(`LIB.tracks.push(...${JSON.stringify([wishBuy, wishNone])}); BYID = new Map(LIB.tracks.map(t => [t.id, t]));`);
show({});
run("renderBuy(); renderNone();");
const buyHtml = el("#buyList").innerHTML, noneHtml = el("#noneList").innerHTML;
check("son hors SoundCloud sans fichier, lien de boutique : dans À acheter, avec son tag et le bouton Acheter",
  [txt(buyHtml).includes("Bandcamp ThingWishlist"), buyHtml.includes("Acheter"), buyHtml.includes("hors SoundCloud")],
  [true, true, true]);
check("son hors SoundCloud sans fichier, aucun lien : dans Introuvables, pas dans À acheter",
  [txt(noneHtml).includes("NowhereWishlist"), txt(buyHtml).includes("NowhereWishlist"), noneHtml.includes("hors SoundCloud")],
  [true, false, true]);
run(`LIB.tracks = LIB.tracks.filter(t => t.id !== -3 && t.id !== -4); BYID = new Map(LIB.tracks.map(t => [t.id, t]));`);

/* ── fiche (drawer.js) ────────────────────────────────── */
const fiche = id => { run(`renderDrawer(${id})`); return el("#drawer").innerHTML; };
const dd = (h, dt) => txt((h.match(new RegExp(`<dt>${dt}</dt><dd>([\\s\\S]*?)</dd>`)) || [])[1]);
const dlinks = h => txt((h.match(/<div class="d-links">([\s\S]*?)<\/div>/) || [])[1]);
const iv = (h, id) => unesc((h.match(new RegExp(`<input id="${id}"[^>]*value="([^"]*)"`)) || [])[1]);
const fsc = fiche(3);
check("fiche d'un son SoundCloud : en lecture seule (pas de formulaire de fiche, couverture « pas téléchargée »)",
  [fsc.includes('id="dHscForm"'), fsc.includes("data-hsc-remove"), fsc.includes("data-hsc-link"), dd(fsc, "Cover")],
  [false, false, false, "pas téléchargée"]);
const fy = fiche(-1);
check("fiche hors SoundCloud : artiste, titre, genre, label, année et lien d'origine modifiables",
  ["dArtist", "dTitle", "dGenre", "dLabel", "dYear", "dUrl"].map(id => fy.includes(`id="${id}"`))
    .concat([iv(fy, "dArtist"), iv(fy, "dTitle"), iv(fy, "dGenre"), iv(fy, "dYear"), iv(fy, "dUrl")]),
  [true, true, true, true, true, true, "Abelardo", "Y Que Fue", "Hardstyle", "2021", BANDCAMP]);
check("fiche hors SoundCloud : cover (fichier, image du disque, aucune), enregistrement et retrait avec confirmation",
  [fy.includes('id="dCovFile"'), fy.includes('id="dImg"'), /id="dCovNone"[^>]*checked/.test(fy), fy.includes('id="dCovKeep"'),
   fy.includes('id="dSave"'), fy.includes('data-hsc-remove="-1"'), fy.includes("Retirer de ma liste")],
  [true, true, true, false, true, true, true]);
check("fiche hors SoundCloud : bouton « Lier à SoundCloud… » (aperçu puis confirmation)",
  [fy.includes('data-hsc-link="-1"'), fy.includes("Lier à SoundCloud…")], [true, true]);
const fn = fiche(-2);
check("fiche hors SoundCloud sans lien d'origine : champ vide, ni lien dans l'en-tête, ni « SoundCloud »",
  [iv(fn, "dUrl"), dlinks(fn), /SoundCloud/.test((fn.match(/<div class="d-links">[\s\S]*?<\/div>/) || [""])[0])],
  ["", "", false]);
run("BYID.get(-1).cover_path = 'D:/covers/Abelardo - Y Que Fue.png';");
const fk = fiche(-1);
check("fiche hors SoundCloud avec cover : « Garder la cover actuelle » coché par défaut (l'ancienne n'est pas supprimée)",
  [/id="dCovKeep"[^>]*checked/.test(fk), /id="dCovNone"[^>]*checked/.test(fk), fk.includes("Garder la cover actuelle")],
  [true, false, true]);
run("BYID.get(-1).cover_path = null;");

/* ── Doublons (dups.js) : même morceau, deux sons ─────── */
const side = (id, title, hors) => ({track_id: id, title, uploader: hors ? null : "Zeta", playlists: hors ? [] : ["p1"], hors_sc: hors,
  path: S_ + title + ".wav", name: title + ".wav", file: wav(16, 44.1, 1e6), size: 1e6});
run(`DUPS = ${JSON.stringify({twins: [{a: side(500, "Zeta - Horizon", false), b: side(-9, "Zeta - Horizon", true)}]})};`);
const tw = run("dupTwinsHtml()");
check("Doublons : une paire avec un son hors SoundCloud n'est pas annoncée comme « deux sons SoundCloud »",
  [/deux sons SoundCloud/.test(tw), txt((tw.match(/<div class="orph-h">([\s\S]*?)<b>/) || [])[1])], [false, "Même morceau, deux sons"]);
check("Doublons : le son hors SoundCloud porte son tag, sans « posté par ? »",
  (tw.match(/<div class="dup-tw-h">[\s\S]*?<\/div>/g) || []).map(h => txt(h)), ["Zeta - Horizon · Zeta · Hardstyle", "Zeta - Horizon hors SoundCloud"]);
run(`DUPS = ${JSON.stringify({twins: [{a: side(500, "Zeta - Horizon", false), b: side(501, "Zeta - Horizon", false)}]})};`);
check("Doublons : deux sons SoundCloud gardent leur titre", txt((run("dupTwinsHtml()").match(/<div class="orph-h">([\s\S]*?)<b>/) || [])[1]),
  "Même morceau, deux sons SoundCloud");
run(`LIB.tracks = LIB.tracks.filter(t => !t.hors_sc); BYID = new Map(LIB.tracks.map(t => [t.id, t])); S.playlist = "__hsc"; renderSide();`);
check("plus aucun son hors SoundCloud : l'entrée disparaît et la vue revient à tous les sons",
  [el("[data-nav='__hsc']").hidden, run("S.playlist")], [true, null]);

(async () => {
/* ── Doublons (dups.js) : corrections d'une version perdues annoncées ──────── */
const gKeep = (name, path) => ({name, path, size: 31e6, duration: 210, file: wav(16, 44.1, 31e6), was_main: true, path});
run(`DUPS = ${JSON.stringify({groups: [
  {id: "g1", track_id: 4, title: "KUKO - RAVE ALARM", swap: false, grid: "perdue",
   keep: gKeep("KUKO - RAVE ALARM.wav", S_ + "KUKO - RAVE ALARM.wav"),
   gone: [{name: "KUKO - RAVE ALARM (2).wav", path: S_ + "KUKO - RAVE ALARM (2).wav", size: 30e6, duration: 210,
           file: wav(16, 44.1, 30e6), was_main: false, lost: {grid: {bpm: 145, inizio: 0.15, battito: 2}, key: "6A"}},
          {name: "KUKO - RAVE ALARM (3).wav", path: S_ + "KUKO - RAVE ALARM (3).wav", size: 29e6, duration: 210,
           file: wav(16, 44.1, 29e6), was_main: false, lost: {grid: null, key: null}}]},
  {id: "g2", track_id: 5, title: "Restricted, Nik Sitz - Tunnel Vision", swap: false, grid: null,
   keep: gKeep("Restricted, Nik Sitz - Tunnel Vision.wav", S_ + "Restricted, Nik Sitz - Tunnel Vision.wav"),
   gone: [{name: "Restricted, Nik Sitz - Tunnel Vision (2).wav", path: S_ + "Restricted, Nik Sitz - Tunnel Vision (2).wav",
           size: 28e6, duration: 277, file: wav(16, 44.1, 28e6), was_main: false, lost: {grid: null, key: "11A"}}]}
], twins: [], replaced: []})};`);
const gHtml = run("dupGroupsHtml()");
check("Doublons : une version mise de côté dit sa grille calée à la main et sa tonalité corrigées perdues",
  [run("dupLostBits(DUPS.groups[0].gone[0].lost)"), txt(run("dupGroupLostHtml(DUPS.groups[0])"))],
  ["grille calée à la main (145 BPM), tonalité corrigée (6A)",
   "Perdu avec le fichier mis de côté : KUKO - RAVE ALARM (2).wav : grille calée à la main (145 BPM), tonalité corrigée (6A)."]);
check("Doublons : rien d'annoncé pour un fichier sans correction perdue",
  [run("dupLostBits(DUPS.groups[0].gone[1].lost)"), run("dupGroupLostHtml({gone: [{name: 'x', lost: {}}]})")], ["", ""]);
check("Doublons : la note de grille perdue dit qu'elle est oubliée avec l'ancien fichier (et si le fichier gardé a déjà sa grille)",
  [/déjà sa grille/.test(txt(gHtml)), /Elle est oubliée avec l'ancien fichier/.test(txt(gHtml))], [true, true]);
check("Doublons : la liste des corrections à refaire couvre tous les fichiers concernés",
  run("dupLostNotes(DUPS.groups[0])"),
  ["• KUKO - RAVE ALARM (2).wav (KUKO - RAVE ALARM) : grille calée à la main (145 BPM), tonalité corrigée (6A)"]);
ctx.CONFIRM = false;
run("__btn = {disabled: false, innerHTML: '', textContent: ''}");
await run("dupApply(__btn)");
let dmsg = CALLS.confirm.at(-1) || "";
check("Doublons : la confirmation de mise de côté annonce grille et tonalité perdues",
  [/Corrections perdues avec les fichiers mis de côté/, /KUKO - RAVE ALARM \(2\)\.wav \(KUKO - RAVE ALARM\) : grille calée à la main \(145 BPM\), tonalité corrigée \(6A\)/,
   /Tunnel Vision \(2\)\.wav \(Restricted, Nik Sitz - Tunnel Vision\) : tonalité corrigée \(11A\)/].map(w => w.test(dmsg)),
  [true, true, true]);
ctx.CONFIRM = true;
ctx.REPLY = (p, body) => p === "/api/dedupe-versions" && body.preview === false
  ? {detached: 1, tracks: 1, changed: 0, grids_lost: ["KUKO - RAVE ALARM"], keys_lost: ["KUKO - RAVE ALARM"]} : null;
const nDup = CALLS.api.length;
await run("dupApply(__btn)");
check("Doublons : le toast dit la grille à recaler et la tonalité corrigée perdue", CALLS.toast.at(-1),
  "1 fichier(s) mis de côté · grille à recaler : KUKO - RAVE ALARM · tonalité corrigée perdue : KUKO - RAVE ALARM");
check("Doublons : le toast d'avertissement est rouge et l'action envoie les groupes cochés",
  [CALLS.toastErr.at(-1), CALLS.api.at(-1)], ["err", ["/api/dedupe-versions", {preview: false, accept: ["g1", "g2"]}]]);

/* ── Doublons : « Prendre » (dupTake) annonce les corrections perdues ──────── */
const fromSide = {track_id: 1, title: "HOMICIDE", uploader: "beebo & Fyloh", playlists: ["p1"],
  path: homicide.versions[0].path, name: "beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", file: wav(16, 44.1, 31e6), size: 31e6};
const toSide = {track_id: 2, title: "Alpha", uploader: "Nik Sitz", playlists: ["p1"],
  path: alpha.versions[0].path, name: "Nik Sitz - Alpha.wav", file: wav(16, 44.1, 42e6), size: 42e6,
  grid_take: "suit", lost_take: {grid: {file: "x", bpm: 140}, key: "5A"}};
run(`DUPS = ${JSON.stringify({twins: [{a: toSide, b: fromSide}], groups: [], replaced: []})};`);
ctx.CONFIRM = false;
run(`__btn = {disabled: false, innerHTML: '', textContent: '', dataset: {dupTake: "2", from: "1", path: ${JSON.stringify(fromSide.path)}}}`);
await run("dupTake(__btn)");
dmsg = CALLS.confirm.at(-1) || "";
check("Prendre : la confirmation annonce la grille de l'ancien fichier remplacée par celle du fichier pris, et la tonalité perdue",
  [/La grille calée à la main du fichier pris devient la grille principale/, /celle que tu avais calée sur l'ancien fichier de « Alpha » est perdue/,
   /Tonalité corrigée de « Alpha » perdue avec son ancien fichier : 5A/].map(w => w.test(dmsg)), [true, true, true]);
ctx.CONFIRM = true;
ctx.REPLY = (p, body) => p === "/api/link" && body.take_alts ? {ok: true, grid: "suit", lost: {grid: {bpm: 140}, key: "5A"}} : null;
await run("dupTake(__btn)");
check("Prendre : le toast dit la grille calée à la main et la tonalité corrigée perdues",
  [CALLS.toast.at(-1), CALLS.toastErr.at(-1), CALLS.api.at(-1)],
  ["« Alpha » → " + fromSide.path.split(/[\\/]/).pop() + " · grille calée à la main perdue · tonalité corrigée 5A perdue", "err",
   ["/api/link", {id: 2, path: fromSide.path, take_alts: true}]]);

/* ── Fichiers non liés : remixes rangés comme versions, réglages perdus ───── */
const remixPath = S_ + "Restricted, Nik Sitz - Tunnel Vision (Ikkhi Remix).wav";
const remixLost = {mix: "Ikkhi", copy: "D:/Sons AIFF/Restricted, Nik Sitz - Tunnel Vision (Ikkhi Remix).aiff",
  grid: {bpm: 172, inizio: 0.05, battito: 2}, key: "11A"};
run(`LIB.remixes = ${JSON.stringify([{id: 5, title: "Tunnel Vision", artist: "Restricted, Nik Sitz",
  path: remixPath, credit: "Ikkhi Remix", lost: remixLost}])};`);
const rHtml = txt(run("remixesHtml()"));
check("Fichiers non liés : un remix à sortir annonce son nom de mix, sa grille, sa tonalité perdus et que sa copie AIFF reste",
  [/nom de mix saisi « Ikkhi »/, /grille calée à la main \(172 BPM\)/, /tonalité corrigée \(11A\)/, /sa copie AIFF reste sur le disque/]
    .map(w => w.test(rHtml)), [true, true, true, true]);
ctx.CONFIRM = false;
run("__btn = {disabled: false, innerHTML: '', textContent: ''}");
const nRemix = CALLS.api.length;
await run("unfileRemixes(__btn)");
dmsg = CALLS.confirm.at(-1) || "";
check("Fichiers non liés : la confirmation de sortie des remixes annonce les réglages perdus et les copies AIFF conservées",
  [/Réglages perdus avec ces fichiers/, /Ikkhi Remix\)\.wav : nom de mix saisi « Ikkhi », grille calée à la main \(172 BPM\), tonalité corrigée \(11A\)/,
   /Leurs copies AIFF restent sur le disque/].map(w => w.test(dmsg)), [true, true, true]);
check("Fichiers non liés : confirmation annulée, rien n'est envoyé", CALLS.api.length, nRemix);
ctx.CONFIRM = true;
ctx.REPLY = (p, body) => p === "/api/unfile-remixes" && body.preview === false
  ? {unfiled: 1, missing: [], changed: 0, not_shown: 0,
     lost: [{name: "Restricted, Nik Sitz - Tunnel Vision (Ikkhi Remix).wav", ...remixLost}]} : null;
await run("unfileRemixes(__btn)");
check("Fichiers non liés : le toast de sortie dit les réglages perdus et avertit",
  [/réglages perdus : Restricted, Nik Sitz - Tunnel Vision \(Ikkhi Remix\)\.wav \(nom de mix saisi « Ikkhi », grille calée à la main \(172 BPM\), tonalité corrigée \(11A\)\)/.test(CALLS.toast.at(-1) || ""),
   CALLS.toastErr.at(-1), CALLS.api.at(-1)],
  [true, "err", ["/api/unfile-remixes", {preview: false, files: [{id: 5, path: remixPath}]}]]);

/* ── « Lier à SoundCloud » : la confirmation dit que la liaison est irréversible ── */
run(`SCF = {path: null, member: null, file: null, name: "Zed & Co - New", duration: 0, mode: "hsc-link",
  link: {id: 9, name: "Zed & Co - New"}};`);
ctx.REPLY = (p, body) => p === "/api/hors-sc-link" && body.preview !== false
  ? {case: "absent", from: {name: "Zed & Co - New", id: 9}, to: {id: 1, name: "Zed & Co - New", playlists: ["p1"]},
     changes: [], kept: []}
  : {ok: true, to: {id: 1, name: "Zed & Co - New"}};
ctx.CONFIRM = false;
run(`__btn = {dataset: {adopt: "1", title: "Zed"}, textContent: "", disabled: false}`);
const nLink = CALLS.api.length;
await run("hscLinkPick(__btn)");
dmsg = CALLS.confirm.at(-1) || "";
check("Lier à SoundCloud : la confirmation dit que la liaison est irréversible (aucun fichier supprimé)",
  [/Aucun fichier n'est supprimé, mais cette liaison est irréversible : confirmer \?/.test(dmsg),
   CALLS.api.length === nLink + 1], [true, true]);
ctx.CONFIRM = true;
await run("hscLinkPick(__btn)");
check("Lier à SoundCloud confirmé : l'action réelle est envoyée",
  CALLS.api.at(-1), ["/api/hors-sc-link", {id: 9, sc_id: 1, preview: false}]);

console.log(`\n${RESULTS.PASS} PASS, ${RESULTS.FAIL} FAIL`);
process.exit(RESULTS.FAIL ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
