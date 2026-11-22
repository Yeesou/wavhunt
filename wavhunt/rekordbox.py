"""rekordbox : dossier AIFF à côté (copies prêtes à importer, originaux intacts) et export rekordbox.xml."""
from __future__ import annotations

import os
import re
import shutil
import urllib.parse as up
from pathlib import Path
from xml.sax.saxutils import quoteattr

from .core import log, norm_path, now_iso, within, xml_path
from .audio import can_aiff, probe_audio, wav_to_aiff
from .tags import cover_of, tag_file, track_files


def aiff_folder(cfg: dict) -> Path:
    """Dossier « prêt pour rekordbox » : à côté du dossier de sons (« <dossier> AIFF »), sauf réglage contraire."""
    return Path(cfg.get("aiff_dir") or f"{Path(cfg['tracks_dir'])} AIFF")


def mirror_track(t: dict, cfg: dict, taken: set | None = None) -> dict:
    """Copie les fichiers d'un son dans le dossier AIFF : WAV 16/24 bits → AIFF (même son, vérifié), autres formats
    copiés tels quels, puis titre, artiste, album et cover dans la copie. Les fichiers d'origine ne sont JAMAIS
    modifiés. Rien n'est refait si la copie est plus récente que l'original. `taken` : copies des autres sons."""
    out = {"converted": 0, "copied": 0, "uptodate": 0, "errors": 0}
    if not t.get("local_path"):
        return out
    d = aiff_folder(cfg)
    d.mkdir(parents=True, exist_ok=True)
    taken = taken or set()
    old, new = t.get("mirror") or {}, {}
    cover, mime = cover_of(t)
    for src_s, title in track_files(t):
        src = Path(src_s)
        if not src.is_file():
            continue
        conv = src.suffix.lower() == ".wav" and can_aiff(src)
        ext = ".aiff" if conv else src.suffix.lower()
        dest = Path(old[src_s]) if src_s in old else None
        if not dest or not within(dest, [d]) or dest.suffix.lower() != ext:
            dest, i = d / (src.stem + ext), 2
            while norm_path(dest) in taken or str(dest) in new.values():  # même nom qu'un autre son : on numérote
                dest, i = d / f"{src.stem} ({i}){ext}", i + 1
        new[src_s] = str(dest)
        if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
            out["uptodate"] += 1
            continue
        try:
            if conv:
                wav_to_aiff(src, dest)
            else:
                tmp = dest.with_name(f".{dest.name}.wavhunt.tmp")
                try:
                    shutil.copy2(src, tmp)
                    os.replace(tmp, dest)
                finally:
                    tmp.unlink(missing_ok=True)
            try:
                tag_file(dest, t, title, cover, mime)
            except Exception as e:
                if "mutagen" not in str(e):
                    log(f"  ⚠ tags {dest.name} : {e}")
            out["converted" if conv else "copied"] += 1
        except Exception as e:
            out["errors"] += 1
            log(f"  ✗ dossier AIFF, {src.name} : {e}")
    t["mirror"] = new
    return out


def mirror_taken(lib: dict, t: dict) -> set:
    return {norm_path(v) for o in lib["tracks"] if o is not t for v in (o.get("mirror") or {}).values()}


def mirror_all(lib: dict, cfg: dict) -> dict:
    total = {"converted": 0, "copied": 0, "uptodate": 0, "errors": 0}
    for t in lib["tracks"]:
        if t.get("local_path"):
            r = mirror_track(t, cfg, mirror_taken(lib, t))
            for k in total:
                total[k] += r[k]
    return total


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_KIND = {"wav": "WAV File", "mp3": "MP3 File", "aif": "AIFF File", "aiff": "AIFF File",
         "flac": "FLAC File", "m4a": "M4A File", "aac": "M4A File"}


def file_url(p: Path) -> str:
    # Windows : file://localhost/C:/… ; macOS / Linux : file://localhost/Users/… (sans double « / »)
    return "file://localhost/" + up.quote(p.resolve().as_posix().lstrip("/"), safe="/:")


def export_rekordbox(lib: dict, cfg: dict) -> Path:
    entries = [t for t in lib["tracks"] if t.get("local_path") and Path(t["local_path"]).exists()]
    q = lambda v: quoteattr(_CTRL.sub("", str(v if v is not None else "")))
    rows, ids = [], {}  # ids : son -> [TrackID de la version principale, puis des autres versions]
    for t in entries:
        files = [(Path(t["local_path"]), t.get("file") or {}, t.get("title"))]
        files += [(Path(p), probe_audio(Path(p), None, cfg["lq_kbps"]), Path(p).stem)
                  for p in t.get("alt_paths") or [] if Path(p).exists()]
        if cfg.get("aiff_enabled"):  # le dossier AIFF est ta bibliothèque rekordbox : on pointe vers ses copies
            mirror = t.get("mirror") or {}
            files = [(Path(mirror[str(pa)]), probe_audio(Path(mirror[str(pa)]), None, cfg["lq_kbps"]), nm)
                     if str(pa) in mirror and Path(mirror[str(pa)]).exists() else (pa, f, nm) for pa, f, nm in files]
        for path, f, name in files:
            key = len(rows) + 1
            ids.setdefault(t["id"], []).append(key)
            rows.append({
                # tous les attributs, dans l'ordre de l'export de rekordbox (les champs absents valent "" ou 0)
                "TrackID": key, "Name": name, "Artist": t.get("artist") or "", "Composer": "", "Album": "",
                "Grouping": "", "Genre": t.get("genre") or "", "Kind": _KIND.get(f.get("ext", ""), ""),
                "Size": f.get("size") or 0, "TotalTime": int(f.get("duration") or t.get("duration") or 0),
                "DiscNumber": 0, "TrackNumber": 0, "Year": int(y.group()) if (y := re.match(r"\d{4}", t.get("release_date") or "")) else 0,
                "AverageBpm": "0.00", "DateAdded": (t.get("first_seen") or now_iso())[:10],
                "BitRate": f.get("kbps") or 0, "SampleRate": f.get("sample_rate") or 0,
                "Comments": t.get("url") or "", "PlayCount": 0, "Rating": 0, "Location": file_url(path),
                "Remixer": "", "Tonality": "", "Label": t.get("label") or "", "Mix": "",
            })
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           '  <PRODUCT Name="rekordbox" Version="6.0.0" Company="AlphaTheta"/>',
           f'  <COLLECTION Entries="{len(rows)}">']
    out += ["    <TRACK " + " ".join(f"{k}={q(v)}" for k, v in r.items()) + "/>" for r in rows]
    out.append("  </COLLECTION>")
    pls = list(lib.get("playlists", []))
    if lib.get("likes"):  # seulement les likes que tu as en local
        pls.append(lib["likes"])
    manual = [t["id"] for t in lib["tracks"] if t.get("manual") and not t.get("playlists")]
    if manual:  # sons ajoutés à la main qui ne sont (plus) dans aucune playlist
        pls.append({"title": "hors playlists", "track_ids": manual})
    out += ["  <PLAYLISTS>", '    <NODE Type="0" Name="ROOT" Count="1">',
            f'      <NODE Type="0" Name={q(cfg["rekordbox_folder"])} Count="{len(pls)}">']
    for pl in pls:
        keys = [k for i in pl["track_ids"] for k in ids.get(i, [])]
        out.append(f'        <NODE Name={q(pl["title"])} Type="1" KeyType="0" Entries="{len(keys)}">')
        out += [f'          <TRACK Key="{k}"/>' for k in keys]
        out.append("        </NODE>")
    out += ["      </NODE>", "    </NODE>", "  </PLAYLISTS>", "</DJ_PLAYLISTS>", ""]
    path = xml_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return path
