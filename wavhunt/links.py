"""Liens « Buy it » : reconnaître le service (gate, store, stream) et choisir comment obtenir le son."""
from __future__ import annotations

import re
import time
import urllib.parse as up


# kind : gate (DL gratuit contre du support) > store (WAV/AIFF) > store_lossy (mp3/aac) > stream (écoute seule)
SERVICES = [
    (r"hypeddit\.com/(?!link/|about|blog|pricing|login|signup)[\w.-]+", "Hypeddit", "gate"),
    (r"droploud\.com/(?:track|gate)/", "Droploud", "gate"),
    (r"toneden\.io/[^/]+/post/", "ToneDen", "gate"),
    (r"fangate\.eu/tracks/", "Fangate", "gate"),
    (r"(?<![\w.])gate\.fm/", "Gate.fm", "gate"),
    (r"(?<![\w.])unlock\.to/", "Unlock", "gate"),
    (r"beatport\.com/(?:[a-z]{2}/)?(?:release|track|label)/", "Beatport", "store"),
    (r"bandcamp\.com", "Bandcamp", "store"),
    (r"traxsource\.com/(?:title|track)/", "Traxsource", "store"),
    (r"junodownload\.com/products/", "Juno", "store"),
    (r"itunes\.apple\.com|music\.apple\.com/.*[?&]app=itunes", "iTunes", "store_lossy"),
    (r"amazon\.[a-z.]+/(?:dp|music|.*/dp)/", "Amazon", "store_lossy"),
    (r"open\.spotify\.com/(?:intl-[a-z]+/)?(?:track|album)/", "Spotify", "stream"),
    (r"music\.apple\.com/", "Apple Music", "stream"),
    (r"deezer\.com/(?:[a-z]{2}/)?(?:track|album)/", "Deezer", "stream"),
    (r"youtube\.com/watch|youtu\.be/", "YouTube", "stream"),
    (r"tidal\.com/(?:browse/)?(?:track|album)/", "Tidal", "stream"),
]
KIND_RANK = {"gate": 0, "store": 1, "store_lossy": 2, "stream": 3, "other": 4}
SMART_DOMAINS = ("lnk.to", "ffm.to", "idm.fm", "fanlink.tv", "fanlink.to", "found.ee", "smarturl.it", "orcd.co",
                 "song.link", "odesli.co", "push.fm", "li.sten.to", "bfan.link", "too.fm", "linktr.ee", "lnk.bio",
                 "distrokid.com", "hypeddit.com/link")
LINK_TTL = {"gate": 2 * 86400, "smart": 30 * 86400}
_FREE_WORD = re.compile(r"\bfree\b|name\s*your\s*price|\bnyp\b|gratuit", re.I)


def service_of(url: str):
    for pat, name, kind in SERVICES:
        if re.search(pat, url, re.I):
            return {"name": name, "url": url, "kind": kind}
    return None


def _services_in(text: str) -> list[dict]:
    text = text.replace("\\/", "/").replace("&amp;", "&")
    found = {}
    for u in re.findall(r"https?://[^\s\"'<>\\)]+", text):
        s = service_of(u.rstrip(".,;!»"))
        if s:
            found.setdefault(s["name"], s)
    return sorted(found.values(), key=lambda s: KIND_RANK[s["kind"]])


def inspect_link(url: str, cache: dict, session) -> dict:
    """Où mène un lien Buy it. Ne visite que les gates (pour savoir si elles sont en ligne) et les liens
    multi-plateformes (pour lister les stores). Bandcamp/Beatport ne sont pas visités (protection anti-bot)."""
    host = up.urlparse(url).netloc.lower().removeprefix("www.")
    direct = service_of(url)
    smart = any(d in (host + up.urlparse(url).path) for d in SMART_DOMAINS)
    if direct and direct["kind"] != "gate" and not smart:
        return {"kind": direct["kind"], "services": [direct], "alive": None}
    if not direct and not smart:
        return {"kind": "other", "services": [], "alive": None}
    ttl = LINK_TTL["gate" if direct else "smart"]
    c = cache.get(url)
    if c and time.time() - c.get("ts", 0) < ttl:
        return c
    info = {"ts": time.time(), "alive": None}
    try:
        r = session.get(url, timeout=20, allow_redirects=True)
        dead = r.status_code in (404, 410) or up.urlparse(r.url).path in ("", "/")
        info["alive"] = not dead
        if direct:
            info.update(kind="gate", services=[direct])
        else:
            svcs = [s for s in _services_in(r.text) if up.urlparse(s["url"]).netloc.lower() != host]
            info.update(kind=svcs[0]["kind"] if svcs else "other", services=svcs)
    except Exception as e:
        info.update(kind="gate" if direct else "other", services=[direct] if direct else [], error=str(e))
        info["ts"] = time.time() - ttl + 3600  # on réessaie dans 1 h
    cache[url] = info
    return info


def classify(raw: dict, link_info=None) -> dict:
    """Décide comment récupérer un son : bouton Download SC, lien Buy it (gate/store/stream) ou description."""
    out = {"acquire": "none", "acquire_url": None, "acquire_note": None, "stores": [], "link_alive": None}
    if raw.get("downloadable") and raw.get("has_downloads_left"):
        return {**out, "acquire": "sc_download", "acquire_url": raw.get("permalink_url")}
    pu = raw.get("purchase_url") or ""
    free = bool(_FREE_WORD.search(raw.get("purchase_title") or ""))
    if pu:
        li = (link_info(pu) if link_info else None) or {"kind": (service_of(pu) or {}).get("kind", "other"),
                                                         "services": [s for s in [service_of(pu)] if s], "alive": None}
        svcs, kind = li.get("services") or [], li.get("kind", "other")
        out.update(stores=svcs, link_alive=li.get("alive"))
        best = svcs[0]["url"] if svcs and svcs[0]["kind"] in ("gate", "store", "store_lossy") else pu
        if kind == "gate":
            out.update(acquire="free_gate", acquire_url=best)
        elif kind == "store" and free and any(s["name"] == "Bandcamp" for s in svcs):
            out.update(acquire="free_gate", acquire_url=best, acquire_note="Bandcamp · name your price : mets 0")
        elif kind == "store":
            out.update(acquire="buy", acquire_url=best)
        elif kind == "store_lossy":
            out.update(acquire="buy", acquire_url=best, acquire_note="dispo seulement en lossy (iTunes / Amazon)")
        elif kind == "stream":
            names = ", ".join(s["name"] for s in svcs[:3])
            out.update(acquire="none", acquire_url=pu, acquire_note=f"Buy it → streaming seulement ({names})")
        else:
            out.update(acquire="free_gate" if free else "buy", acquire_url=pu)
        if out["acquire"] == "free_gate" and li.get("alive") is False:
            out["acquire_note"] = "la gate semble hors ligne (lien mort)"
        return out
    svcs = [s for s in _services_in(raw.get("description") or "") if s["kind"] in ("gate", "store")]
    if svcs:
        out.update(stores=svcs, acquire_url=svcs[0]["url"],
                   acquire="free_gate" if svcs[0]["kind"] == "gate" else "buy",
                   acquire_note="lien trouvé dans la description")
    return out
