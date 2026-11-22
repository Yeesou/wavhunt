"""Sons ajoutés à la main : un fichier en local qui n'est dans aucune de tes playlists."""
from __future__ import annotations

import re
import urllib.parse as up
from pathlib import Path

import requests

from .core import (
    ApiError, LINKS_PATH, LOCK, UA, find_track, load_config, load_lib, log, make_basename, now_iso, read_json,
    require_idle, save_lib, unique_path, write_json
)
from .matching import split_artist_title
from .soundcloud import SoundCloud, artwork, clean_sc_url
from .links import inspect_link
from .library import build_entry, derive
from .api import api_import, api_link


# Le son devient une source à lui seul (champ « manual ») : la synchro le relit à chaque fois. Tant qu'il n'est dans
# aucune playlist il porte le tag « hors playlists » ; ajouté à une playlist, le tag disparaît ; retiré, il revient.

def _looks_like_url(q: str) -> bool:
    return bool(re.match(r"(https?://)?((www|m|on)\.)?soundcloud\.com/", q.strip(), re.I))


def _resolve_track(sc: SoundCloud, url: str) -> dict:
    url = clean_sc_url(url, sc.s)
    if "/sets/" in url:
        raise ApiError("C'est le lien d'une playlist : colle le lien du son lui-même")
    r = sc.get("/resolve", url=url)
    if r.status_code in (401, 403, 404):
        raise ApiError("Son introuvable sur SoundCloud (supprimé, privé, ou lien incomplet)")
    r.raise_for_status()
    raw = r.json()
    if raw.get("kind") != "track":
        raise ApiError("Ce lien n'est pas celui d'un son (profil ou playlist ?)")
    return raw


def _sc_brief(raw: dict, known: dict) -> dict:
    user = raw.get("user") or {}
    artist, title = split_artist_title(raw.get("title") or "", raw)
    t = known.get(raw["id"])
    return {"id": raw["id"], "url": raw.get("permalink_url"), "title": title, "artist": artist,
            "uploader": user.get("username"),
            "duration": round((raw.get("full_duration") or raw.get("duration") or 0) / 1000, 1),
            "artwork": artwork(raw.get("artwork_url") or user.get("avatar_url"), "large"),
            "plays": raw.get("playback_count"), "created_at": raw.get("created_at"),
            "known": {"playlists": t.get("playlists") or [], "liked": bool(t.get("liked_at")),
                      "triage": bool(t.get("triage")), "manual": bool(t.get("manual")),
                      "local": bool(t.get("local_path"))} if t else None}


def api_sc_search(q: str) -> dict:
    """Recherche de sons sur SoundCloud, ou résolution d'un lien collé."""
    q = (q or "").strip()[:200]
    if not q:
        return {"results": []}
    sc = SoundCloud()
    with LOCK:
        known = {t["id"]: t for t in load_lib()["tracks"]}
    if _looks_like_url(q):
        return {"results": [_sc_brief(_resolve_track(sc, q), known)], "by_link": True}
    if re.match(r"(https?://|www\.)", q, re.I):
        raise ApiError("Ce n'est pas un lien SoundCloud : colle le lien du son sur soundcloud.com, ou tape son titre")
    r = sc.get("/search/tracks", q=q, limit=15, linked_partitioning=1)
    r.raise_for_status()
    raws = [x for x in r.json().get("collection", []) if x.get("kind") == "track" and x.get("id")]
    return {"results": [_sc_brief(x, known) for x in raws]}


def _fetch_cover(t: dict, cfg: dict) -> str | None:
    url = t.get("artwork_url")
    if not url:
        return None
    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    Path(cfg["covers_dir"]).mkdir(parents=True, exist_ok=True)
    ext = Path(up.urlparse(url).path).suffix.lower() or ".jpg"
    dest = unique_path(Path(cfg["covers_dir"]) / (make_basename(t, cfg) + ext))
    dest.write_bytes(r.content)
    return str(dest)


def api_adopt(body: dict) -> dict:
    """{id | url, path?, member?, mode: "link" | "import"} : ajoute un son SoundCloud à ta liste (hors playlists),
    puis lie le fichier de ton dossier de sons (mode link) ou importe celui de l'Inbox (mode import)."""
    require_idle()
    cfg = load_config()
    sc = SoundCloud()
    if body.get("url"):
        raw = _resolve_track(sc, body["url"])
    else:
        r = sc.get("/tracks", ids=str(int(body["id"])))
        r.raise_for_status()
        raw = next((x for x in r.json() if x.get("id") == int(body["id"])), None)
        if not raw:
            raise ApiError("Son introuvable sur SoundCloud")
    cache = read_json(LINKS_PATH, {})
    entry = build_entry(raw, None, cfg, lambda u: inspect_link(u, cache, sc.s))  # hors du verrou : réseau
    write_json(LINKS_PATH, cache)
    with LOCK:
        lib = load_lib()
        t = next((x for x in lib["tracks"] if x["id"] == raw["id"]), None)
        new = t is None
        if new:
            t = entry
            lib["tracks"].append(t)
        t["manual"], t["manual_at"], t["removed"] = True, t.get("manual_at") or now_iso(), False
        derive(t)
        save_lib(lib)
    label = f"{t['artist']} - {t['title']}" if t.get("artist") else t["title"]
    log(f"Ajouté à la main : {label}" + ("" if new else " (déjà connu)"))
    res = {"ok": True, "id": t["id"], "title": label, "new": new, "in_playlists": bool(t.get("playlists"))}
    if body.get("path"):  # le fichier : erreurs remontées telles quelles (le son reste ajouté)
        if body.get("mode") == "import":
            res.update(api_import({"id": t["id"], "path": body["path"], "member": body.get("member")}))
        else:
            api_link({"id": t["id"], "path": body["path"]})
    with LOCK:
        lib = load_lib()
        t = find_track(lib, raw["id"])
        if not t.get("cover_path") and (cfg.get("download_covers") == "all" or t.get("local_path")):
            try:
                t["cover_path"] = _fetch_cover(t, cfg)
                save_lib(lib)
            except Exception as e:
                log(f"  ✗ cover {t['name']} : {e}")
    return res
