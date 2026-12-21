"""Wavhunt : SoundCloud -> fichiers HQ -> rekordbox.

Modules, du socle vers l'interface (chacun n'importe que ceux d'avant) :
  core        nom et dossiers de l'app, réglages, journal, bibliothèque, token, chemins
  matching    nettoyer les titres, associer des fichiers aux sons
  versions    versions d'un son : ordre, nom du mix deviné, nom affiché (rekordbox.xml, tags)
  audio       format et qualité des fichiers, forme d'onde, WAV -> AIFF
  keydetect   tonalité d'un fichier (modèle d'OpenKeyScan, numpy + onnxruntime)
  beatgrid    BPM et grille d'un fichier, calés sur l'attaque du kick (numpy)
  keys        notations de tonalité, cache d'analyse (tonalité + grille), tonalité d'un son
  soundcloud  client de l'API SoundCloud
  links       liens « Buy it » (gates, stores)
  library     fiche d'un son et son statut
  tags        tags dans les fichiers (titre, artiste, cover)
  rekordbox   dossier AIFF à côté, rekordbox.xml
  analysis    analyse de tonalité et de grille en tâche de fond
  sync        synchronisation SoundCloud
  inbox       fichiers téléchargés à trier
  api         actions de l'interface sur la bibliothèque
  adopt       sons ajoutés à la main (hors playlists)
  settings    paramètres et token
  server      serveur web local (interface, API, audio)
  desktop     fenêtre de l'application
  cli         ligne de commande
"""
import sys

__version__ = "0.3.3"

try:
    import requests  # noqa: F401  (vérifié ici pour un message clair si le module manque)
except ImportError:  # pragma: no cover
    sys.exit("Il manque le module 'requests' :  python -m pip install requests")

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")
