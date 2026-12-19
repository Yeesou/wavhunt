"""Fiche d'un son dans la bibliothèque : construite depuis SoundCloud (ou saisie à la main pour un son hors
SoundCloud, module hors_sc), avec son statut. Les choix de l'utilisateur (fichiers liés, versions, notes, noms de mix
saisis : version_data, voir le module versions) sont repris tels quels."""
from __future__ import annotations

from .core import now_iso
from .matching import split_artist_title
from .soundcloud import artwork
from .links import classify


def build_entry(raw: dict, old: dict | None, cfg: dict, link_info=None) -> dict:
    old = old or {}
    keep = {k: old.get(k) for k in ("local_path", "match", "file", "cover_path")}
    if old.get("missing"):  # fichier principal introuvable depuis N synchros (sync._check_links) : le compte continue
        keep["missing"] = old["missing"]
    user_fields = {"notes": old.get("notes", ""), "ignored": old.get("ignored", False),
                   "wanted": old.get("wanted", False), "alt_paths": old.get("alt_paths") or [],
                   "alt_rejected": old.get("alt_rejected") or [], "liked_at": None,
                   "first_seen": old.get("first_seen") or now_iso(),
                   "manual": old.get("manual", False), "manual_at": old.get("manual_at"),
                   "key_manual": old.get("key_manual"), "grid_manual": old.get("grid_manual"),
                   "replaced_files": old.get("replaced_files") or [],
                   "version_data": old.get("version_data") or {},  # tes noms de mix, par fichier (module versions)
                   "not_dup": old.get("not_dup") or [], "twin_ok": old.get("twin_ok") or []}  # « Pas un doublon »
    if "title" not in raw:  # son privé / supprimé : on garde ce qu'on savait
        e = dict(old) if old else {"id": raw["id"], "url": None, "name": f"(indisponible) #{raw['id']}",
                                   "artist": "", "title": f"(indisponible) #{raw['id']}", "acquire": "none"}
        e.update(keep, **user_fields, playlists=[], removed=False, sc_unavailable=True)
        return e
    user = raw.get("user") or {}
    name = raw.get("title") or ""
    artist, title = split_artist_title(name, raw)
    acq = classify(raw, link_info)
    return {
        "id": raw["id"],
        "url": raw.get("permalink_url"),
        "name": name,
        "artist": artist,
        "title": title,
        "uploader": user.get("username"),
        "uploader_url": user.get("permalink_url"),
        "playlists": [],
        "duration": round((raw.get("full_duration") or raw.get("duration") or 0) / 1000, 1),
        "genre": (raw.get("genre") or "").strip() or None,
        "tags": raw.get("tag_list") or "",
        "label": raw.get("label_name") or None,
        "release_date": raw.get("release_date") or raw.get("display_date"),
        "created_at": raw.get("created_at"),
        "plays": raw.get("playback_count"),
        "likes": raw.get("likes_count"),
        "policy": raw.get("policy"),
        "artwork_url": artwork(raw.get("artwork_url") or user.get("avatar_url"), cfg["cover_size"]),
        **acq,
        "purchase_url": raw.get("purchase_url") or None,
        "purchase_title": (raw.get("purchase_title") or "").strip() or None,
        **keep,
        **user_fields,
        "removed": False,
        "sc_unavailable": False,
    }


def status_of(t: dict) -> str:
    # fichier principal introuvable, lien gardé quelque temps par la synchro (sync.reconcile_local) : pas « en local »
    m = t.get("missing")
    if t.get("local_path") and not (m and m.get("path") == t["local_path"]):
        return "local"
    return t.get("acquire") or "none"


def in_scope(t: dict) -> bool:
    """Ce qui fait partie de ta liste : sons des playlists, sons déjà en local, likes marqués « je le veux »,
    sons ajoutés à la main, sons hors SoundCloud (et les anciens sons retirés). Les autres likes restent « à trier » :
    pas de cover, pas dans rekordbox."""
    return bool(t.get("playlists") or t.get("local_path") or t.get("wanted") or t.get("manual") or t.get("removed")
                or t.get("hors_sc"))


def page_url(t: dict) -> str | None:
    """La page du son sur le web : sa page SoundCloud, ou le lien d'origine d'un son hors SoundCloud (Bandcamp,
    YouTube…). None s'il n'en a pas. C'est ce lien que portent rekordbox.xml (commentaire) et les tags des fichiers."""
    return t.get("source_url") if t.get("hors_sc") else t.get("url")


def derive(t: dict) -> dict:
    t["status"] = status_of(t)
    t["triage"] = not in_scope(t)
    return t
