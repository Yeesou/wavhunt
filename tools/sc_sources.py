#!/usr/bin/env python3
"""Trouver un fichier pour un son SoundCloud sans ripper son stream.

Trois etats possibles pour un son :
  - `downloadable` : l'artiste a active le bouton Download, l'API officielle donne le fichier original.
  - `MONETIZE` / `ALLOW` : le stream complet est public (avec ou sans pub) mais il n'y a pas de fichier.
    Le sauver serait du stream ripping, donc on ne le fait pas : on cherche la source d'origine
    (lien Buy it, gate, Bandcamp de l'artiste, copie downloadable, sortie commerciale).
  - `SNIP` / `BLOCK` : extrait de 30 s ou son retire / bloque. Meme logique, il faut une autre source.

Le script ne construit jamais d'URL de stream et ne telecharge que :
  - le fichier du bouton Download officiel (avec un token OAuth SoundCloud) ;
  - un lien direct vers un fichier (Dropbox, Drive, serveur de l'artiste...) trouve dans le Buy it
    ou la description, quand l'URL ou le Content-Type annonce un fichier audio.

Usage :
  python tools/sc_sources.py <url-soundcloud> [--download DOSSIER] [--json]
  python tools/sc_sources.py --library [--acquire sc_download] [--download DOSSIER] [--limit N] [--out sources.csv]

Le mode --library parcourt les sons de la bibliotheque Wavhunt qui n'ont pas de fichier local et
ecrit une ligne par son avec les pistes trouvees. Le cache est dans %TEMP%/wavhunt_sources.json.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse as up
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests

from wavhunt.audio import probe_audio
from wavhunt.core import AUDIO_EXT, TOKEN_PATH, UA, load_lib, load_token, safe_name, unique_path
from wavhunt.links import KIND_RANK, classify, inspect_link, service_of
from wavhunt.matching import norm
from wavhunt.soundcloud import SoundCloud

UA_HTML = UA
FILE_EXTS = AUDIO_EXT | {".zip"}
CACHE_PATH = Path(tempfile.gettempdir()) / "wavhunt_sources.json"


# ---------------------------------------------------------------- utilitaires

def sim(a: str, b: str) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    ta, tb = set(na.split()), set(nb.split())
    jac = len(ta & tb) / len(ta | tb)
    return max(jac, SequenceMatcher(None, na, nb).ratio())


def artist_sim(a: str, b: str) -> float:
    """Similarite de noms d'artiste : Jaccard sur les mots, pas de ratio caractere trop permissif
    (« Toxic King » ne doit pas matcher « Toxic Machinery »)."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    ta, tb = set(na.split()), set(nb.split())
    jac = len(ta & tb) / len(ta | tb)
    if na in nb or nb in na:
        jac = max(jac, 0.9)
    return jac


def state_of(raw: dict) -> tuple[str, str]:
    """(etat, explication). Ne regarde que les champs SoundCloud, aucun telechargement."""
    if raw.get("downloadable"):
        if raw.get("has_downloads_left", True):
            return "official", "Download button enabled by the artist"
        return "quota", "Download enabled but the artist's quota is exhausted"
    if raw.get("policy") == "BLOCK" or raw.get("streamable") is False:
        return "blocked", "Track removed, blocked or not streamable"
    if raw.get("policy") == "SNIP" or (raw.get("monetization_model") or "").startswith("SUB_"):
        return "paid", "Full stream is behind SoundCloud Go+ / a paywall"
    return "stream", "Full stream is public but there is no download: saving it would be stream ripping"


def artist_title(raw: dict) -> tuple[str, str]:
    pm = (raw.get("publisher_metadata") or {}).get("artist")
    artist = (pm or (raw.get("user") or {}).get("username") or "").strip()
    title = (raw.get("title") or "").strip()
    m = re.match(r"^(.+?)\s+[-–—|]\s+(.+)$", title)
    if m:
        return (m.group(1).strip(), m.group(2).strip())
    return artist, title


def content_name(cd: str | None, url: str) -> str:
    if cd:
        m = re.search(r"filename\*\s*=\s*(?:UTF-8'')?([^;]+)", cd, re.I)
        if m:
            return up.unquote(m.group(1).strip().strip('"'))
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
        if m:
            return m.group(1).strip()
    return up.unquote(up.urlparse(url).path.rsplit("/", 1)[-1]) or "track"


def audio_like(url: str, ctype: str, name: str) -> bool:
    ext = Path(name).suffix.lower()
    return ext in FILE_EXTS or (ctype or "").split(";")[0].strip() in (
        "audio/mpeg", "audio/wav", "audio/x-wav", "audio/aiff", "audio/x-aiff", "audio/flac",
        "audio/ogg", "audio/mp4", "application/zip", "application/x-zip-compressed",
    )


def fetch_html(session: requests.Session, url: str) -> str:
    """Page HTML avec repli sur curl : Bandcamp sert un challenge JavaScript aux clients Python
    (empreinte TLS), alors que curl recoit la vraie page. Si curl manque, on renvoie ce qu'on a."""
    text = ""
    try:
        r = session.get(url, timeout=25, headers={"User-Agent": UA_HTML,
                                                  "Accept": "text/html,application/xhtml+xml"})
        text = r.text or ""
        if "Client Challenge" not in text and len(text) > 5000:
            return text
    except Exception:
        pass
    curl = shutil.which("curl")
    if curl:
        try:
            p = subprocess.run([curl, "-sL", "--compressed", "--max-time", "25", "-A", UA_HTML, url],
                               capture_output=True, text=True, errors="replace", timeout=30)
            if p.stdout and len(p.stdout) > len(text):
                return p.stdout
        except Exception:
            pass
    return text


def folder_like(url: str) -> bool:
    """Lien de dossier partage (Dropbox / Google Drive) : plusieurs fichiers, pas une piste unique."""
    p = up.urlparse(url)
    host = p.netloc.lower()
    if host.endswith("dropbox.com") and ("/scl/fo/" in p.path or p.path.startswith("/sh/")):
        return True
    return host == "drive.google.com" and "/drive/folders/" in p.path


def direct_url(url: str) -> str:
    """Transforme les liens de partage Dropbox / Google Drive en lien de telechargement direct."""
    p = up.urlparse(url)
    host = p.netloc.lower()
    if host.endswith("dropbox.com"):
        q = up.parse_qs(p.query)
        q["dl"] = ["1"]
        return up.urlunparse(p._replace(query=up.urlencode(q, doseq=True)))
    if host == "drive.google.com":
        m = re.search(r"/file/d/([^/]+)", p.path)
        if m:
            return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
    return url


def fetch_file(session: requests.Session, url: str, dest_dir: Path, stem: str) -> dict:
    """Telecharge un fichier audio/zip verifie. Ne suit que des liens directs deja valides."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    with session.get(url, stream=True, timeout=90, allow_redirects=True,
                     headers={"User-Agent": UA_HTML}) as r:
        r.raise_for_status()
        name = content_name(r.headers.get("Content-Disposition"), r.url)
        ctype = r.headers.get("Content-Type", "")
        if not audio_like(r.url, ctype, name):
            raise RuntimeError(f"pas un fichier audio (Content-Type {ctype or '?'}) : {r.url}")
        ext = Path(name).suffix.lower()
        if ext not in FILE_EXTS:
            ext = {"audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
                   "audio/aiff": ".aiff", "audio/x-aiff": ".aiff", "audio/flac": ".flac",
                   "audio/ogg": ".ogg", "audio/mp4": ".m4a",
                   "application/zip": ".zip", "application/x-zip-compressed": ".zip"}.get(
                       ctype.split(";")[0].strip(), ".bin")
        dest = unique_path(dest_dir / (safe_name(stem) + ext))
        tmp = dest.with_name(dest.name + ".part")
        n = 0
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1 << 16):
                fh.write(chunk)
                n += len(chunk)
        if n == 0:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("fichier vide")
        os.replace(tmp, dest)
    info = {"path": str(dest), "bytes": n, "content_type": ctype, "name": name}
    if dest.suffix.lower() in AUDIO_EXT:
        info.update(probe_audio(dest))
    return info


# ---------------------------------------------------------------- routes

def official_download(sc: SoundCloud, raw: dict, dest_dir: Path) -> dict:
    if not sc.token:
        return {"ok": False,
                "error": f"no SoundCloud OAuth token. Paste the oauth_token cookie from soundcloud.com into {TOKEN_PATH} "
                         f"or set SC_OAUTH_TOKEN"}
    url, err = sc.download_url(raw["id"])
    if not url:
        return {"ok": False, "error": err}
    artist, title = artist_title(raw)
    try:
        return {"ok": True, **fetch_file(sc.s, url, dest_dir, f"{artist} - {title}")}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def purchase_links(raw: dict, session: requests.Session, cache: dict) -> list[dict]:
    """Liens Buy it / description : service, et lien direct vers un fichier si c'en est un."""
    urls = []
    if raw.get("purchase_url"):
        urls.append(raw["purchase_url"])
    text = raw.get("description") or ""
    urls += [u.rstrip(".,;!»)") for u in re.findall(r"https?://[^\s\"'<>\\)]+", text.replace("\\/", "/"))]
    out, seen = [], set()
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        svc = service_of(u)
        info = {"url": u, "service": svc["name"] if svc else None, "kind": svc["kind"] if svc else "other"}
        if folder_like(u):
            info["folder"] = True
        try:
            li = inspect_link(u, cache, session) if (svc is None or svc["kind"] == "gate"
                                                    or "lnk.to" in u or "fanlink" in u or "ffm.to" in u) else None
            if li:
                info["alive"] = li.get("alive")
                info["services"] = [s["url"] for s in li.get("services") or []]
                info["kind"] = li.get("kind") or info["kind"]
        except Exception as e:
            info["error"] = str(e)
        d = direct_url(u)
        if d != u or Path(up.urlparse(u).path).suffix.lower() in FILE_EXTS:
            info["direct"] = d
        out.append(info)
    return sorted(out, key=lambda x: KIND_RANK.get(x.get("kind"), 4))


def artist_store(raw: dict, sc: SoundCloud, session: requests.Session) -> dict:
    """Cherche le Bandcamp de l'artiste a partir des liens de ses autres sons, puis dans sa page /music."""
    uid = (raw.get("user") or {}).get("id")
    urls = set()
    if uid:
        try:
            prof = sc.get(f"/users/{uid}").json()
            for k in ("website", "description"):
                urls |= {u.rstrip(".,;!»)") for u in re.findall(r"https?://[^\s\"'<>\\)]+", prof.get(k) or "")}
            tracks = sc.get(f"/users/{uid}/tracks", limit=50, linked_partitioning=1).json()
            for t in tracks.get("collection", []):
                if t.get("purchase_url"):
                    urls.add(t["purchase_url"])
                urls |= {u.rstrip(".,;!»)") for u in re.findall(r"https?://[^\s\"'<>\\)]+",
                                                                t.get("description") or "")}
        except Exception:
            pass
    hosts = sorted({up.urlparse(u).netloc.lower() for u in urls if "bandcamp.com" in up.urlparse(u).netloc.lower()})
    found = []
    title = artist_title(raw)[1]
    for host in hosts:
        page = fetch_html(session, f"https://{host}/music")
        if "Client Challenge" in page or len(page) < 5000:
            found.append({"host": host, "error": "Bandcamp challenge (open the page in a browser)"})
            continue
        items = []
        m = re.search(r'data-client-items="([^"]+)"', page, re.S)
        if m:
            try:
                items = json.loads(html.unescape(m.group(1)))
            except ValueError:
                items = []
        if not items:  # ancienne page : liens de pistes + titres
            items = [{"title": t, "page_url": u} for u, t in
                     re.findall(r'href="(/track/[^"]+)"[^>]*>\s*([^<]{1,200})<', page)]
        # la grille JSON ne contient pas les sons d'albums : on ajoute tous les liens /track/ de la page
        have = {it.get("page_url") for it in items}
        for u in re.findall(r'href="(/track/[^"]+)"', page):
            if u not in have:
                items.append({"title": u.rsplit("/", 1)[-1].replace("-", " "), "page_url": u})
                have.add(u)
        hits = []
        for it in items:
            if sim(it.get("title") or "", title) >= 0.7:
                hits.append({"title": it.get("title"), "url": f"https://{host}{it.get('page_url', '')}"})
        page = None
        for h in hits[:3]:
            try:
                tr = fetch_html(session, h["url"])
                low = tr.lower()
                h["name_your_price"] = "name your price" in low
                h["buy"] = "buy digital" in low
                h["page_ok"] = "Client Challenge" not in tr and len(tr) > 5000
                if not page:
                    page = h
            except Exception:
                pass
        found.append({"host": host, "items": len(items), "hits": hits, "page": page})
    return {"hosts": hosts, "stores": found}


def mirrors(raw: dict, sc: SoundCloud) -> list[dict]:
    """Copies du meme son sur SoundCloud : celles avec Download officiel ou lien Buy it sont utiles.

    Un titre identique ne suffit pas (des milliers de sons s'appellent « I Love You ») : la duree doit
    coller a quelques secondes pres, sinon c'est un autre morceau. Les edits/reuploads Gardent la meme
    duree, donc ce filtre ne rate pas les copies utiles.
    """
    artist, title = artist_title(raw)
    target = (raw.get("full_duration") or raw.get("duration") or 0) / 1000
    tol = max(6.0, target * 0.04) if target else 0.0
    na, nt = norm(artist), norm(title)
    queries = [f"{artist} {title}", f"{title} {artist}"]
    seen, out = set(), []
    for q in queries:
        try:
            d = sc.get("/search/tracks", q=q, limit=50).json()
        except Exception:
            continue
        for c in d.get("collection", []):
            cid = c.get("id")
            if not cid or cid == raw.get("id") or cid in seen:
                continue
            seen.add(cid)
            ct = norm(c.get("title") or "")
            score = sim(c.get("title") or "", title)
            if score < 0.6:
                continue
            dur = round((c.get("full_duration") or c.get("duration") or 0) / 1000, 1)
            if target and (not dur or abs(dur - target) > tol):
                continue
            uploader = (c.get("user") or {}).get("username") or ""
            pub = ((c.get("publisher_metadata") or {}).get("artist")) or ""
            same_artist = max(artist_sim(uploader, artist), artist_sim(pub, artist))
            # le titre doit etre quasi identique, ou citer l'artiste : sinon c'est un autre morceau
            artist_in = bool(na and (na in ct or na in norm(uploader) or na in norm(pub)))
            if not (artist_in or score >= 0.9 or same_artist >= 0.6):
                continue
            st, why = state_of(c)
            out.append({
                "id": cid, "title": c.get("title"), "url": c.get("permalink_url"),
                "uploader": uploader, "score": round(score, 2),
                "same_artist": round(same_artist, 2),
                "state": st, "why": why, "downloadable": bool(c.get("downloadable")),
                "purchase_url": c.get("purchase_url"), "duration": dur,
            })
        time.sleep(0.25)
    out.sort(key=lambda x: (x["state"] != "official", not x["purchase_url"], -x["same_artist"],
                            -x["score"], abs(x["duration"] - target)))
    return out[:12]


def dsp_matches(raw: dict, session: requests.Session) -> dict:
    """Sortie commerciale (Deezer, iTunes) : ou acheter/ecouter legalement, avec l'ISRC si dispo."""
    artist, title = artist_title(raw)
    q = f"{artist} {title}".strip()
    out = {"deezer": [], "itunes": []}
    try:
        d = session.get("https://api.deezer.com/search", params={"q": q, "limit": 8}, timeout=25).json()
        for t in d.get("data", []):
            if sim(t.get("title") or "", title) >= 0.75 and artist_sim((t.get("artist") or {}).get("name") or "", artist) >= 0.5:
                out["deezer"].append({"title": t.get("title"), "artist": (t.get("artist") or {}).get("name"),
                                      "album": (t.get("album") or {}).get("title"), "isrc": t.get("isrc"),
                                      "url": t.get("link")})
    except Exception:
        pass
    try:
        d = session.get("https://itunes.apple.com/search",
                        params={"term": q, "entity": "song", "limit": 8, "country": "FR"}, timeout=25).json()
        for t in d.get("results", []):
            if sim(t.get("trackName") or "", title) >= 0.75 and artist_sim(t.get("artistName") or "", artist) >= 0.5:
                out["itunes"].append({"title": t.get("trackName"), "artist": t.get("artistName"),
                                      "album": t.get("collectionName"), "url": t.get("trackViewUrl")})
    except Exception:
        pass
    return out


def search_links(raw: dict) -> dict:
    artist, title = artist_title(raw)
    q = up.quote_plus(f"{artist} {title}")
    qa = up.quote_plus(artist)
    return {
        "Bandcamp": f"https://bandcamp.com/search?q={q}&item_type=t",
        "Beatport": f"https://www.beatport.com/search?q={q}",
        "Traxsource": f"https://www.traxsource.com/search?term={q}",
        "Juno": f"https://www.junodownload.com/search/?q={q}",
        "Qobuz": f"https://www.qobuz.com/fr-fr/search?q={q}",
        "Discogs": f"https://www.discogs.com/search/?q={q}&type=release",
        "Google": f"https://www.google.com/search?q={q}+bandcamp+OR+beatport+OR+%22free+download%22",
        "SoundCloud reuploads": f"https://soundcloud.com/search/sounds?q={q}",
        "Artist on Bandcamp": f"https://bandcamp.com/search?q={qa}&item_type=b",
    }


# ---------------------------------------------------------------- rapport

def build_report(url: str, sc: SoundCloud, session: requests.Session, deep: bool = True) -> dict:
    rep = {"input": url, "resolved": False}
    try:
        r = sc.get("/resolve", url=url)
        if r.status_code != 200:
            rep.update(unavailable=True, http=r.status_code)
            slug = up.urlparse(url).path.rsplit("/", 1)[-1].replace("-", " ")
            rep["search"] = search_links({"title": slug, "user": {"username": ""}})
            rep["mirrors"] = []
            return rep
        raw = r.json()
    except Exception as e:
        rep.update(error=str(e))
        return rep
    if raw.get("kind") != "track":
        rep.update(error=f"not a track ({raw.get('kind')})")
        return rep
    artist, title = artist_title(raw)
    st, why = state_of(raw)
    rep.update(resolved=True, id=raw.get("id"), title=raw.get("title"), artist=artist, track_title=title,
               url=raw.get("permalink_url"), duration=round((raw.get("full_duration") or raw.get("duration") or 0) / 1000, 1),
               state=st, state_why=why, policy=raw.get("policy"),
               monetization=raw.get("monetization_model"), downloadable=bool(raw.get("downloadable")))
    rep["purchase"] = purchase_links(raw, session, {})
    rep["mirrors"] = mirrors(raw, sc) if deep else []
    rep["dsp"] = dsp_matches(raw, session) if deep else {}
    rep["artist_store"] = artist_store(raw, sc, session) if deep else {}
    rep["search"] = search_links(raw)
    return rep


def print_report(rep: dict) -> None:
    if not rep.get("resolved"):
        print(f"Track: {rep.get('input')}")
        print("State: UNAVAILABLE (SoundCloud did not resolve this URL)")
        print(f"Reason: {rep.get('error') or rep.get('http')}")
        if rep.get("search"):
            print("\nTry:")
            for k, v in rep["search"].items():
                print(f"  {k}: {v}")
        return
    print(f"Track: {rep['artist']} - {rep['track_title']}")
    print(f"URL:   {rep['url']}  ({rep['duration']} s)")
    print(f"State: {rep['state'].upper()} - {rep['state_why']}")
    print(f"       policy={rep.get('policy')} monetization={rep.get('monetization')} downloadable={rep.get('downloadable')}")
    print("\nOfficial file:")
    if rep["state"] == "official":
        print("  YES - the artist enabled Download; run with --download to fetch the original file")
    else:
        print("  no")
    if rep.get("purchase"):
        print("\nBuy it / description links:")
        for p in rep["purchase"]:
            extra = f" -> {p['service']}" if p.get("service") else ""
            if p.get("folder"):
                extra += "  [shared folder: downloads as zip]" if p.get("direct") else "  [shared folder: open in a browser]"
            elif p.get("direct"):
                extra += "  [direct file]"
            print(f"  [{p.get('kind')}] {p['url']}{extra}")
            for s in p.get("services") or []:
                print(f"        {s}")
    if rep.get("artist_store", {}).get("stores"):
        print("\nArtist store (discovered from the artist's other tracks):")
        for s in rep["artist_store"]["stores"]:
            print(f"  {s['host']}  ({s.get('items', 0)} items)")
            for h in s.get("hits") or []:
                tags = []
                if h.get("name_your_price"):
                    tags.append("name your price: 0 gets the original file")
                elif h.get("buy"):
                    tags.append("paid download")
                print(f"    {h['url']}  {' · '.join(tags)}")
    if rep.get("mirrors"):
        print("\nSoundCloud copies:")
        for m in rep["mirrors"]:
            flag = "DOWNLOAD" if m["downloadable"] else m["state"]
            print(f"  [{flag}] {m['title']}  ({m['duration']} s, {m['score']})  by {m['uploader']}  {m['url']}")
            if m.get("purchase_url"):
                print(f"          Buy: {m['purchase_url']}")
    dsp = rep.get("dsp") or {}
    if dsp.get("deezer") or dsp.get("itunes"):
        print("\nCommercial release:")
        for d in dsp.get("deezer", [])[:3]:
            print(f"  Deezer: {d['artist']} - {d['title']} ({d.get('album')}) ISRC {d.get('isrc') or '?'}")
            print(f"          {d['url']}")
        for d in dsp.get("itunes", [])[:3]:
            print(f"  iTunes: {d['artist']} - {d['title']} ({d.get('album')})")
            print(f"          {d['url']}")
    print("\nSearch:")
    for k, v in rep.get("search", {}).items():
        print(f"  {k}: {v}")
    print("\nNo stream URL is ever built: Go+ / preview / removed streams cannot become a file without ripping.")


# ---------------------------------------------------------------- batch

def batch(limit: int | None, out_path: Path, refresh: bool, deep: bool = False,
          acquire: str | None = None, download_dir: Path | None = None) -> None:
    lib = load_lib()
    tracks = [t for t in lib.get("tracks", []) if not t.get("local_path") and t.get("url")]
    if acquire:
        tracks = [t for t in tracks if (t.get("acquire") or "") == acquire]
    tracks.sort(key=lambda t: (t.get("acquire") != "none", t.get("policy") != "SNIP", t.get("name") or ""))
    if limit:
        tracks = tracks[:limit]
    cache = {} if refresh else (json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {})
    sc = SoundCloud(load_token())
    session = sc.s
    rows = []
    for i, t in enumerate(tracks, 1):
        key = str(t.get("id"))
        raw = None
        if key in cache:
            row = dict(cache[key])
        else:
            print(f"[{i}/{len(tracks)}] {t.get('name')}", flush=True)
            try:
                raw = sc.get(f"/tracks/{t['id']}").json()
                if not raw.get("title"):
                    raise RuntimeError("track unavailable")
                rep = build_report(raw["permalink_url"], sc, session, deep=deep)
                ms = rep.get("mirrors") or mirrors(raw, sc)
                dsp = rep.get("dsp") or dsp_matches(raw, session)
                bc, bc_free = "", ""
                for store in (rep.get("artist_store") or {}).get("stores", []):
                    for h in store.get("hits") or []:
                        if not bc:
                            bc = h.get("url", "")
                        if h.get("name_your_price"):
                            bc, bc_free = h.get("url", ""), "nyp"
                            break
                row = {
                    "state": rep.get("state"), "purchase": (rep.get("purchase") or [{}])[0].get("url"),
                    "mirror_dl": next((m["url"] for m in ms if m["downloadable"]), ""),
                    "mirror_dl_by": next((m["uploader"] for m in ms if m["downloadable"]), ""),
                    "mirror_buy": next((m.get("purchase_url") for m in ms if m.get("purchase_url")), ""),
                    "mirror_count": len(ms),
                    "bandcamp": bc, "bandcamp_free": bc_free,
                    "deezer": (dsp.get("deezer") or [{}])[0].get("url", ""),
                    "isrc": (dsp.get("deezer") or [{}])[0].get("isrc", ""),
                    "itunes": (dsp.get("itunes") or [{}])[0].get("url", ""),
                }
            except Exception as e:
                row = {"state": "error", "error": str(e)}
            cache[key] = row
            CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            time.sleep(0.4)
        if download_dir and row.get("state") == "official" and not row.get("saved"):
            print(f"    download: {t.get('name')}", flush=True)
            try:
                if raw is None:
                    raw = sc.get(f"/tracks/{t['id']}").json()
                if not raw.get("id"):
                    raise RuntimeError("track unavailable")
                got = official_download(sc, raw, download_dir)
                row["saved"] = got.get("path", "") if got.get("ok") else ""
                row["save_error"] = "" if got.get("ok") else (got.get("error") or "download failed")
            except Exception as e:
                row["saved"], row["save_error"] = "", str(e)
            print(f"    {'saved: ' + row['saved'] if row['saved'] else 'failed: ' + row['save_error']}", flush=True)
            cache[key] = row
            CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        links = search_links({"title": t.get("name") or "", "user": {"username": t.get("artist") or ""}})
        rows.append({
            "id": t.get("id"), "artist": t.get("artist"), "title": t.get("name"),
            "policy": t.get("policy"), "duration": t.get("duration"), "url": t.get("url"),
            **{k: row.get(k, "") for k in ("state", "purchase", "mirror_dl", "mirror_dl_by", "mirror_buy",
                                           "mirror_count", "bandcamp", "bandcamp_free", "deezer", "isrc",
                                           "itunes", "saved", "save_error", "error")},
            **{f"search_{k.lower().replace(' ', '_')}": v for k, v in links.items()},
        })
    fields = list(rows[0].keys()) if rows else ["id"]
    with open(out_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"\n{len(rows)} tracks -> {out_path}")


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="Find a file source for a SoundCloud track without ripping its stream.")
    ap.add_argument("url", nargs="?", help="SoundCloud track URL")
    ap.add_argument("--download", metavar="DIR", help="download the official file or a direct link into DIR")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--library", action="store_true", help="scan Wavhunt's missing tracks")
    ap.add_argument("--limit", type=int, help="max tracks in --library mode")
    ap.add_argument("--out", default="sources.csv", help="CSV output for --library (default sources.csv)")
    ap.add_argument("--refresh", action="store_true", help="ignore the --library cache")
    ap.add_argument("--deep", action="store_true", help="with --library: also discover Bandcamp stores (slow)")
    ap.add_argument("--acquire", help="with --library: only tracks with this acquire mode (sc_download, buy, none)")
    a = ap.parse_args()

    if a.library:
        batch(a.limit, Path(a.out), a.refresh, a.deep, a.acquire,
              Path(a.download) if a.download else None)
        return 0
    if not a.url:
        ap.error("give a SoundCloud URL or --library")

    sc = SoundCloud(load_token())
    rep = build_report(a.url, sc, sc.s)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print_report(rep)

    if a.download:
        if not rep.get("resolved"):
            print("\nNothing to download.", file=sys.stderr)
            return 2
        raw = sc.get(f"/tracks/{rep['id']}").json()
        got = None
        if rep.get("state") == "official":
            got = official_download(sc, raw, Path(a.download))
        else:
            # un lien direct dans le Buy it / la description (pas Bandcamp, pas de stream)
            for p in rep.get("purchase") or []:
                if not p.get("direct"):
                    continue
                try:
                    artist, title = artist_title(raw)
                    got = {"ok": True, **fetch_file(sc.s, p["direct"], Path(a.download), f"{artist} - {title}")}
                    break
                except Exception as e:
                    print(f"  direct link failed: {e}", file=sys.stderr)
            if not got:
                # une copie SoundCloud avec Download active est un fichier partage par l'uploader
                m = next((m for m in rep.get("mirrors") or [] if m.get("downloadable")), None)
                if m:
                    got = official_download(sc, {"id": m["id"], "title": m["title"],
                                                 "user": {"username": m.get("uploader") or ""}},
                                            Path(a.download))
        if got and got.get("ok"):
            print(f"\nSaved: {got['path']} ({got['bytes']} bytes)")
            return 0
        print(f"\nNo download: {got.get('error') if got else 'no official/direct source'}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
