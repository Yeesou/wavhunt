"""Client de l'API SoundCloud (api-v2) et nettoyage des liens SoundCloud."""
from __future__ import annotations

import re
import time
import urllib.parse as up

import requests

from .core import API, ApiError, CACHE_PATH, UA, read_json, write_json


class SoundCloud:
    def __init__(self, token: str | None = None):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.token = token
        c = read_json(CACHE_PATH, {})
        self.cid = c.get("client_id") if time.time() - c.get("ts", 0) < 3 * 86400 else None
        if not self.cid:
            self.cid = self._fetch_client_id()

    def _fetch_client_id(self) -> str:
        html = self.s.get("https://soundcloud.com/", timeout=20).text
        for src in reversed(re.findall(r'<script[^>]+src="([^"]+\.js)"', html)):
            m = re.search(r'client_id\s*:\s*"([0-9a-zA-Z]{32})"', self.s.get(src, timeout=20).text)
            if m:
                write_json(CACHE_PATH, {"client_id": m.group(1), "ts": time.time()})
                return m.group(1)
        raise RuntimeError("client_id SoundCloud introuvable (le site a peut-être changé)")

    def get(self, path: str, auth: bool = False, **params):
        r = None
        for attempt in range(2):
            headers = {"Authorization": f"OAuth {self.token}"} if auth and self.token else {}
            r = self.s.get(f"{API}{path}", params={**params, "client_id": self.cid}, headers=headers, timeout=30)
            if r.status_code in (401, 403) and attempt == 0 and not auth:
                self.cid = self._fetch_client_id()
                continue
            return r
        return r

    def playlist(self, url: str):
        r = self.get("/resolve", url=url)
        r.raise_for_status()
        pl = r.json()
        stubs = pl.get("tracks", [])
        ids = [t["id"] for t in stubs]
        full = {}
        for i in range(0, len(ids), 50):
            rr = self.get("/tracks", ids=",".join(map(str, ids[i:i + 50])))
            rr.raise_for_status()
            for t in rr.json():
                full[t["id"]] = t
        return pl, [full.get(t["id"], t) for t in stubs]

    def likes(self, url: str) -> list[tuple[str, dict]]:
        """Sons likés (publics) d'un profil : [(date du like, son)], du plus récent au plus ancien."""
        r = self.get("/resolve", url=re.sub(r"/likes/?$", "", url.rstrip("/")))
        r.raise_for_status()
        r = self.get(f"/users/{r.json()['id']}/track_likes", limit=200, linked_partitioning=1)
        r.raise_for_status()
        d, out = r.json(), []
        for _ in range(100):
            out += [(i.get("created_at"), i["track"]) for i in d.get("collection", []) if i.get("track")]
            if not d.get("next_href"):
                break
            r = self.s.get(d["next_href"], params={"client_id": self.cid}, timeout=30)
            r.raise_for_status()
            d = r.json()
        return out

    def download_url(self, track_id: int):
        if not self.token:
            return None, "pas de token SoundCloud"
        r = self.get(f"/tracks/{track_id}/download", auth=True)
        if r.status_code == 200:
            return r.json().get("redirectUri"), None
        if r.status_code == 401:
            return None, "token refusé (expiré ?)"
        return None, f"HTTP {r.status_code}"


def artwork(url: str | None, size: str) -> str | None:
    if not url:
        return None
    return re.sub(r"-(large|t\d+x\d+|crop|original|small|badge|tiny|mini)\.", f"-{size}.", url)


def clean_sc_url(url: str, session) -> str:
    """Normalise un lien SoundCloud collé (lien de partage, mobile, on.soundcloud.com, ?si=…)."""
    url = (url or "").strip()
    if not re.match(r"https?://", url, re.I):
        url = "https://" + url
    p = up.urlparse(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host == "on.soundcloud.com":  # lien court de l'appli mobile
        p = up.urlparse(session.get(url, timeout=20, allow_redirects=True).url)
        host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host != "soundcloud.com":
        raise ApiError("Ce n'est pas un lien SoundCloud")
    return "https://soundcloud.com" + p.path.rstrip("/")
