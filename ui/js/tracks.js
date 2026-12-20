/* Wavhunt : barre latérale, filtres, vue Sons, À acheter / Introuvables, Likes à trier */
"use strict";

/* ── filtres / tri ──────────────────────────────────────── */
/* Vue Sons : une ligne par version (t.versions, renvoyées par l'API, la principale d'abord), {t, v, i}. Un son sans
   fichier principal (pas encore de fichier, ou disparu) a une ligne sans version, puis celles des autres versions
   encore là, jusqu'à ce que la synchro en fasse la principale. Filtres et compteurs portent sur les sons, la recherche
   et le tri sur les lignes. */
const rowsOf = t => {
  const vs = (t.versions || []).map((v, i) => ({t, v, i}));
  return vs[0]?.v.main ? vs : [{t, v: null, i: -1}, ...vs];
};
const rowPath = r => r.v ? r.v.path : "";  // une ligne sans version n'a pas de fichier
/* durée d'une ligne : celle du fichier de sa version, sinon celle de SoundCloud pour la principale (ou un son sans
   fichier) ; null : une autre version dont le fichier ne donne pas sa durée (SoundCloud parle d'un autre mix) */
const rowDur = r => r.v && !r.v.main ? r.v.duration || null : r.v?.duration || r.t.duration || 0;
/* fichier de la version ouverte dans la fiche (OPEN_V), sinon le principal */
const openPath = t => (t.versions || []).find(v => v.path === OPEN_V)?.path || t.local_path || "";
/* listes qui ne sont pas des playlists SoundCloud (barre latérale) : titre, sous-titre et filtre de la vue Sons */
const PSEUDO = {
  [LIKES]: {title: "Likes gardés", has: t => !!t.liked_at,
    sub: "Tes likes qui sont dans une playlist, en local, ou marqués « Je le veux »."},
  [MANUAL]: {title: "Hors playlists", has: offPl,
    sub: "Sons ajoutés à la main depuis un fichier local. Ajoute-les à une de tes playlists sur SoundCloud : ils quittent cette liste à la synchro suivante."},
  [HORS_SC]: {title: "Hors SoundCloud", has: t => !!t.hors_sc,
    sub: "Sons qui n'ont pas de page SoundCloud, décrits à la main depuis leur fichier (bouton « Sans SoundCloud… » de Fichiers non liés et de l'Inbox) ou sans fichier (bouton « Nouveau son hors SoundCloud » de cette vue). La synchro ne les touche jamais."},
};
/* lignes du son `t` que garde la vue Sons, hors puces de statut : aucune s'il est filtré (playlist, ignorés…), sinon
   celles qui correspondent à la recherche */
function rowsShown(t) {
  if (t.triage) return [];
  if (S.hideIgnored && t.ignored) return [];
  if (S.hideRemoved && t.removed) return [];
  if (S.onlyNew && !isNew(t)) return [];
  if (S.onlyCheck && !needsCheck(t)) return [];
  if (Object.hasOwn(PSEUDO, S.playlist || "") ? !PSEUDO[S.playlist].has(t) : S.playlist && !t.playlists.includes(S.playlist)) return [];
  return rowsOf(t).filter(r => matchQ(t, S.q, r.v));
}
const pass = t => rowsShown(t).length > 0;  // les puces comptent les sons de chaque statut
const visibleRows = () => LIB.tracks.flatMap(t => !S.statuses.length || S.statuses.includes(t.status) ? rowsShown(t) : []);
const SORTS = {  // par ligne : ce qui est propre à la version (nom, durée, fichier, tonalité, BPM), le reste au son
  title: r => norm(r.v ? r.v.name : r.t.title), status: r => ORDER.indexOf(r.t.status), duration: r => rowDur(r) || 0,
  genre: r => norm(r.t.genre || "~"), date: r => r.t.created_at || "",
  file: r => { const f = (r.v || r.t).file; return f ? (f.lossless ? 10000 : 0) + (f.kbps || 0) : -1; },
  key: r => { const c = (r.v || r.t).key?.camelot; return c ? parseInt(c) * 2 + (c.endsWith("B") ? 1 : 0) : 99; },  // ordre de la roue
  bpm: r => (r.v || r.t).grid?.bpm ?? 999,
  playlist: r => { const i = LIB.playlists.findIndex(p => r.t.playlists.includes(p.slug)); return i < 0 ? 99 : i; },
};
const LSORTS = {title: t => norm(t.title), liked: t => t.liked_at || "", status: t => ORDER.indexOf(t.status), duration: t => t.duration || 0, genre: t => norm(t.genre || "~")};
/* tri selon s = {key, dir} (fns : la valeur triée de chaque clé) ; à égalité, `tie` (par défaut, le titre) */
function sortBy(list, fns, s, tie = (a, b) => norm(a.title).localeCompare(norm(b.title))) {
  const f = fns[s.key] || Object.values(fns)[0];
  return list.slice().sort((a, b) => { const x = f(a), y = f(b); return ((x < y) ? -1 : (x > y) ? 1 : 0) * s.dir || tie(a, b); });
}
/* lignes de la vue Sons ; à égalité, les versions d'un même son restent ensemble, la principale d'abord */
const sortRows = (rows, s) => sortBy(rows, SORTS, s, (a, b) => norm(a.t.title).localeCompare(norm(b.t.title)) || a.t.id - b.t.id || a.i - b.i);
function markSort(sel, attr, s) {
  $$(sel).forEach(th => {
    const on = th.dataset[attr] === s.key;
    th.classList.toggle("sorted", on);
    th.setAttribute("aria-sort", on ? (s.dir > 0 ? "ascending" : "descending") : "none");
    th.textContent = th.textContent.replace(/ [▲▼]$/, "") + (on ? (s.dir > 0 ? " ▲" : " ▼") : "");
  });
}

/* ── sidebar ────────────────────────────────────────────── */
function renderSide() {
  const live = LIB.tracks.filter(t => !t.removed && !t.triage && !(S.hideIgnored && t.ignored));
  const total = live.length, local = live.filter(t => t.status === "local").length;
  const counts = ORDER.map(k => live.filter(t => t.status === k).length);
  $("#mLocal").textContent = local;
  $("#mTotal").textContent = total;
  $("#mPct").textContent = (total ? Math.round(local * 100 / total) : 0) + "%";
  const SEG = 48;
  let segs = counts.map(c => total ? c * SEG / total : 0), whole = segs.map(Math.floor);
  segs.map((v, i) => [v - whole[i], i]).sort((a, b) => b[0] - a[0]).slice(0, SEG - whole.reduce((a, b) => a + b, 0)).forEach(([, i]) => whole[i]++);
  $("#meter").innerHTML = total ? ORDER.flatMap((k, i) => Array(whole[i]).fill(`<i class="seg b-${k}"></i>`)).join("") : '<i class="seg"></i>'.repeat(SEG);
  $("#meter").setAttribute("aria-label", ORDER.map((k, i) => `${STATUS[k].label} : ${counts[i]}`).join(", "));
  $("#legend").innerHTML = ORDER.map((k, i) => counts[i] ? `<span title="${STATUS[k].label}"><i class="dot b-${k}"></i>${counts[i]}</span>` : "").join("");
  const ls = LIB.last_sync;
  $("#sub").textContent = ls ? `Synchro ${new Date(ls.at).toLocaleString("fr-FR", {dateStyle: "short", timeStyle: "short"})}` : "Jamais synchronisé";
  $("#nAll").textContent = LIB.tracks.filter(t => !t.triage && !t.removed).length;
  const kept = LIB.tracks.filter(t => t.liked_at && !t.triage && !t.removed);
  $("#nKept").textContent = `${kept.filter(t => t.status === "local").length}/${kept.length}`;
  $("[data-nav='__likes']").hidden = !LIB.likes;
  const side = {};  // entrées « Hors playlists » et « Hors SoundCloud » : cachées tant qu'elles sont vides
  for (const [k, n] of [[MANUAL, "#nManual"], [HORS_SC, "#nHorsSc"]]) {
    const ts = side[k] = LIB.tracks.filter(t => PSEUDO[k].has(t) && !(S.hideIgnored && t.ignored));
    $(`[data-nav='${k}']`).hidden = !ts.length;
    $(n).textContent = `${ts.filter(t => t.status === "local").length}/${ts.length}`;
    if (!ts.length && S.playlist === k) { S.playlist = null; persist(); }
  }
  $("#nLikes").textContent = LIB.tracks.filter(t => t.triage).length || "";
  $("#xmlLink").dataset.reveal = LIB.xml_path;
  $("#xmlLink").title = LIB.xml_path;
  const todoN = st => LIB.tracks.filter(t => t.status === st && !t.triage && !t.removed && !t.ignored).length || "";
  $("#nBuy").textContent = todoN("buy");
  $("#nNone").textContent = todoN("none");
  const opts = `<option value="">Toutes les playlists</option>` + LIB.playlists.map(p => `<option value="${esc(p.slug)}">${esc(p.title)}</option>`).join("")
    + (LIB.likes ? `<option value="${LIKES}">♥ Likes gardés</option>` : "")
    + (side[MANUAL].length ? `<option value="${MANUAL}">Hors playlists</option>` : "");
  $$(".todo-pl").forEach(s => { s.innerHTML = opts; s.value = S.todoPl || ""; });
  $$("[data-hide-ign]").forEach(c => c.checked = S.hideIgnored);
  updateOrphBadge();
  renderRb();
  $("#playlists").innerHTML = LIB.playlists.map(p => {
    const ts = p.track_ids.map(id => BYID.get(id)).filter(t => t && !(S.hideIgnored && t.ignored));
    const loc = ts.filter(t => t.status === "local").length;
    return `<div class="nav-item pl-item" role="button" tabindex="0" data-nav="${esc(p.slug)}" title="${esc(p.title)}">
      ${ic("list")}<span class="lbl">${esc(p.title)}</span><span class="count">${loc}/${ts.length}</span>
      <span class="bar"><i style="width:${ts.length ? loc * 100 / ts.length : 0}%"></i></span>
      <button class="btn-icon pl-x" data-pl-remove="${esc(p.source || p.url)}" data-slug="${esc(p.slug)}" data-title="${esc(p.title)}" aria-label="Ne plus suivre ${esc(p.title)}" title="Ne plus suivre">${ic("x", "sm")}</button></div>`;
  }).join("");
  markNav();
}
function markNav() {
  $$("[data-nav]").forEach(b => b.classList.toggle("active", S.tab === "tracks" && (b.dataset.nav === "all" ? !S.playlist : S.playlist === b.dataset.nav)));
  $$(".nav-item[data-tab]").forEach(b => b.classList.toggle("active", S.tab === b.dataset.tab));
}
const tokenExpired = exp => !!exp && exp * 1000 < Date.now();
function fmtWhen(ts) {
  const d = new Date(ts * 1000), t = d.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"});
  return (d.toDateString() === new Date().toDateString() ? "aujourd'hui" : "le " + d.toLocaleDateString("fr-FR", {day: "2-digit", month: "2-digit"})) + " à " + t;
}
function renderNotice() {
  const n = LIB.tracks.filter(t => t.status === "sc_download" && !t.triage && !t.ignored && !t.removed).length;
  const w = $("#tokenWarn"), expired = LIB.token_configured && tokenExpired(LIB.token_expires);
  const ok = LIB.token_configured && !expired;
  w.hidden = ok || !n || store.get("noticeDismissed", -1) === (expired ? -n : n);
  w.innerHTML = `${ic("info")}<div>${n} son(s) ont le bouton Download SoundCloud. Clique-le sur SoundCloud : le fichier sera détecté ici. ${expired
      ? `Ton token SoundCloud a expiré ${fmtWhen(LIB.token_expires)} : recolle-le dans <a href="#" id="noticeGo">Paramètres</a> pour le téléchargement automatique.`
      : `Pour le téléchargement automatique, ajoute ton token dans <a href="#" id="noticeGo">Paramètres</a>.`}</div>
    <button class="btn-icon" id="noticeX" aria-label="Masquer">${ic("x", "sm")}</button>`;
  $("#noticeX").onclick = () => { store.set("noticeDismissed", expired ? -n : n); w.hidden = true; };
  $("#noticeGo").onclick = e => { e.preventDefault(); go("settings"); };
  $("#optDlWrap").title = ok ? "Télécharge les sons qui ont le bouton Download SoundCloud"
    : expired ? "Token SoundCloud expiré (Paramètres)" : "Aucun token SoundCloud configuré";
}

/* ── vue Sons ───────────────────────────────────────────── */
function renderTracksHead() {
  const pl = LIB.playlists.find(p => p.slug === S.playlist);
  const ps = Object.hasOwn(PSEUDO, S.playlist || "") ? PSEUDO[S.playlist] : null;  // pas une vraie playlist
  $("#viewTitle").textContent = ps?.title || (pl ? pl.title : "Tous les sons");
  if (pl) {
    const ts = pl.track_ids.map(id => BYID.get(id)).filter(Boolean);
    $("#viewSub").innerHTML = `${ts.filter(t => t.status === "local").length} / ${ts.length} en local · <a ${ext(pl.url)}>Ouvrir sur SoundCloud</a>`;
  } else {
    $("#viewSub").textContent = ps?.sub || "Tes playlists SoundCloud, les likes que tu gardes et les sons ajoutés à la main.";
  }
  const pool = LIB.tracks.filter(pass);
  const nCheck = LIB.tracks.filter(needsCheck).length;
  $("#nCheck").textContent = nCheck || "";
  $("#onlyCheckWrap").hidden = !nCheck && !S.onlyCheck;
  $("#onlyCheck").checked = S.onlyCheck;
  $("#keyNot").hidden = !LIB.keys?.enabled || !!LIB.keys.unavailable;
  $$("#keyNot button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.notation === LIB.config.key_notation)));
  $("#statusChips").innerHTML = ORDER.map(k => `<button class="chip" data-status="${k}" aria-pressed="${S.statuses.includes(k)}"><i class="dot b-${k}"></i>${STATUS[k].label}<b>${pool.filter(t => t.status === k).length}</b></button>`).join("")
    + (S.statuses.length ? `<button class="chip" data-status="">${ic("x", "sm")}Tout</button>` : "");
}
function renderRows() {
  const list = sortRows(visibleRows(), S.sort);
  markSort(".tbl th[data-sort]", "sort", S.sort);
  const n = new Set(list.map(r => r.t.id)).size;  // les sons, pas les lignes : HOMICIDE et ses 2 versions comptent pour 1
  $("#count").textContent = `${n} son${n > 1 ? "s" : ""}`;
  $("#noRows").hidden = list.length > 0;
  const fresh = !LIB.playlists.length && !LIB.tracks.some(t => !t.triage);
  $("#noRows").innerHTML = fresh
    ? `${ic("list")}<b>Aucune playlist suivie pour l'instant.</b><span class="muted">Clique sur <b>+</b> à côté de « Playlists » dans la barre de gauche et colle le lien d'une de tes playlists SoundCloud.</span>`
    : `${ic("search")}Aucun son ne correspond aux filtres.`;
  $("#rows").innerHTML = list.map(trackRow).join("");
}
/* sons sans fichier de la liste affichée, dans son ordre, une fois chacun (« Copier les manquants ») : un son dont le
   fichier principal a disparu peut avoir plusieurs lignes */
const missingTracks = () => [...new Set(sortRows(visibleRows(), S.sort).map(r => r.t))].filter(t => t.status !== "local");
/* une ligne : le nom, la durée, la tonalité, le BPM et le fichier de sa version ; le reste est celui du son */
function trackRow(r) {
  const {t, v} = r, path = rowPath(r), name = v ? v.name : t.title;
  const on = !!path && PLAYING?.id === t.id && PLAYING.path === path;
  return `
    <tr class="click ${t.ignored ? "ign" : ""} ${OPEN === t.id && openPath(t) === path ? "sel" : ""} ${on ? "playing" : ""}" data-id="${t.id}" data-path="${esc(path)}" tabindex="0">
      <td class="c-cover"><div class="cover-wrap"><img class="cover" loading="lazy" ${coverSrc(t)} alt="">${path ? `<button class="cover-play" data-play="${t.id}" data-path="${esc(path)}" aria-label="Écouter ${esc(name)}">${ic(on && !audio.paused ? "pause" : "play")}</button>` : ""}</div></td>
      <td><div class="tt">${esc(name)}${isNew(t) ? ' <span class="tag new">NEW</span>' : ""}</div><div class="ta">${esc(t.artist)}</div></td>
      <td class="c-pl">${plChips(t)}</td>
      <td>${stPill(t)}${actionLink(t)}</td>
      <td class="num c-dur">${rowDur(r) == null ? '<span class="faint">—</span>' : fmtDur(rowDur(r))}</td>
      <td class="c-key">${v ? keyBadge(v.key) : ""}</td>
      <td class="c-bpm">${v ? bpmCell(t, v) : ""}</td>
      <td class="c-genre ta">${esc(t.genre || "")}</td>
      <td class="c-file">${fileBadge(v?.file)}</td>
      <td class="num c-date">${fmtDate(t.created_at)}</td>
      <td class="row-act">${pageLink(t)}</td>
    </tr>`;
}
function plChips(t) {
  return t.playlists.map(p => `<span class="plt">${esc(plTitle(p))}</span>`).join("")
    + (offPl(t) ? '<span class="plt off" title="Ajouté à la main : dans aucune de tes playlists. Le tag disparaît dès que le son est dans une de tes playlists.">hors playlists</span>' : "")
    + (t.hors_sc ? '<span class="plt hsc" title="Pas de page SoundCloud : fiche saisie à la main. La synchro ne le touche jamais.">hors SoundCloud</span>' : "")
    + (t.liked_at ? `<span class="plt like">♥ like</span>` : "")
    + (!t.playlists.length && !t.liked_at && !t.manual && !t.hors_sc ? '<span class="faint">retiré</span>' : "");
}

/* ── vues À acheter / Introuvables ─────────────────────── */
/* filtre « playlist » d'À acheter / Introuvables : une playlist, les likes gardés ou les sons hors playlists */
const inTodoPl = t => !S.todoPl || ([LIKES, MANUAL].includes(S.todoPl) ? PSEUDO[S.todoPl].has(t) : t.playlists.includes(S.todoPl));
const todoList = status => LIB.tracks.filter(t => t.status === status && !t.triage && !t.removed
  && !(S.hideIgnored && t.ignored) && inTodoPl(t) && matchQ(t, S.q));
const byArtist = (a, b) => norm(a.artist + a.title).localeCompare(norm(b.artist + b.title));
const STORE_RANK = ["Beatport", "Bandcamp", "Traxsource", "Juno"];
function storeOf(t) {
  const svc = (t.stores || []).find(s => s.url === t.acquire_url);
  if (!svc) return {name: host(t.acquire_url) || "lien", other: true, key: "Autres liens", rank: 80};
  const lossy = svc.kind === "store_lossy";
  return {name: svc.name, lossy, key: lossy ? `${svc.name} · mp3/aac seulement` : svc.name,
          rank: lossy ? 90 : (STORE_RANK.indexOf(svc.name) + 1 || 50)};
}
function groups(list, keyFn, rankFn) {
  const m = new Map();
  for (const t of list) { const k = keyFn(t); if (!m.has(k)) m.set(k, []); m.get(k).push(t); }
  return [...m].sort(([a, x], [b, y]) => rankFn(a, x) - rankFn(b, y) || y.length - x.length || a.localeCompare(b));
}
function todoRow(t, cell) {
  return `<tr class="click ${t.ignored ? "ign" : ""} ${OPEN === t.id ? "sel" : ""}" data-id="${t.id}" tabindex="0">
    <td class="c-cover"><img class="cover" loading="lazy" ${coverSrc(t)} alt=""></td>
    <td><div class="tt">${esc(t.title)}</div><div class="ta">${esc(t.artist)}</div></td>
    <td class="c-pl">${plChips(t)}</td>
    <td class="num c-dur">${fmtDur(t.duration)}</td>
    <td>${cell}</td>
    <td class="row-act">${pageLink(t, "Écouter sur SoundCloud")}<button class="btn-icon" data-ignore="${t.id}" aria-label="${t.ignored ? "Ne plus ignorer" : "Ignorer"}" title="${t.ignored ? "Ne plus ignorer" : "Ignorer (je n'en veux plus / je l'ai ailleurs)"}">${ic(t.ignored ? "eye" : "eye-off")}</button></td>
  </tr>`;
}
const todoTable = (head, body) => `<table class="tbl"><thead><tr><th class="c-cover"></th><th>Son</th><th class="c-pl">Playlists</th><th class="c-dur">Durée</th><th>${head}</th><th></th></tr></thead>${body}</table>`;
const grpRow = (label, n, note = "") => `<tr class="grp"><td colspan="6">${esc(label)}<b>${n}</b>${note ? `<small>${note}</small>` : ""}</td></tr>`;
function searchLinks(t) {
  const q = encodeURIComponent(`${t.artist} ${t.title}`);
  return `<div class="srch"><a ${ext("https://www.beatport.com/search?q=" + q)}>Beatport</a><a ${ext("https://bandcamp.com/search?q=" + q)}>Bandcamp</a><a ${ext("https://www.google.com/search?q=" + q + "+free+download")}>Google</a>${t.uploader_url ? `<a class="contact" ${ext(t.uploader_url)} title="Profil SoundCloud de ${esc(t.uploader)} : demande-lui le fichier">${ic("msg", "sm")}${esc(t.uploader)}</a>` : ""}</div>`;
}
function renderBuy() {
  const list = todoList("buy");
  const g = groups(list, t => storeOf(t).key, (k, ts) => storeOf(ts[0]).rank);
  const all = priceTotal(list);
  $("#buyCount").textContent = `${list.length} son${list.length > 1 ? "s" : ""}` + (all.txt ? ` · ${all.txt} pour les ${all.known} prix connus` : "");
  const grpNote = (k, ts) => {
    if (k === "Autres liens") return "boutiques de label ou liens multi-plateformes sans store reconnu";
    if (k.startsWith("Beatport")) return "Beatport ne donne pas ses prix aux applis : clique pour les voir";
    const p = priceTotal(ts);
    if (!p.txt) return "";
    const albums = ts.length - p.items;
    return `${p.txt}${p.known < ts.length ? ` pour ${p.known} prix connus` : ""}${albums > 0 && p.known === ts.length ? ` · ${p.items} achat${p.items > 1 ? "s" : ""} pour ${ts.length} sons (albums)` : ""}`;
  };
  $("#buyList").innerHTML = list.length ? todoTable("Lien", g.map(([k, ts]) => `<tbody>${grpRow(k, ts.length, grpNote(k, ts))}${ts.sort(byArtist).map(t => {
      const s = storeOf(t);
      return todoRow(t, `<div class="buy-cell"><a class="btn sm" ${ext(t.acquire_url)}>${s.other ? `${ic("ext", "sm")}${esc(s.name)}` : `${ic("cart", "sm")}Acheter`}</a>${priceTag(mainStore(t)?.price)}</div>${t.acquire_note ? `<div class="act">${esc(t.acquire_note)}</div>` : ""}`);
    }).join("")}</tbody>`).join(""))
    : empty("check", "Rien à acheter" + (S.todoPl ? " dans cette playlist." : "."));
}
function renderNone() {
  const list = todoList("none");
  const g = groups(list, t => t.acquire_note ? "Buy it → streaming seulement" : "Aucun lien", k => k === "Aucun lien" ? 1 : 0);
  $("#noneCount").textContent = `${list.length} son${list.length > 1 ? "s" : ""}`;
  $("#noneList").innerHTML = list.length ? todoTable("Chercher / demander", g.map(([k, ts]) => `<tbody>${grpRow(k, ts.length, k === "Aucun lien" ? "ni free DL, ni Buy it, ni lien dans la description" : "le Buy it ne mène qu'à Spotify, Apple Music…")}${ts.sort(byArtist).map(t =>
      todoRow(t, searchLinks(t))).join("")}</tbody>`).join(""))
    : empty("check", "Aucun son introuvable" + (S.todoPl ? " dans cette playlist." : "."));
}
function renderTodo() { if (S.tab === "buy") renderBuy(); if (S.tab === "none") renderNone(); }
function copyTodo(kind) {
  const list = todoList(kind).sort(byArtist);
  const lines = [];
  if (kind === "buy") for (const [k, ts] of groups(list, t => storeOf(t).key, () => 0)) lines.push(`# ${k}`, ...ts.map(t => `${t.artist} - ${t.title}\t${t.acquire_url}`), "");
  else lines.push(...list.map(t => `${t.artist} - ${t.title}\t${t.acquire_note || "aucun lien"}\t${t.page_url || ""}`));
  navigator.clipboard.writeText(lines.join("\n").trim()).then(() => toast(`${list.length} son(s) copiés`), () => toast("Copie impossible", true));
}
function setHideIgnored(v) {
  S.hideIgnored = v; persist();
  $("#hideIgnored").checked = v;
  $$("[data-hide-ign]").forEach(c => c.checked = v);
  renderSide(); renderTracksHead(); renderRows(); renderTodo();
}

function syncRowPlay() {
  $$("#rows tr[data-id]").forEach(tr => {  // la ligne de la version en lecture
    const on = !!tr.dataset.path && PLAYING?.id === +tr.dataset.id && PLAYING.path === tr.dataset.path;
    tr.classList.toggle("playing", on);
    $(".cover-play use", tr)?.setAttribute("href", on && !audio.paused ? "#i-pause" : "#i-play");
  });
}

/* ── vue Likes à trier ──────────────────────────────────── */
function renderLikes() {
  const free = $("#likesFree").checked;
  const list = sortBy(LIB.tracks.filter(t => t.triage && (!free || t.status === "free_gate" || t.status === "sc_download") && matchQ(t, S.q)), LSORTS, S.lsort);
  markSort("#likesTable th[data-lsort]", "lsort", S.lsort);
  $("#likesCount").textContent = `${list.length} like${list.length > 1 ? "s" : ""}`;
  $("#likesRows").innerHTML = list.map(t => `
    <tr class="click ${OPEN === t.id ? "sel" : ""}" data-id="${t.id}" tabindex="0">
      <td class="c-cover"><img class="cover" loading="lazy" ${coverSrc(t)} alt=""></td>
      <td><div class="tt">${esc(t.title)}${isNew(t) ? ' <span class="tag new">NEW</span>' : ""}</div><div class="ta">${esc(t.artist)}</div></td>
      <td class="num">${fmtDate(t.liked_at)}</td>
      <td>${stPill(t)}${actionLink(t)}</td>
      <td class="num c-dur">${fmtDur(t.duration)}</td>
      <td class="c-genre ta">${esc(t.genre || "")}</td>
      <td class="row-act"><a class="btn-icon" ${ext(t.url)} aria-label="Écouter sur SoundCloud" title="Écouter sur SoundCloud">${ic("ext")}</a><button class="btn-want" data-want="${t.id}">Je le veux</button></td>
    </tr>`).join("") || `<tr><td colspan="7">${empty("check", "Plus aucun like à trier.")}</td></tr>`;
}
async function setWanted(id, wanted) {
  try {
    const r = await api("/api/track", {id, wanted});
    Object.assign(BYID.get(id), r.track);
    renderAll();
    toast(wanted ? `« ${r.track.title} » ajouté à ta bibliothèque (${STATUS[r.track.status].label})` : `« ${r.track.title} » renvoyé dans les likes à trier`);
  } catch (e) { toast(e.message, true); }
}
