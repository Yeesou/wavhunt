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
check("« Original Mix » par défaut (absent du nom du fichier) marqué comme tel, pas celui lu dans « (Original Mix) »",
      [(v["mix"], v["mix_default"]) for t in (fugue, one) for v in versions.of(t)],
      [("Original Mix", True), (None, False), ("Original Mix", False)])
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

# ── remixes rangés comme versions ─────────────────────────────────────────────────────────────────────────────────
tunnel = {**son("Restricted, Nik Sitz", "Tunnel Vision", "Restricted, Nik Sitz - Tunnel Vision (Extended Mix).wav",
                *(f"Restricted, Nik Sitz - Tunnel Vision ({r} Remix).flac"
                  for r in ("Ikkhi", "Junkie Kid", "KX CHR", "PSP & PYREZ", "So Juice"))), "id": 1898669598}
no_sleep = {**son("Vlace & Marco Leckbert", "No Sleep", "Vlace & Marco Leckbert - No Sleep.flac",
                  "Vlace & Marco Leckbert - No Sleep.mp3"), "id": 2310216767}
library = [{**homicide, "id": 2400241068}, {**fugue, "id": 2208663587}, {**copy, "id": 7}, tunnel, no_sleep,
           {**forever, "id": 2179893487}]
check("les 5 remixes de Tunnel Vision sont sélectionnés, et rien d'autre",
      [(r["id"], Path(r["path"]).name, r["credit"]) for r in versions.misfiled_remixes(library)],
      [(1898669598, f"Restricted, Nik Sitz - Tunnel Vision ({r} Remix).flac", f"{r} Remix")
       for r in ("Ikkhi", "Junkie Kid", "KX CHR", "PSP & PYREZ", "So Juice")])
credit_in_title = son("Restricted, Nik Sitz", "Tunnel Vision (Ikkhi Remix)", "Restricted, Nik Sitz - Tunnel Vision (Ikkhi Remix).wav",
          "Restricted, Nik Sitz - Tunnel Vision [ikkhi remix] (Extended Mix).wav")
credit_in_main = son("Ikkhi", "Tunnel Vision", "Ikkhi - Tunnel Vision (Ikkhi Remix).wav", "Ikkhi - Tunnel Vision (Ikkhi Remix) (Extended).wav")
check("le crédit présent dans le titre ou dans le fichier principal (casse comprise) : une vraie version, pas un remix",
      versions.misfiled_remixes([credit_in_title, credit_in_main]), [])
check("crédit d'un fichier proposé comme version : celui du remix, sinon rien",
      [versions.remix_credit(tunnel, "D:/Sons/Restricted, Nik Sitz - Tunnel Vision [So Juice Remix] [FREE DL].wav"),
       versions.remix_credit(tunnel, "D:/Sons/Restricted, Nik Sitz - Tunnel Vision (Radio Edit).wav"),
       versions.remix_credit(tunnel, "D:/Sons/Restricted, Nik Sitz - Tunnel Vision (Remixed).wav")],
      ["So Juice Remix", None, None])

# ── nom de mix saisi (table version_data, indexée par fichier) ─────────────────────────────────────────────────────
named = son("Restricted, HARDSOK", "FOREVER X SAY MY NAME", "HARDSOK - FOREVER X SAY MY NAME (RESTRICTED EDIT).wav",
            "HARDSOK - FOREVER X SAY MY NAME (without predrop).wav")
ok = versions.set_mix(named, "d:\\sons\\hardsok - FOREVER X SAY MY NAME (without predrop).wav", "No Predrop")
check("un nom de mix saisi remplace la devinette, son fichier écrit autrement (casse, barres) compris",
      (ok, [(v["mix"], v["state"], v["name"]) for v in versions.of(named)]),
      (True, [("RESTRICTED EDIT", "guessed", "FOREVER X SAY MY NAME"),
              ("No Predrop", "named", "FOREVER X SAY MY NAME (No Predrop)")]))
check("la devinette reste connue à côté du nom saisi", [v["guess"] for v in versions.of(named)],
      ["RESTRICTED EDIT", "without predrop"])
check("le nom affiché d'une version nommée", versions.name_of(named, named["alt_paths"][0]),
      "FOREVER X SAY MY NAME (No Predrop)")
versions.set_mix(named, named["local_path"], "  [Restricted  Edit] ")
check("la principale garde le titre nu ; son nom saisi est nettoyé (espaces, parenthèses ou crochets autour)",
      [(v["mix"], v["state"], v["name"]) for v in versions.of(named)][0],
      ("Restricted Edit", "named", "FOREVER X SAY MY NAME"))
versions.set_mix(named, named["alt_paths"][0], "   ")
check("un nom vide remet la devinette", [(v["mix"], v["state"]) for v in versions.of(named)][1],
      ("without predrop", "guessed"))
before = dict(named)
check("un fichier qui n'est pas une version de ce son est refusé, et rien ne change",
      ([versions.set_mix(named, p, "Extended Mix") for p in
        ("D:/Sons/beebo & Fyloh - HOMICIDE (Extended Mix).wav", "", None)], named == before), ([False] * 3, True))
fugue_named = {**copy}
versions.set_mix(fugue_named, fugue_named["alt_paths"][0], "Copie")
check("une version à nommer, une fois nommée, porte « Titre (Mix) »",
      [(v["state"], v["name"]) for v in versions.of(fugue_named)][1], ("named", "Fugue 451 (Von Bikräv Remix) (Copie)"))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
