"""Versions d'un son : ordre, devinette du mix et nom affiché (module wavhunt.versions), sur des données en mémoire.

    python tests/test_versions.py

Aucun fichier n'est lu ni écrit : le module ne lit que des noms. WAVHUNT_DATA pointe quand même vers un dossier
temporaire avant d'importer Wavhunt, pour ne jamais toucher aux vraies données. Sort avec un code non nul si un test
échoue.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="wavhunt-versions-")
os.environ["WAVHUNT_DATA"] = TMP
sys.path.insert(0, str(ROOT))

from wavhunt import versions  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS = Path("D:/Sons")


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def son(artist: str, title: str, main: str, *alts: str) -> dict:
    return {"id": 1, "artist": artist, "title": title, "local_path": str(SONS / main),
            "alt_paths": [str(SONS / a) for a in alts]}


def names(t: dict) -> list:
    return [v["name"] for v in versions.of(t)]


# ── un son à une seule version garde son nom ──────────────────────────────────────────────────────────────────────
one = son("Vlace & Marco Leckbert", "No Sleep", "Vlace & Marco Leckbert - No Sleep (Original Mix).flac")
check("un son à une version garde son titre", names(one), ["No Sleep"])

# ── HOMICIDE : DJ Cut Mix en principale, Extended Mix en autre version ────────────────────────────────────────────
homicide = son("beebo & Fyloh", "HOMICIDE", "beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav",
               "beebo & Fyloh - HOMICIDE (Extended Mix).wav")
check("HOMICIDE : la principale est nue, l'autre porte son mix", names(homicide),
      ["HOMICIDE", "HOMICIDE (Extended Mix)"])
check("HOMICIDE : mix devinés depuis les noms de fichiers",
      [(v["mix"], v["state"]) for v in versions.of(homicide)],
      [("DJ Cut Mix", "guessed"), ("Extended Mix", "guessed")])
check("HOMICIDE : fichiers dans l'ordre, la principale d'abord",
      [(Path(v["path"]).name, v["main"]) for v in versions.of(homicide)],
      [("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", True), ("beebo & Fyloh - HOMICIDE (Extended Mix).wav", False)])
check("HOMICIDE : nom d'une version donnée par son fichier, écrit autrement (casse, barres)",
      [versions.name_of(homicide, "d:\\sons\\BEEBO & FYLOH - HOMICIDE (Extended Mix).wav"),
       versions.name_of(homicide, "D:/Sons/beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav"),
       versions.name_of(homicide, "D:/Sons/beebo & Fyloh - HOMICIDE (Radio Edit).wav")],
      ["HOMICIDE (Extended Mix)", "HOMICIDE", None])

# ── FOREVER X SAY MY NAME : RESTRICTED EDIT en principale, « without predrop » en autre version ─────────────────────
forever = son("Restricted, HARDSOK", "FOREVER X SAY MY NAME", "HARDSOK - FOREVER X SAY MY NAME (RESTRICTED EDIT).wav",
              "HARDSOK - FOREVER X SAY MY NAME (without predrop).wav")
check("FOREVER X SAY MY NAME : noms affichés", names(forever),
      ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (without predrop)"])
check("FOREVER X SAY MY NAME : mix devinés", [v["mix"] for v in versions.of(forever)],
      ["RESTRICTED EDIT", "without predrop"])

# ── Fugue 451 : le remix est dans le titre du son, et la principale est sa copie « (2) » ─────────────────────────────
fugue = son("Contrefaçon", "Fugue 451 (Von Bikräv Remix)", "Contrefaçon - Fugue 451 (Von Bikräv Remix) (2).flac",
            "Contrefaçon - Fugue 451 (Von Bikräv Remix).flac")
check("Fugue 451 : ni « (2) » ni le groupe du titre ne sont un mix",
      [(v["mix"], v["state"]) for v in versions.of(fugue)], [("Original Mix", "guessed"), (None, "unnamed")])
check("Fugue 451 : la version à nommer garde le nom de son fichier sans l'artiste", names(fugue),
      ["Fugue 451 (Von Bikräv Remix)", "Fugue 451 (Von Bikräv Remix)"])
copy = son("Contrefaçon", "Fugue 451 (Von Bikräv Remix)", "Contrefaçon - Fugue 451 (Von Bikräv Remix).flac",
           "Contrefaçon - Fugue 451 (Von Bikräv Remix) (2).flac")
check("Fugue 451 : la copie « (2) » en autre version est à nommer",
      [(v["mix"], v["state"], v["name"]) for v in versions.of(copy)][1:],
      [(None, "unnamed", "Fugue 451 (Von Bikräv Remix) (2)")])

check("Fugue 451 : le groupe du titre est reconnu même écrit sans accent dans le nom du fichier",
      versions.guess_mix("Contrefacon - Fugue 451 (Von Bikrav Remix) (2).flac", "Fugue 451 (Von Bikräv Remix)"), None)
untitled = son("KUKO", "", "KUKO - RAVE ALARM.wav", "KUKO - RAVE ALARM (Extended Mix).wav")
check("un son sans titre : l'autre version garde le nom de son fichier sans l'artiste", names(untitled)[1:],
      ["RAVE ALARM (Extended Mix)"])
check("un groupe entre crochets est un mix comme un autre",
      versions.guess_mix("Restricted - Tunnel Vision [Extended Mix].wav", "Tunnel Vision"), "Extended Mix")

# ── mentions de téléchargement écartées ───────────────────────────────────────────────────────────────────────────
dl = son("KUKO", "RAVE ALARM", "KUKO - RAVE ALARM.wav", "KUKO - RAVE ALARM (Extended Mix) [FREE DL].wav",
         "KUKO - RAVE ALARM [FREE DL].mp3")
check("« [FREE DL] » écarté : le mix est le groupe d'avant, sinon à nommer",
      [(v["mix"], v["state"], v["name"]) for v in versions.of(dl)][1:],
      [("Extended Mix", "guessed", "RAVE ALARM (Extended Mix)"), (None, "unnamed", "RAVE ALARM [FREE DL]")])
check("« [BUY = FREE DOWNLOAD] », « (Free Download) » et « [OUT NOW] » écartés, pas « [IRDL003] »",
      [versions.guess_mix(f"KUKO - RAVE ALARM {g}.wav", "RAVE ALARM") for g in
       ("[BUY = FREE DOWNLOAD]", "(Free Download)", "(Radio Edit) [FREE DL]", "(VIP) [OUT NOW]", "[IRDL003]")],
      [None, None, "Radio Edit", "VIP", "IRDL003"])


shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
