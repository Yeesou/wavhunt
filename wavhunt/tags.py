"""Tags dans les fichiers (titre, artiste, album, tonalité, cover…), pour rekordbox, Serato ou Traktor. Le commentaire
porte la page du son (SoundCloud, ou lien d'origine d'un son hors SoundCloud). read_tags lit, sans rien écrire, ce que
les tags d'un fichier disent du son (fiche d'un son hors SoundCloud pré-remplie).

Un tag n'est écrit que là où il manque (tag_file : un titre, un artiste… déjà là restent). Seuls remplacent une
valeur : la tonalité et le BPM corrigés à la main (set_key_tag, set_bpm_tag), et le titre quand le nom d'une version
change (nom de mix saisi ou remis à la devinette : retitle), seulement s'il vaut l'ancien nom écrit par Wavhunt."""
from __future__ import annotations

import base64
import os
import re
import shutil
import functools
import struct
from pathlib import Path

from .core import FILE_LOCK, log, norm_path, within
from .audio import open_audio, wav_info
from .library import page_url
from . import keys, versions


def _one_at_a_time(f):
    """Écriture dans un fichier audio : sous FILE_LOCK (voir core), jamais en même temps qu'une copie AIFF."""
    @functools.wraps(f)
    def run(*a, **kw):
        with FILE_LOCK:
            return f(*a, **kw)
    return run


# Les WAV / AIFF des gates n'ont souvent aucun tag : rekordbox (Explorateur, collection, clé USB), Serato ou Traktor
# affichent alors des titres vides, même quand le rekordbox.xml est bon (rekordbox relit les tags du fichier).
# On ajoute un tag ID3v2.3 dans un chunk « id3 » (WAV) ou « ID3 » (AIFF) à la FIN du fichier, comme Mp3tag ou Kid3 :
# le son n'est pas réécrit, seule la taille dans l'en-tête change. Un tag ID3 existant est seulement complété
# (complete_id3) ; pour les WAV, rekordbox lit le bloc RIFF INFO, écrit aussi (write_wav_info).


def _id3_frame(fid: str, data: bytes) -> bytes:
    return fid.encode() + struct.pack(">I", len(data)) + b"\x00\x00" + data


def _id3_text(fid: str, text: str) -> bytes:
    try:
        return _id3_frame(fid, b"\x00" + text.encode("latin-1"))
    except UnicodeEncodeError:  # accents hors latin-1, Ø, caractères japonais… : UTF-16 avec BOM
        return _id3_frame(fid, b"\x01" + text.encode("utf-16"))


def id3v23(title: str, artist: str, genre=None, label=None, url=None, cover: bytes | None = None,
           cover_mime: str = "image/jpeg", album=None, key=None, bpm=None) -> bytes:
    frames = b"".join(_id3_text(fid, str(v)) for fid, v in
                      (("TIT2", title), ("TPE1", artist), ("TALB", album), ("TCON", genre), ("TPUB", label),
                       ("TKEY", key), ("TBPM", bpm)) if v)
    if url:
        frames += _id3_frame("COMM", b"\x00eng\x00" + url.encode("latin-1", "replace"))
    if cover:
        frames += _id3_frame("APIC", b"\x00" + cover_mime.encode() + b"\x00\x03\x00" + cover)
    n = len(frames)
    return b"ID3\x03\x00\x00" + bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F]) + frames


def _chunks(path: Path) -> dict | None:
    """Structure d'un WAV (RIFF, petit-boutiste) ou AIFF (FORM, gros-boutiste) : liste des chunks."""
    total = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
            kind, fmt = "wav", "<I"
        elif head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
            kind, fmt = "aiff", ">I"
        else:
            return None
        declared = struct.unpack(fmt, head[4:8])[0] + 8
        pos, ids = 12, []
        while pos + 8 <= min(declared, total):
            f.seek(pos)
            h = f.read(8)
            size = struct.unpack(fmt, h[4:])[0]
            ids.append(h[:4])
            pos += 8 + size + (size & 1)
    return {"kind": kind, "fmt": fmt, "ids": ids, "end": pos, "declared": declared, "total": total}


def write_file_tag(path: Path, tag: bytes) -> str:
    """Ajoute le tag à un WAV/AIFF. Renvoie "ok", "already" (déjà un tag ID3), "unsupported" (autre format)
    ou "odd" (structure inhabituelle : on ne touche pas)."""
    info = _chunks(path)
    if not info:
        return "unsupported"
    if any(i.strip().upper() in (b"ID3", b"ID32") for i in info["ids"]):
        return "already"
    total, fmt = info["total"], info["fmt"]
    if info["declared"] not in (total, total + 1) or info["end"] not in (total, total + 1):
        return "odd"
    before = (wav_info(path) or {}).get("duration") if info["kind"] == "wav" else None
    with open(path, "r+b") as f:
        f.seek(4)
        old_header = f.read(4)
        try:
            f.seek(total)
            if info["end"] == total + 1:  # dernier chunk de taille impaire sans octet de bourrage
                f.write(b"\x00")
            f.write((b"id3 " if info["kind"] == "wav" else b"ID3 ") + struct.pack(fmt, len(tag))
                    + tag + (b"\x00" if len(tag) & 1 else b""))
            new_total = f.tell()
            f.seek(4)
            f.write(struct.pack(fmt, new_total - 8))
            f.flush()
            check = _chunks(path)
            if not check or check["end"] != new_total or info["kind"] == "wav" and (wav_info(path) or {}).get("duration") != before:
                raise OSError("vérification après écriture ratée")
        except Exception:  # on remet le fichier exactement comme avant
            f.truncate(total)
            f.seek(4)
            f.write(old_header)
            raise
    return "ok"


# Pour les WAV, rekordbox (et Windows) lisent le bloc RIFF « LIST/INFO », pas le tag ID3 : sans INAM / IART, le son
# s'affiche avec son nom de fichier. (rekordbox n'affiche pas non plus les pochettes intégrées aux WAV : pour les
# covers, il faut de l'AIFF ou du MP3.) Les valeurs sont écrites en UTF-8, comme le font les logiciels récents.
INFO_FIELDS = ((b"INAM", "title"), (b"IART", "artist"), (b"IPRD", "album"), (b"IGNR", "genre"), (b"ICMT", "url"))


def _riff_walk(f, total: int):
    """Chunks d'un WAV ouvert (`f`, fichier ou membre de zip, de `total` octets) : ([(id, position, taille, type de
    LIST)], fin calculée, taille déclarée), ou None si ce n'est pas un WAV."""
    f.seek(0)
    head = f.read(12)
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    declared = struct.unpack("<I", head[4:8])[0] + 8
    chunks, pos = [], 12
    while pos + 8 <= min(declared, total):
        f.seek(pos)
        h = f.read(8)
        n = struct.unpack("<I", h[4:])[0]
        chunks.append((h[:4], pos, n, f.read(4) if h[:4] == b"LIST" else b""))
        pos += 8 + n + (n & 1)
    return chunks, pos, declared


def _riff_layout(p: Path):
    """Chunks d'un WAV : [(id, position, taille, type de LIST)], fin calculée, taille déclarée, taille réelle."""
    total = p.stat().st_size
    with open(p, "rb") as f:
        lay = _riff_walk(f, total)
    return (*lay, total) if lay else None


def _info_entries(f, chunk) -> list[tuple[bytes, bytes]]:
    """Entrées (clé, valeur brute) du bloc LIST/INFO `chunk` (un élément de _riff_walk) d'un WAV ouvert."""
    _, off, n, _ = chunk
    f.seek(off + 12)
    body, q, out = f.read(n - 4), 0, []
    while q + 8 <= len(body):
        k, m = body[q:q + 4], struct.unpack("<I", body[q + 4:q + 8])[0]
        out.append((k, body[q + 8:q + 8 + m]))
        q += 8 + m + (m & 1)
    return out


def _info_chunk(entries: list) -> bytes:
    body = b"INFO" + b"".join(k + struct.pack("<I", len(v)) + v + (b"\x00" if len(v) & 1 else b"") for k, v in entries)
    return b"LIST" + struct.pack("<I", len(body)) + body + (b"\x00" if len(body) & 1 else b"")


def _info_text(v: bytes) -> str:
    """Valeur d'un champ INFO en texte : UTF-8 (ce qu'écrit Wavhunt), sinon Latin-1 (vieux logiciels)."""
    v = v.strip(b"\x00 \r\n\t")
    try:
        return v.decode("utf-8").strip()
    except UnicodeDecodeError:
        return v.decode("latin-1").strip()


def write_wav_info(p: Path, want: dict, replace=()) -> str:
    """Complète le bloc LIST/INFO d'un WAV (titre, artiste, album, genre, commentaire) sans toucher au son.
    `replace` : champs (b"INAM"…) réécrits même s'ils sont déjà remplis (retitle). "ok", "already" (rien ne manque),
    "unsupported" ou "odd" (structure inhabituelle : on ne touche pas)."""
    lay = _riff_layout(p)
    if not lay:
        return "unsupported"
    chunks, end, declared, total = lay
    if declared not in (total, total + 1) or end not in (total, total + 1):
        return "odd"
    data_i = next((i for i, c in enumerate(chunks) if c[0] == b"data"), None)
    info_i = next((i for i, c in enumerate(chunks) if c[0] == b"LIST" and c[3] == b"INFO"), None)
    if data_i is None:
        return "odd"
    existing = []
    if info_i is not None:
        with open(p, "rb") as f:
            existing = _info_entries(f, chunks[info_i])
    have = {k for k, v in existing if v.strip(b"\x00 \r\n\t") and k not in replace}
    adds = [(k, str(want[key]).encode("utf-8") + b"\x00") for k, key in INFO_FIELDS if want.get(key) and k not in have]
    if not adds:
        return "already"
    keys = {k for k, _ in adds}
    new_info = _info_chunk([(k, v) for k, v in existing if k not in keys] + adds)
    before = (wav_info(p) or {}).get("duration")

    def check(path, expect_total):
        lay2 = _riff_layout(path)
        return (lay2 and lay2[1] in (expect_total, expect_total + 1) and (wav_info(path) or {}).get("duration") == before
                and any(c[0] == b"LIST" and c[3] == b"INFO" for c in lay2[0]))

    if info_i is None or info_i > data_i:
        # bloc INFO absent, ou rangé après l'audio : on ne réécrit que la fin du fichier (l'audio ne bouge pas)
        start = total if info_i is None else chunks[info_i][1]
        with open(p, "r+b") as f:
            f.seek(4)
            old_header = f.read(4)
            f.seek(start)
            old_tail = f.read()
            rest = b"" if info_i is None else old_tail[8 + chunks[info_i][2] + (chunks[info_i][2] & 1):]
            pad = b"\x00" if end == total + 1 and info_i is None else b""
            try:
                f.seek(start)
                f.write(pad + new_info + rest)
                f.truncate()
                new_total = f.tell()
                f.seek(4)
                f.write(struct.pack("<I", new_total - 8))
                f.flush()
                if not check(p, new_total):
                    raise OSError("vérification après écriture ratée")
            except Exception:
                f.seek(start)
                f.write(old_tail)
                f.truncate()
                f.seek(4)
                f.write(old_header)
                raise
        return "ok"
    # bloc INFO rangé avant l'audio : il faut décaler l'audio → réécriture complète sur une copie vérifiée
    if shutil.disk_usage(p.parent).free < total + 50_000_000:
        raise OSError("plus assez de place sur le disque pour écrire sans risque")
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    try:
        with open(p, "rb") as src, open(tmp, "wb") as dst:
            dst.write(b"RIFF\x00\x00\x00\x00WAVE")
            for i, (cid, off, n, _) in enumerate(chunks):
                if i == info_i:
                    dst.write(new_info)
                    continue
                src.seek(off)
                remaining = 8 + n
                while remaining:
                    buf = src.read(min(remaining, 1 << 20))
                    if not buf:
                        break
                    dst.write(buf)
                    remaining -= len(buf)
                if n & 1:
                    dst.write(b"\x00")
            new_total = dst.tell()
            dst.seek(4)
            dst.write(struct.pack("<I", new_total - 8))
        if not check(tmp, new_total):
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return "ok"


def _mp4_save(p: Path, edit) -> None:
    """Applique edit(tags) à une copie vérifiée d'un fichier MP4 (m4a), puis remplace l'original."""
    from mutagen.mp4 import MP4
    f = MP4(p)
    before = (f.info.length, f.info.sample_rate)
    if shutil.disk_usage(p.parent).free < p.stat().st_size + 50_000_000:
        raise OSError("plus assez de place sur le disque pour écrire sans risque")
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = MP4(tmp)
        if g.tags is None:
            g.add_tags()
        edit(g.tags)
        g.save()
        h = MP4(tmp)
        if abs(h.info.length - before[0]) > 0.5 or h.info.sample_rate != before[1]:
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def complete_mp4(p: Path, want: dict, cover: tuple | None, mime: str) -> str:
    """Complète les tags d'un m4a/mp4 (titre, artiste, album, genre, label, lien, tonalité, BPM, cover) seulement
    là où ils manquent, sans toucher au reste. "ok", "already" ; lève une exception en cas d'erreur."""
    try:
        from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
    except ImportError:
        raise RuntimeError("module mutagen manquant : python -m pip install -r requirements.txt")
    f = MP4(p)
    tags = f.tags or {}
    has = lambda atom: any(str(x).strip() for x in (tags.get(atom) or []))
    has_free = lambda atom: any(bytes(x).strip() for x in (tags.get(atom) or []))
    key_atom, label_atom = "----:com.apple.iTunes:initialkey", "----:com.apple.iTunes:LABEL"
    if not ((want["title"] and not has("\xa9nam")) or (want["artist"] and not has("\xa9ART"))
            or (want["album"] and not has("\xa9alb")) or (want.get("genre") and not has("\xa9gen"))
            or (want.get("label") and not has_free(label_atom)) or (want["url"] and not has("\xa9cmt"))
            or (want.get("key") and not has_free(key_atom)) or (want.get("bpm") and not has("tmpo"))
            or (cover and not tags.get("covr"))):
        return "already"

    def edit(t):
        for atom, k in (("\xa9nam", "title"), ("\xa9ART", "artist"), ("\xa9alb", "album"),
                        ("\xa9gen", "genre"), ("\xa9cmt", "url")):
            if want.get(k) and not any(str(x).strip() for x in (t.get(atom) or [])):
                t[atom] = [str(want[k])]
        if want.get("label") and not any(bytes(x).strip() for x in (t.get(label_atom) or [])):
            t[label_atom] = [MP4FreeForm(str(want["label"]).encode("utf-8"))]
        if want.get("key") and not any(bytes(x).strip() for x in (t.get(key_atom) or [])):
            t[key_atom] = [MP4FreeForm(str(want["key"]).encode("utf-8"))]
        if want.get("bpm") and not t.get("tmpo"):
            try:
                t["tmpo"] = [int(round(float(want["bpm"])))]
            except (TypeError, ValueError):
                pass
        if cover and not t.get("covr"):
            fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            t["covr"] = [MP4Cover(cover, imageformat=fmt)]

    _mp4_save(p, edit)
    return "ok"


def complete_id3(p: Path, want: dict, cover: tuple | None) -> str:
    """Fichier qui a déjà un tag ID3 (MP3, ou WAV/AIFF avec chunk id3) : complète titre, artiste, genre, label,
    commentaire, tonalité et cover s'ils manquent, sans toucher au reste (cues Serato, BPM…). Rien n'est modifié si
    titre, artiste, tonalité et cover sont déjà là. Écrit sur une copie vérifiée, puis remplace l'original."""
    try:
        import mutagen
        from mutagen.id3 import APIC, COMM, TALB, TBPM, TCON, TIT2, TKEY, TPE1, TPUB
    except ImportError:
        raise RuntimeError("module mutagen manquant : python -m pip install -r requirements.txt")
    f = mutagen.File(p)
    if f is None or not hasattr(f, "add_tags"):
        return "unsupported"
    tags = f.tags
    filled = lambda fid: bool(tags) and any(str(x).strip() for fr in tags.getall(fid) for x in getattr(fr, "text", []))
    if not ((want["title"] and not filled("TIT2")) or (want["artist"] and not filled("TPE1"))
            or (want["album"] and not filled("TALB")) or (want.get("key") and not filled("TKEY"))
            or (want.get("bpm") and not filled("TBPM")) or (cover and not (tags and tags.getall("APIC")))):
        return "already"
    before = (f.info.length, getattr(f.info, "sample_rate", None))
    if shutil.disk_usage(p.parent).free < p.stat().st_size + 50_000_000:
        raise OSError("plus assez de place sur le disque pour écrire sans risque")
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = mutagen.File(tmp)
        version = 4 if g.tags is not None and g.tags.version[:2] == (2, 4) else 3  # on garde v2.4 ; sinon v2.3
        if g.tags is None:
            g.add_tags()
        t = g.tags
        has = lambda fid: any(str(x).strip() for fr in t.getall(fid) for x in getattr(fr, "text", []))
        for fid, cls, key in (("TIT2", TIT2, "title"), ("TPE1", TPE1, "artist"), ("TALB", TALB, "album"),
                              ("TCON", TCON, "genre"), ("TPUB", TPUB, "label"), ("TKEY", TKEY, "key"),
                              ("TBPM", TBPM, "bpm")):
            if want.get(key) and not has(fid):
                t.add(cls(encoding=1, text=[str(want[key])]))
        if want["url"] and not any(c.desc == "" and any(str(x).strip() for x in c.text) for c in t.getall("COMM")):
            t.add(COMM(encoding=1, lang="eng", desc="", text=[want["url"]]))
        if cover and not t.getall("APIC"):
            t.add(APIC(encoding=0, mime=cover[1], type=3, desc="", data=cover[0]))
        g.save(v2_version=version)
        h = mutagen.File(tmp)
        if (abs(h.info.length - before[0]) > 0.5 or getattr(h.info, "sample_rate", None) != before[1]
                or not h.tags or (want["title"] and not h.tags.getall("TIT2"))):
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)  # échoue proprement si le fichier est ouvert ailleurs (lecture dans rekordbox…)
    finally:
        tmp.unlink(missing_ok=True)
    return "ok"


def cover_of(t: dict) -> tuple:
    cp = Path(t["cover_path"]) if t.get("cover_path") else None
    if cp and cp.is_file() and cp.suffix.lower() in (".jpg", ".jpeg", ".png") and cp.stat().st_size < 2_000_000:
        return cp.read_bytes(), "image/png" if cp.suffix.lower() == ".png" else "image/jpeg"
    return None, "image/jpeg"


TAGGABLE = (".wav", ".aif", ".aiff", ".mp3", ".m4a", ".mp4")  # formats que tag_file sait compléter


@_one_at_a_time
def tag_file(p: Path, t: dict, title, cover, mime, key: str | None = None, bpm: str | None = None) -> str:
    """Complète les tags d'un fichier (WAV, AIFF, MP3, m4a) : "ok", "already", "unsupported" ou "odd". Lève une
    exception en cas d'erreur. `key` : tonalité en notation classique (Am, F#m…), écrite dans TKEY (MP3/WAV/AIFF) ou
    « initialkey » (m4a) si le fichier n'en a pas déjà une ; `bpm` : BPM, dans TBPM ou « tmpo » s'il n'y en a pas."""
    ext = p.suffix.lower()
    if ext not in TAGGABLE:
        return "unsupported"  # flac, opus… : pas encore géré
    artist = t.get("artist") or ""
    # album = titre (usage des singles) : sinon les lecteurs rangent tout dans un même « album inconnu »
    # et n'affichent qu'une seule pochette pour tous les sons
    want = {"title": title or p.stem, "artist": artist, "album": title or p.stem, "genre": t.get("genre"),
            "label": t.get("label"), "url": page_url(t), "key": key, "bpm": bpm}
    if ext in (".m4a", ".mp4"):
        return complete_mp4(p, want, cover, mime)
    # WAV : bloc INFO d'abord (c'est lui que lisent rekordbox et Windows), puis le tag ID3 (Serato, Traktor…)
    r_info = write_wav_info(p, want) if ext == ".wav" else "already"
    r = "already"
    if ext != ".mp3":  # WAV/AIFF sans aucun tag ID3 : ajout rapide à la fin du fichier
        r = write_file_tag(p, id3v23(want["title"], artist, want["genre"], want["label"], want["url"],
                                     cover, mime, album=want["album"], key=key, bpm=bpm))
    if r == "already":  # tag existant : on complète ce qui manque
        r = complete_id3(p, want, (cover, mime) if cover else None)
    return "ok" if "ok" in (r, r_info) else r


def _retitle_id3(p: Path, old: str, new: str, found: list) -> bool:
    """TIT2 d'un tag ID3 (MP3, chunk id3 d'un WAV ou d'un AIFF) remplacé par `new` s'il vaut `old` (voir retitle).
    Ajoute le titre lu à `found`. Écrit sur une copie vérifiée, puis remplace l'original."""
    import mutagen
    from mutagen.id3 import TIT2
    f = mutagen.File(p)
    if f is None or f.tags is None or not hasattr(f.tags, "getall"):
        return False
    cur = " ".join(str(x) for fr in f.tags.getall("TIT2") for x in fr.text).strip()
    found.append(cur)
    if cur != old:
        return False
    before = (f.info.length, getattr(f.info, "sample_rate", None))
    if shutil.disk_usage(p.parent).free < p.stat().st_size + 50_000_000:
        raise OSError("plus assez de place sur le disque pour écrire sans risque")
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = mutagen.File(tmp)
        version = 4 if g.tags.version[:2] == (2, 4) else 3
        g.tags.delall("TIT2")
        g.tags.add(TIT2(encoding=1, text=[new]))
        g.save(v2_version=version)
        h = mutagen.File(tmp)
        if (abs(h.info.length - before[0]) > 0.5 or getattr(h.info, "sample_rate", None) != before[1]
                or [str(x) for fr in h.tags.getall("TIT2") for x in fr.text] != [new]):
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)  # échoue proprement si le fichier est ouvert ailleurs (lecture dans rekordbox…)
    finally:
        tmp.unlink(missing_ok=True)
    return True


@_one_at_a_time
def retitle(p: Path, old: str | None, new: str | None) -> str:
    """Le nom affiché d'une version a changé (nom de mix saisi ou remis à la devinette : api.api_version_mix) : le
    titre déjà écrit dans le fichier `p` suit, seulement là où il vaut l'ancien nom `old` (celui que Wavhunt y a
    écrit) : TIT2 (MP3, tag ID3 d'un WAV ou d'un AIFF), INAM du bloc INFO d'un WAV (celui que lit rekordbox), ©nam
    d'un m4a. Un titre que tu as mis toi-même reste ; un titre vide n'est pas touché ici, tag_file le complète comme
    tout tag. Rien d'autre ne change (l'album reste). "ok" (titre remplacé), "kept" (un titre à toi, gardé), "same"
    (rien à changer) ou "unsupported" (FLAC, Opus… : jamais tagués). Écrit sur une copie vérifiée (bloc INFO : comme
    write_wav_info) ; lève une exception si le fichier est verrouillé."""
    ext = p.suffix.lower()
    if ext not in TAGGABLE:
        return "unsupported"
    if not old or not new or old == new:
        return "same"
    found, replaced = [], False  # titres lus (un par emplacement) ; l'un d'eux a été remplacé
    if ext in (".m4a", ".mp4"):
        from mutagen.mp4 import MP4
        cur = " ".join(str(x) for x in (MP4(p).tags or {}).get("\xa9nam") or []).strip()
        found.append(cur)
        if cur == old:
            def edit(mp4_tags):
                mp4_tags["\xa9nam"] = [new]
            _mp4_save(p, edit)
            replaced = True
    else:
        if ext == ".wav":
            lay = _riff_layout(p)
            info = next((c for c in lay[0] if c[0] == b"LIST" and c[3] == b"INFO"), None) if lay else None
            with open(p, "rb") as f:
                cur = next((_info_text(v) for k, v in _info_entries(f, info) if k == b"INAM"), "") if info else ""
            found.append(cur)
            if cur == old:
                replaced = write_wav_info(p, {"title": new}, replace={b"INAM"}) == "ok"
        replaced = _retitle_id3(p, old, new, found) or replaced
    if replaced:
        return "ok"
    return "kept" if any(x and x != new for x in found) else "same"


def _retag_id3(p: Path, old_title, new_title, old_artist, new_artist, t_ch: bool, a_ch: bool) -> bool:
    """TIT2, TALB et TPE1 d'un tag ID3 remplacés quand ils valent l'ancienne valeur (voir retag). Écrit sur une copie
    vérifiée, puis remplace l'original."""
    import mutagen
    from mutagen.id3 import TALB, TIT2, TPE1
    f = mutagen.File(p)
    if f is None or f.tags is None or not hasattr(f.tags, "getall"):
        return False
    cur = lambda fid: " ".join(str(x) for fr in f.tags.getall(fid) for x in fr.text).strip()  # noqa: E731
    changes = {}
    if t_ch and cur("TIT2") == old_title:
        changes["TIT2"] = (TIT2, new_title)
    if t_ch and cur("TALB") == old_title:
        changes["TALB"] = (TALB, new_title)
    if a_ch and cur("TPE1") == old_artist:
        changes["TPE1"] = (TPE1, new_artist)
    if not changes:
        return False
    before = (f.info.length, getattr(f.info, "sample_rate", None))
    if shutil.disk_usage(p.parent).free < p.stat().st_size + 50_000_000:
        raise OSError("plus assez de place sur le disque pour écrire sans risque")
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = mutagen.File(tmp)
        version = 4 if g.tags.version[:2] == (2, 4) else 3
        for fid, (cls, val) in changes.items():
            g.tags.delall(fid)
            g.tags.add(cls(encoding=1, text=[val]))
        g.save(v2_version=version)
        h = mutagen.File(tmp)
        if abs(h.info.length - before[0]) > 0.5 or getattr(h.info, "sample_rate", None) != before[1]:
            raise OSError("vérification après écriture ratée")
        for fid, (_, val) in changes.items():
            if [str(x) for fr in h.tags.getall(fid) for x in fr.text] != [val]:
                raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return True


@_one_at_a_time
def retag(p: Path, old_title: str | None, new_title: str | None, old_artist: str | None,
          new_artist: str | None) -> str:
    """La fiche d'un son hors SoundCloud a changé de titre ou d'artiste : le titre, l'artiste et l'album déjà écrits
    dans le fichier `p` suivent quand ils valaient encore l'ancienne valeur (celle de la fiche, ou le nom affiché de
    la version que Wavhunt y avait écrit) ; un tag que tu as mis toi-même, différent, reste. Mêmes formats et même
    vérification que retitle : TIT2/TALB/TPE1 (MP3, tag ID3 d'un WAV ou d'un AIFF), INAM/IPRD/IART du bloc INFO d'un
    WAV, ©nam/©alb/©ART d'un m4a. Renvoie "ok", "same" ou "unsupported"."""
    ext = p.suffix.lower()
    if ext not in TAGGABLE:
        return "unsupported"
    t_ch = bool(old_title and new_title and old_title != new_title)
    a_ch = bool(old_artist is not None and new_artist is not None and old_artist != new_artist)
    if not (t_ch or a_ch):
        return "same"
    changed = False
    if ext in (".m4a", ".mp4"):
        from mutagen.mp4 import MP4
        tags = MP4(p).tags or {}
        cur = lambda atom: " ".join(str(x) for x in tags.get(atom) or []).strip()  # noqa: E731
        edits = {}
        if t_ch and cur("\xa9nam") == old_title:
            edits["\xa9nam"] = [new_title]
        if t_ch and cur("\xa9alb") == old_title:
            edits["\xa9alb"] = [new_title]
        if a_ch and cur("\xa9ART") == old_artist:
            edits["\xa9ART"] = [new_artist]
        if edits:
            def edit(mp4_tags):
                mp4_tags.update(edits)
            _mp4_save(p, edit)
            changed = True
    else:
        if ext == ".wav":
            lay = _riff_layout(p)
            info_i = next((c for c in lay[0] if c[0] == b"LIST" and c[3] == b"INFO"), None) if lay else None
            if info_i is not None:
                with open(p, "rb") as f:
                    vals = {k: _info_text(v) for k, v in _info_entries(f, info_i)}
                want, replace = {}, set()
                if t_ch and vals.get(b"INAM") == old_title:
                    want["title"], replace = new_title, replace | {b"INAM"}
                if t_ch and vals.get(b"IPRD") == old_title:
                    want["album"], replace = new_title, replace | {b"IPRD"}
                if a_ch and vals.get(b"IART") == old_artist:
                    want["artist"], replace = new_artist, replace | {b"IART"}
                if replace and write_wav_info(p, want, replace=replace) == "ok":
                    changed = True
        if _retag_id3(p, old_title, new_title, old_artist, new_artist, t_ch, a_ch):
            changed = True
    return "ok" if changed else "same"


def key_for_tag(t: dict, p: Path, cfg: dict, analyze: bool = False) -> str | None:
    """Tonalité à écrire dans un fichier (notation classique) : la correction à la main de ce fichier (principale ou
    autre version), sinon sa reprise de rekordbox, sinon son analyse. analyze=True : analyse tout de suite un fichier
    qui ne l'a pas encore été (nouveau fichier : ≈ 1 à 2 s) ; sinon seulement le résultat déjà connu."""
    k = keys.key_of(t, p)
    if k and k.get("src") == "manual" and k.get("camelot"):  # corrigée à la main : prime sur l'analyse
        return keys.classic(k["camelot"])
    if not cfg.get("detect_keys", True):
        return None
    if analyze and keys.can_analyze(p) and keys.needs_analysis(p) and not keys.keydetect.available():
        keys.analyze(p)  # tonalité + grille, utilisée aussi par bpm_for_tag
    return keys.classic(keys.file_key(t, p))


def bpm_text(b: float) -> str:
    return str(int(round(b))) if abs(b - round(b)) < 0.001 else f"{b:.2f}"


def bpm_for_tag(p: Path, cfg: dict, t: dict | None = None) -> str | None:
    """BPM à écrire dans un fichier : la grille calée à la main pour ce fichier (principale ou autre version du son
    `t`), sinon une grille sûre de l'analyse (kick régulier) ; "160" ou "159.50"."""
    manual = keys.manual_grid(t, p)
    if not cfg.get("detect_keys", True) and not manual and not keys.rb_grid(p):  # analyse coupée : tes réglages seulement
        return None
    g = keys.grid(p, manual)
    if not g or not g.get("sure"):
        return None
    return bpm_text(float(g["bpm"]))


@_one_at_a_time
def set_bpm_tag(p: Path, bpm: str) -> str:
    """Remplace le BPM (TBPM, ou « tmpo » pour un m4a) après un calage de grille à la main : "ok", "same" ou
    "unsupported". Écrit sur une copie vérifiée, puis remplace l'original (échoue proprement si le fichier est
    ouvert ailleurs)."""
    import mutagen
    f = mutagen.File(p)
    if f is None or f.tags is None:
        return "unsupported"
    if not hasattr(f.tags, "getall"):  # MP4 (m4a) : « tmpo » est un entier
        if p.suffix.lower() not in (".m4a", ".mp4"):
            return "unsupported"
        val = int(round(float(bpm)))
        if list(f.tags.get("tmpo") or []) == [val]:
            return "same"

        def edit(t):
            t["tmpo"] = [val]

        _mp4_save(p, edit)
        return "ok"
    from mutagen.id3 import TBPM
    if [str(x) for fr in f.tags.getall("TBPM") for x in fr.text] == [bpm]:
        return "same"
    before = (f.info.length, getattr(f.info, "sample_rate", None))
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = mutagen.File(tmp)
        version = 4 if g.tags.version[:2] == (2, 4) else 3
        g.tags.delall("TBPM")
        g.tags.add(TBPM(encoding=1, text=[bpm]))
        g.save(v2_version=version)
        h = mutagen.File(tmp)
        if abs(h.info.length - before[0]) > 0.5 or getattr(h.info, "sample_rate", None) != before[1]:
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return "ok"


@_one_at_a_time
def set_key_tag(p: Path, key: str) -> str:
    """Remplace la tonalité (TKEY, ou « initialkey » pour un m4a) : correction à la main. "ok", "same" ou
    "unsupported". Écrit sur une copie vérifiée, puis remplace l'original."""
    import mutagen
    f = mutagen.File(p)
    if f is None or f.tags is None:
        return "unsupported"
    if not hasattr(f.tags, "getall"):  # MP4 (m4a) : pas d'ID3, la tonalité est un champ libre « initialkey »
        if p.suffix.lower() not in (".m4a", ".mp4"):
            return "unsupported"
        from mutagen.mp4 import MP4FreeForm
        atom = "----:com.apple.iTunes:initialkey"
        if [bytes(x).decode("utf-8", "replace") for x in (f.tags.get(atom) or [])] == [key]:
            return "same"

        def edit(t):
            t[atom] = [MP4FreeForm(key.encode("utf-8"))]

        _mp4_save(p, edit)
        return "ok"
    from mutagen.id3 import TKEY
    if [str(x) for fr in f.tags.getall("TKEY") for x in fr.text] == [key]:
        return "same"
    before = (f.info.length, getattr(f.info, "sample_rate", None))
    tmp = p.with_name(f".{p.name}.wavhunt.tmp")
    shutil.copy2(p, tmp)
    try:
        g = mutagen.File(tmp)
        version = 4 if g.tags.version[:2] == (2, 4) else 3
        g.tags.delall("TKEY")
        g.tags.add(TKEY(encoding=1, text=[key]))
        g.save(v2_version=version)
        h = mutagen.File(tmp)
        if abs(h.info.length - before[0]) > 0.5 or getattr(h.info, "sample_rate", None) != before[1]:
            raise OSError("vérification après écriture ratée")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return "ok"


def write_key_bpm(p: Path, t: dict, key: str | None = None, bpm: str | None = None) -> None:
    """Remplace la tonalité (notation classique) et/ou le BPM d'un fichier d'un son. Un fichier sans tags reçoit
    d'abord les siens (titre, artiste, cover : tag_file), sinon set_key_tag / set_bpm_tag n'auraient rien à
    remplacer. Lève une exception si le fichier est verrouillé."""
    cover, mime = cover_of(t)
    tag_file(p, t, versions.name_of(t, p) or t.get("title"), cover, mime, key, bpm)
    if key:
        set_key_tag(p, key)
    if bpm:
        set_bpm_tag(p, bpm)


# ── lecture seule : ce que disent les tags d'un fichier (fiche d'un son hors SoundCloud pré-remplie) ────────────────
READ_FIELDS = ("artist", "title", "genre", "label", "year")
COVER_MAX = 10_000_000  # octets : au-delà, la cover intégrée n'est pas proposée
_INFO_READ = {**{k: f for k, f in INFO_FIELDS if f in READ_FIELDS}, b"ICRD": "year"}  # + date de création


def _txt(v) -> str | None:
    """Premier texte non vide d'une valeur de tag (un texte, ou une liste de textes)."""
    for x in (v if isinstance(v, list) else [v]):
        s = str(x).replace("\x00", " ").strip()
        if s:
            return s
    return None


def _riff_info(f) -> dict:
    """Bloc LIST/INFO d'un WAV ouvert (lu par rekordbox et Windows ; mutagen ne le lit pas) : {champ: texte}."""
    lay = _riff_walk(f, f.seek(0, 2))
    info = next((c for c in lay[0] if c[0] == b"LIST" and c[3] == b"INFO"), None) if lay else None
    out = {}
    for k, v in _info_entries(f, info) if info else []:
        raw = v.split(b"\x00")[0]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
        if k in _INFO_READ and text.strip():
            out[_INFO_READ[k]] = text.strip()
    return out


def _picture(data, mime) -> tuple | None:
    return (bytes(data), mime or "") if data and len(data) <= COVER_MAX else None


def read_tags(path, member: str | None = None) -> dict:
    """Ce que les tags d'un fichier disent du son, SANS RIEN ÉCRIRE : {artist, title, genre, label, year (AAAA),
    cover: (octets, type annoncé) ou None}. Tags ID3 (MP3, WAV, AIFF), bloc INFO des WAV, Vorbis (FLAC, OGG, Opus),
    MP4 (m4a). `member` : un fichier dans un zip, lu sans être extrait. Ce qui manque vaut None ; un fichier illisible
    donne tout à None."""
    out = dict.fromkeys(READ_FIELDS)
    out["cover"] = None
    try:
        import mutagen
        with open_audio(path, member) as f:
            m = mutagen.File(f)
            tags = getattr(m, "tags", None) if m is not None else None
            if tags is not None and hasattr(tags, "getall"):  # ID3
                for k, fid in (("artist", "TPE1"), ("title", "TIT2"), ("label", "TPUB"), ("year", "TDRC")):
                    fr = tags.getall(fid) or (tags.getall("TYER") if fid == "TDRC" else [])
                    out[k] = _txt(list(fr[0].text)) if fr else None
                g = tags.getall("TCON")
                out["genre"] = _txt(g[0].genres) if g and g[0].genres else None
                pics = sorted(tags.getall("APIC"), key=lambda p: p.type != 3)  # la cover (type 3) d'abord
                out["cover"] = _picture(pics[0].data, pics[0].mime) if pics else None
            elif tags is not None and type(tags).__name__ == "MP4Tags":
                out.update(artist=_txt(tags.get("\xa9ART") or []), title=_txt(tags.get("\xa9nam") or []),
                           genre=_txt(tags.get("\xa9gen") or []), year=_txt(tags.get("\xa9day") or []))
                lab = tags.get("----:com.apple.iTunes:LABEL") or []
                out["label"] = _txt([bytes(x).decode("utf-8", "replace") for x in lab])
                cov = tags.get("covr") or []
                if cov:
                    png = cov[0].imageformat == cov[0].FORMAT_PNG
                    out["cover"] = _picture(cov[0], "image/png" if png else "image/jpeg")
            elif tags is not None and hasattr(tags, "keys"):  # Vorbis (FLAC, OGG, Opus)
                get = lambda *ks: next((v for k in ks if (v := _txt(tags.get(k) or []))), None)  # noqa: E731
                out.update(artist=get("artist"), title=get("title"), genre=get("genre"),
                           label=get("label", "organization", "publisher"), year=get("date", "year"))
                pics = list(getattr(m, "pictures", []) or [])
                if not pics and tags.get("metadata_block_picture"):
                    from mutagen.flac import Picture
                    pics = [Picture(base64.b64decode(tags["metadata_block_picture"][0]))]
                pics.sort(key=lambda p: p.type != 3)
                out["cover"] = _picture(pics[0].data, pics[0].mime) if pics else None
            if Path(member or path).suffix.lower() == ".wav":  # ce que l'ID3 n'a pas : le bloc INFO
                for k, v in _riff_info(f).items():
                    out[k] = out[k] or v
    except Exception:  # fichier abîmé, format inconnu, mutagen absent : on se rabat sur le nom du fichier
        pass
    y = re.search(r"(?<!\d)(\d{4})(?!\d)", out["year"] or "")
    out["year"] = y.group(1) if y else None
    return out


def tag_track_files(t: dict, cfg: dict, analyze: bool = False) -> dict:
    """Complète les tags du fichier principal et des autres versions d'un son (seulement dans le dossier de sons),
    y compris les versions restantes quand le son n'a plus de fichier principal (versions.others). Le titre écrit
    est le nom affiché de chaque version (module versions). analyze=True : analyse la tonalité des fichiers qui ne
    l'ont pas encore été (nouveaux fichiers)."""
    out = {"ok": 0, "already": 0, "unsupported": 0, "odd": 0, "errors": 0}
    cover, mime = cover_of(t)
    for v in versions.of(t) or versions.others(t):
        p, title = Path(v["path"]), v["name"]
        if not p.is_file() or not within(p, [cfg["tracks_dir"]]):
            continue
        try:
            key = key_for_tag(t, p, cfg, analyze)  # analyse d'abord (tonalité + grille) si demandé
            out[tag_file(p, t, title, cover, mime, key, bpm_for_tag(p, cfg, t))] += 1
        except Exception as e:
            if "mutagen" in str(e):  # module pas installé : un seul message clair au lieu d'une erreur par fichier
                out["needs_mutagen"] = out.get("needs_mutagen", 0) + 1
                continue
            out["errors"] += 1
            log(f"  ✗ tags {p.name} : {e}")
    return out
