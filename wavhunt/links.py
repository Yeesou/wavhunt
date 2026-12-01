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
    (r"hardstyle\.com/(?:[a-z]{2}/)?(?:tracks|releases|albums)/", "Hardstyle.com", "store"),
    (r"hardtunes\.com/(?:[a-z]{2}/)?(?:albums|tracks|releases)/", "Hardtunes", "store"),
    # fichier posté tel quel par l'artiste (description SoundCloud, Buy it) : DL direct, sans gate
    (r"dropbox\.com/(?:s|scl|sh)/", "Dropbox", "direct"),
    (r"drive\.google\.com/(?:file|drive|uc)", "Google Drive", "direct"),
    (r"wetransfer\.com/downloads/|(?<![\w.])we\.tl/", "WeTransfer", "direct"),
    (r"mega\.(?:nz|io)/(?:file|folder|#)", "Mega", "direct"),
    (r"mediafire\.com/(?:file|folder)/", "MediaFire", "direct"),
    (r"swisstransfer\.com/d/", "SwissTransfer", "direct"),
    (r"itunes\.apple\.com|music\.apple\.com/.*[?&]app=itunes", "iTunes", "store_lossy"),
    (r"amazon\.[a-z.]+/(?:dp|music|.*/dp)/", "Amazon", "store_lossy"),
    (r"open\.spotify\.com/(?:intl-[a-z]+/)?(?:track|album)/", "Spotify", "stream"),
    (r"music\.apple\.com/", "Apple Music", "stream"),
    (r"deezer\.com/(?:[a-z]{2}/)?(?:track|album)/", "Deezer", "stream"),
    (r"youtube\.com/watch|youtu\.be/", "YouTube", "stream"),
    (r"tidal\.com/(?:browse/)?(?:track|album)/", "Tidal", "stream"),
]
KIND_RANK = {"direct": 0, "gate": 0, "store": 1, "store_lossy": 2, "stream": 3, "other": 4}
FREE_KINDS = ("direct", "gate")
SMART_DOMAINS = ("lnk.to", "ffm.to", "idm.fm", "fanlink.tv", "fanlink.to", "found.ee", "smarturl.it", "orcd.co",
                 "song.link", "odesli.co", "push.fm", "li.sten.to", "bfan.link", "too.fm", "linktr.ee", "lnk.bio",
                 "distrokid.com", "hypeddit.com/link",
                 # liens raccourcis : on suit la redirection, souvent vers une des pages ci-dessus
                 "bit.ly", "bitly.com", "tinyurl.com", "t.ly", "shorturl.at", "rebrand.ly", "ow.ly", "cutt.ly")
LINK_VERSION = 2  # change quand l'analyse des liens change : le cache est refait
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


def is_smart(url: str) -> bool:
    """Lien multi-plateformes (Linkfire, FanLink…) ou raccourci (bit.ly…) : il faut le visiter pour savoir où il mène."""
    p = up.urlparse(url)
    return any(d in (p.netloc.lower().removeprefix("www.") + p.path) for d in SMART_DOMAINS)


def _smart_services(html: str, page_url: str) -> list[dict]:
    """Services d'une page multi-plateformes. Les liens directs vers un fichier (Dropbox…) n'en sont pas tirés :
    sur ces pages, ils sont souvent derrière la gate (follow, pre-save) qu'on ne contourne pas."""
    host = up.urlparse(page_url).netloc.lower().removeprefix("www.")
    text = html.replace("\\/", "/")
    svcs = [s for s in _services_in(text) if s["kind"] != "direct" and up.urlparse(s["url"]).netloc.lower() != host]
    # Linkfire (*.lnk.to) : bouton « Free Download » = page de déblocage (suivre sur Spotify, YouTube…) -> gate
    for name, typ, u in re.findall(r'"serviceName":"([^"]+)","serviceType":"([^"]+)"[^{}]*?"url":"([^"]+)"', text):
        u = u.encode().decode("unicode_escape") if "\\u" in u else u
        if typ == "download" and not service_of(u) and "itunes" not in name.lower() and "amazon" not in name.lower():
            svcs.append({"name": "Free Download (Linkfire)", "url": u, "kind": "gate"})
    seen, out = set(), []
    for s in sorted(svcs, key=lambda s: KIND_RANK[s["kind"]]):
        if s["name"] not in seen:
            seen.add(s["name"])
            out.append(s)
    return out


def inspect_link(url: str, cache: dict, session) -> dict:
    """Où mène un lien (Buy it ou description). Ne visite que les gates (pour savoir si elles sont en ligne) et les
    liens multi-plateformes ou raccourcis (pour lister les stores et les free DL). Bandcamp/Beatport ne sont pas
    visités (protection anti-bot)."""
    direct = service_of(url)
    smart = is_smart(url)
    if direct and direct["kind"] != "gate" and not smart:
        return {"kind": direct["kind"], "services": [direct], "alive": None}
    if not direct and not smart:
        return {"kind": "other", "services": [], "alive": None}
    ttl = LINK_TTL["gate" if direct else "smart"]
    c = cache.get(url)
    if c and time.time() - c.get("ts", 0) < ttl and c.get("v") == LINK_VERSION:
        return c
    info = {"ts": time.time(), "alive": None, "v": LINK_VERSION}
    try:
        r = session.get(url, timeout=20, allow_redirects=True)
        dead = r.status_code in (404, 410) or up.urlparse(r.url).path in ("", "/")
        info["alive"] = not dead
        final = service_of(r.url) if r.url != url else None
        if direct:
            info.update(kind="gate", services=[direct])
        elif final and final["kind"] != "direct":  # raccourci qui mène droit à un store ou une gate
            info.update(kind=final["kind"], services=[final])
        else:
            svcs = _smart_services(r.text, r.url)
            info.update(kind=svcs[0]["kind"] if svcs else "other", services=svcs)
    except Exception as e:
        info.update(kind="gate" if direct else "other", services=[direct] if direct else [], error=str(e))
        info["ts"] = time.time() - ttl + 3600  # on réessaie dans 1 h
    cache[url] = info
    return info


# ── prix des boutiques ──────────────────────────────────────────────────────────────────────────────────────────
# Lu dans la page publique de la boutique (ou l'API publique d'Apple). Beatport n'est pas lu : son site bloque les
# programmes et son API demande un jeton qui n'est pas destiné aux applis tierces.
PRICE_TTL = 7 * 86400
PRICE_VERSION = 1


def _num(s: str) -> float:
    return float(s.replace(" ", "").replace(" ", "").replace(",", "."))


def price_text(p: dict | None) -> str:
    if not p:
        return ""
    if p.get("free"):
        return "prix libre (0 €)"
    a = f"{p['amount']:.2f}".replace(".", ",")
    cur = {"EUR": f"{a} €", "USD": f"{a} $", "GBP": f"{a} £"}.get(p.get("currency") or "", f"{a} {p.get('currency') or ''}".strip())
    return ("dès " if p.get("from") else "") + cur


def _price_bandcamp(url: str, session) -> dict | None:
    import html as _html
    import json
    t = session.get(url, timeout=20).text
    m = re.search(r'data-tralbum="([^"]+)"', t)
    if not m:
        return None
    d = json.loads(_html.unescape(m.group(1)))
    cur = d.get("current") or {}
    if cur.get("minimum_price") is None:
        return None
    c = re.search(r'"priceCurrency"\s*:\s*"([A-Z]{3})"', t) or re.search(r'buyItemExtra[^>]*>\s*([A-Z]{3})', t)
    amount = float(cur["minimum_price"])
    return {"amount": amount, "currency": c.group(1) if c else None, "free": amount == 0,
            "from": bool(cur.get("set_price")) and amount > 0, "what": "album" if d.get("item_type") == "album" else "son"}


def _price_hardstyle(url: str, session) -> dict | None:
    m = re.search(r"Prices from\s*(?:&euro;|€)\s*([\d.,]+)", session.get(url, timeout=20).text)
    return {"amount": _num(m.group(1)), "currency": "EUR", "from": True, "what": "son"} if m else None


def _price_hardtunes(url: str, session) -> dict | None:
    t = session.get(url, timeout=20).text
    m = re.search(r'value="wav"[^>]*data-subtext="(?:&euro;|€)\s*([\d.,]+)"', t)
    return {"amount": _num(m.group(1)), "currency": "EUR", "what": "sortie", "format": "WAV"} if m else None


def _price_itunes(url: str, session) -> dict | None:
    q = up.parse_qs(up.urlparse(url).query)
    ids = q.get("i") or re.findall(r"/(?:id)?(\d{6,})(?:[/?]|$)", up.urlparse(url).path)[-1:]
    if not ids:
        return None
    r = session.get("https://itunes.apple.com/lookup", params={"id": ids[0], "country": "FR"}, timeout=20).json()
    for x in r.get("results") or []:
        amount = x.get("trackPrice") if x.get("trackPrice") is not None else x.get("collectionPrice")
        if amount is not None and amount >= 0:
            return {"amount": float(amount), "currency": x.get("currency"), "what": "son" if x.get("trackPrice") else "album",
                    "format": "AAC"}
    return None


_PRICE_READERS = {"Bandcamp": _price_bandcamp, "Hardstyle.com": _price_hardstyle, "Hardtunes": _price_hardtunes,
                  "iTunes": _price_itunes}


def fetch_price(url: str, cache: dict, session) -> dict | None:
    """Prix d'un lien de boutique ({'amount', 'currency', 'free', 'from', 'what'}), gardé une semaine ; None si la
    boutique ne le donne pas (Beatport) ou si la page n'a pas pu être lue."""
    svc = service_of(url)
    reader = _PRICE_READERS.get((svc or {}).get("name"))
    if not reader:
        return None
    key = "price:" + url
    c = cache.get(key)
    if c and c.get("v") == PRICE_VERSION and time.time() - c.get("ts", 0) < PRICE_TTL:
        return c.get("price")
    try:
        price = reader(url, session)
        ts = time.time()
    except Exception:
        price, ts = None, time.time() - PRICE_TTL + 3600  # on réessaie dans 1 h
    cache[key] = {"ts": ts, "v": PRICE_VERSION, "price": price}
    return price


def add_prices(entries: list[dict], cache: dict, session) -> int:
    """Ajoute le prix aux liens de boutique des sons à acheter (« price » dans chaque store). Un Bandcamp à prix
    libre (0 € possible) devient un free DL. Renvoie le nombre de prix trouvés."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [t for t in entries if not t.get("local_path") and t.get("acquire") in ("buy", "free_gate")]
    urls = list(dict.fromkeys(s["url"] for t in todo for s in t.get("stores") or []
                              if s.get("kind") in ("store", "store_lossy") and s.get("name") in _PRICE_READERS))
    with ThreadPoolExecutor(6) as ex:
        prices = dict(zip(urls, ex.map(lambda u: fetch_price(u, cache, session), urls)))
    for t in todo:
        for s in t.get("stores") or []:
            if prices.get(s["url"]):
                s["price"] = {**prices[s["url"]], "text": price_text(prices[s["url"]])}
        main = next((s for s in t.get("stores") or [] if s["url"] == t.get("acquire_url")), None)
        if t.get("acquire") == "buy" and main and (main.get("price") or {}).get("free"):
            t.update(acquire="free_gate", acquire_note="Bandcamp · prix libre : mets 0")
    return sum(1 for p in prices.values() if p)


def description_links(raw: dict) -> list[str]:
    """Liens de la description à visiter (multi-plateformes, raccourcis) : la synchro les inspecte avec les Buy it."""
    text = (raw.get("description") or "").replace("\\/", "/").replace("&amp;", "&")
    urls = [u.rstrip(".,;!»") for u in re.findall(r"https?://[^\s\"'<>\\)]+", text)]
    return list(dict.fromkeys(u for u in urls if is_smart(u) and not service_of(u)))[:6]


def description_services(raw: dict, link_info=None) -> list[dict]:
    """Free DL et stores trouvés dans la description, y compris derrière ses liens multi-plateformes."""
    svcs = _services_in(raw.get("description") or "")
    for u in description_links(raw):
        li = link_info(u) if link_info else None
        svcs += (li or {}).get("services") or []
    seen, out = set(), []
    for s in sorted(svcs, key=lambda s: KIND_RANK[s["kind"]]):
        if s["url"] not in seen:
            seen.add(s["url"])
            out.append(s)
    return out


def classify(raw: dict, link_info=None) -> dict:
    """Décide comment récupérer un son : bouton Download SC, lien Buy it (gate/store/stream), puis la description
    (liens directs, et ce que cachent ses liens multi-plateformes) quand le Buy it ne donne pas de fichier."""
    out = _classify_buy_it(raw, link_info)
    if out["acquire"] in ("sc_download", "free_gate"):
        return out
    desc = description_services(raw, link_info)
    free = [s for s in desc if s["kind"] in FREE_KINDS]
    store = [s for s in desc if s["kind"] == "store"]
    weak = out["acquire"] == "none" or (out["acquire"] == "buy" and out["acquire_note"] and "lossy" in out["acquire_note"])
    if free:
        what = "lien direct" if free[0]["kind"] == "direct" else "free DL"
        out.update(acquire="free_gate", acquire_url=free[0]["url"], link_alive=None,
                   acquire_note=f"{what} ({free[0]['name']}) trouvé dans la description")
    elif store and weak:
        out.update(acquire="buy", acquire_url=store[0]["url"], link_alive=None,
                   acquire_note=f"en vente sur {store[0]['name']} (lien de la description)")
    elif desc and out["acquire"] == "none" and not out["acquire_note"]:
        names = ", ".join(dict.fromkeys(s["name"] for s in desc[:3]))
        out["acquire_note"] = f"description → {'streaming seulement' if desc[0]['kind'] == 'stream' else 'achat mp3/aac'} ({names})"
        if desc[0]["kind"] == "store_lossy":
            out.update(acquire="buy", acquire_url=desc[0]["url"])
    known = {s["url"] for s in out["stores"]}
    out["stores"] = out["stores"] + [s for s in desc if s["url"] not in known]
    return out


def _classify_buy_it(raw: dict, link_info=None) -> dict:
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
        best = svcs[0]["url"] if svcs and svcs[0]["kind"] in ("direct", "gate", "store", "store_lossy") else pu
        if kind in FREE_KINDS:
            out.update(acquire="free_gate", acquire_url=best,
                       acquire_note=f"lien direct ({svcs[0]['name']})" if kind == "direct" else None)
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
