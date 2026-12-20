"""Serveur web local (127.0.0.1) : l'interface (dossier ui/), l'API JSON et l'audio du lecteur."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import socket
import struct
import threading
import urllib.parse as up
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

from . import __version__
from .core import (
    ApiError, AUDIO_EXT, IMG_EXT, LIB_PATH, LOG, RES, SYNC_STATE, load_config, load_lib, log, norm_path, within
)
from .audio import pcm_layout, swap_pcm, waveform
from .sync import start_sync
from . import analysis
from .inbox import api_candidates, api_inbox
from .api import (
    api_build_aiff, api_clean_orphans, api_ignore_file, api_import, api_key_passage, api_key_passages, api_library,
    api_link, api_playlists, api_rekordbox, api_reveal, api_track, api_write_tags, api_grid, api_segment,
    api_dedupe_versions, api_dup_distinct, api_unfile_remixes, api_version_mix, api_not_version
)
from .adopt import api_adopt, api_sc_search
from .hors_sc import (api_create as api_hors_sc_create, api_link_sc as api_hors_sc_link,
                      api_prefill as api_hors_sc_prefill, api_remove as api_hors_sc_remove,
                      api_update as api_hors_sc_update)
from .rbimport import api_rekordbox_import
from .settings import api_pick_folder, api_pick_image, api_settings_get, api_settings_save, api_token


UI_DIR = RES / "ui"  # interface : index.html, css/, js/
UI_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}


def ui_file(url_path: str) -> Path | None:
    """Fichier de l'interface (dossier ui/) demandé par la page ; jamais en dehors de ce dossier."""
    p = UI_DIR / (up.unquote(url_path).lstrip("/") or "index.html")
    if p.suffix.lower() in UI_TYPES and p.is_file() and within(p, [UI_DIR]):
        return p
    return None


_COVERS_CACHE: tuple = (None, frozenset())


def _stored_covers() -> frozenset:
    """Pochettes enregistrées dans la bibliothèque. On continue de les servir même si le dossier des covers
    a changé depuis : sinon leur ancien chemin sort des dossiers autorisés et l'interface les affiche cassées."""
    global _COVERS_CACHE
    try:
        st = LIB_PATH.stat()
    except OSError:
        return frozenset()
    stamp = (st.st_mtime_ns, st.st_size)
    if _COVERS_CACHE[0] != stamp:
        try:
            paths = frozenset(norm_path(t["cover_path"]) for t in load_lib()["tracks"] if t.get("cover_path"))
        except (OSError, ValueError, TypeError):
            paths = frozenset()
        _COVERS_CACHE = (stamp, paths)
    return _COVERS_CACHE[1]


class Handler(BaseHTTPRequestHandler):
    server_version = "Wavhunt/" + __version__

    def log_message(self, *_a):
        pass

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _send(self, code: int, body: bytes, ctype: str, headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            return self.send_error(403)
        u = up.urlparse(self.path)
        q = up.parse_qs(u.query)
        try:
            if u.path == "/api/settings":
                return self._json(api_settings_get())
            if u.path == "/api/library":
                return self._json(api_library())
            if u.path == "/api/inbox":
                return self._json(api_inbox(float(q["since"][0]) if q.get("since") else None))
            if u.path == "/api/peaks":  # forme d'onde du lecteur, tous formats ; None si refusé ou illisible
                cfg = load_config()
                p = Path(q.get("path", [""])[0])
                ok = (p.suffix.lower() in AUDIO_EXT and p.is_file()
                      and within(p, [cfg["tracks_dir"], *cfg["inbox_dirs"]]))
                return self._json({"peaks": waveform(p) if ok else None})
            if u.path == "/api/key-passages":
                return self._json(api_key_passages(int(q["id"][0]), q.get("path", [""])[0] or None))
            if u.path == "/api/segment":  # extrait audio (ou son entier) pour l'éditeur de grille (+ durée totale du fichier)
                whole = q.get("whole", ["0"])[0] in ("1", "true", "oui")
                wav, total = api_segment(int(q["id"][0]), float(q.get("start", ["0"])[0]),
                                         float(q.get("dur", ["24"])[0]), whole=whole,
                                         path=q.get("path", [""])[0] or None)
                return self._send(200, wav, "audio/wav", {"X-Duration": f"{total:.3f}"})
            if u.path == "/api/candidates":
                return self._json(api_candidates(int(q["id"][0])))
            if u.path == "/api/sc-search":
                return self._json(api_sc_search(q.get("q", [""])[0]))
            if u.path == "/api/status":
                return self._json({**SYNC_STATE, "log": LOG[-300:], "keys": analysis.status()})
            if u.path == "/media":
                return self._media(q.get("path", [""])[0])
            f = ui_file(u.path)
            if f:
                return self._send(200, f.read_bytes(), UI_TYPES[f.suffix.lower()])
            self.send_error(404)
        except ApiError as e:
            self._json({"error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            log(f"✗ {u.path} : {e}")
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-HQ") != "1":
            return self.send_error(403)
        u = up.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            routes = {"/api/settings": api_settings_save, "/api/token": api_token, "/api/pick-folder": api_pick_folder,
                      "/api/track": api_track, "/api/link": api_link, "/api/import": api_import,
                      "/api/reveal": api_reveal, "/api/rekordbox": api_rekordbox, "/api/adopt": api_adopt,
                      "/api/tags": api_write_tags, "/api/aiff-folder": api_build_aiff,
                      "/api/ignore-file": api_ignore_file, "/api/key-passage": api_key_passage,
                      "/api/clean-orphans": api_clean_orphans, "/api/grid": api_grid,
                      "/api/rekordbox-import": api_rekordbox_import, "/api/dedupe-versions": api_dedupe_versions,
                      "/api/dup-distinct": api_dup_distinct, "/api/unfile-remixes": api_unfile_remixes,
                      "/api/version-mix": api_version_mix, "/api/not-version": api_not_version,
                      "/api/hors-sc-prefill": api_hors_sc_prefill, "/api/hors-sc": api_hors_sc_create,
                      "/api/hors-sc-update": api_hors_sc_update, "/api/hors-sc-remove": api_hors_sc_remove,
                      "/api/hors-sc-link": api_hors_sc_link, "/api/pick-image": api_pick_image}
            if u.path == "/api/playlists":  # modifie config.json puis relance une synchro
                res = api_playlists(body)
                start_sync(bool(body.get("download", True)))
                return self._json(res)
            if u.path == "/api/sync":
                ok = start_sync(bool(body.get("download", True)), bool(body.get("covers", True)))
                return self._json({"ok": ok, "running": True})
            if u.path in routes:
                return self._json(routes[u.path](body))
            self.send_error(404)
        except ApiError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            log(f"✗ {u.path} : {e}")
            self._json({"error": str(e)}, 500)

    def _media(self, path: str):
        cfg = load_config()
        p = Path(path) if path else None
        roots = [cfg["tracks_dir"], cfg["covers_dir"], *cfg["inbox_dirs"]]
        if not p or not p.is_file() or not (within(p, roots) or norm_path(p) in _stored_covers()):
            return self.send_error(404)
        if p.suffix.lower() in (".aif", ".aiff"):
            return self._media_aiff(p)
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                return self.end_headers()
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if p.suffix.lower() in IMG_EXT:
            self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(1 << 16, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _media_aiff(self, p: Path):
        """Le lecteur intégré (Chromium) ne lit pas l'AIFF : on le sert en WAV, à la volée (en-tête WAV + échantillons
        remis dans l'ordre WAV), avec les requêtes partielles (Range) pour pouvoir se déplacer dans le son."""
        L = pcm_layout(p)
        if not L or L["float"] or L["bits"] not in (16, 24):
            return self.send_error(415)
        ch, bits, align, bs = L["channels"], L["bits"], L["align"], L["bits"] // 8
        data_len = L["data_size"] // align * align
        rate = round(L["rate"])
        header = (b"RIFF" + struct.pack("<I", 36 + data_len) + b"WAVE"
                  + b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * align, align, bits)
                  + b"data" + struct.pack("<I", data_len))
        size = len(header) + data_len
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                return self.end_headers()
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        pos = start
        if pos < len(header):
            self.wfile.write(header[pos:end + 1])
            pos = len(header)
        if pos > end:
            return
        rel, stop = pos - len(header), end - len(header) + 1  # [rel, stop[ dans les données
        aligned = rel // bs * bs  # on lit à partir d'un début d'échantillon pour pouvoir remettre les octets dans l'ordre
        with open(p, "rb") as f:
            f.seek(L["data_off"] + aligned)
            cur, first = aligned, True
            while cur < stop:
                n = min(bs * 32768, (stop - cur + bs - 1) // bs * bs)
                buf = f.read(n)
                if not buf:
                    break
                buf = buf[:len(buf) // bs * bs]
                if L["endian"] == ">":
                    buf = swap_pcm(buf, bits)
                chunk = buf[(rel - aligned) if first else 0:stop - cur]
                first = False
                self.wfile.write(chunk)
                cur += len(buf)


class Server(ThreadingHTTPServer):
    """Sous Windows, SO_REUSEADDR laisse deux serveurs écouter le même port (et se voler les requêtes) :
    on y réserve le port en exclusivité pour qu'une 2e instance le voie occupé."""
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port: int, open_browser: bool = True):
    httpd = Server(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    log(f"Interface : {url}  (Ctrl+C pour arrêter)")
    if load_config().get("sync_on_start"):
        start_sync(download=True)
    else:
        analysis.start()  # tonalités des fichiers pas encore analysés (la synchro la lance à sa fin)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def start_server(port: int):
    """Démarre l'API en arrière-plan. Renvoie (serveur ou None si une instance tourne déjà, url)."""
    try:
        httpd = Server(("127.0.0.1", port), Handler)
    except OSError:
        url = f"http://127.0.0.1:{port}/"
        try:  # le port est pris : est-ce déjà Wavhunt ? on s'y branche
            requests.get(url + "api/status", timeout=2).raise_for_status()
            log("Wavhunt tourne déjà : nouvelle fenêtre sur l'instance existante")
            return None, url
        except Exception:  # port pris par autre chose : on en prend un libre
            httpd = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"
