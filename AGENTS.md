# AGENTS.md — Wavhunt

Wavhunt gère la bibliothèque de sons de l'utilisateur : fichiers audio réels, liste SoundCloud, cache d'analyses
(`keys.json`), export rekordbox et copies AIFF. **Les données de l'utilisateur ne se recréent pas** : une suppression
est définitive (pas de corbeille). Toute fonctionnalité qui modifie ou supprime des fichiers, ou qui touche aux
références croisées, suit la méthode ci-dessous.

## Le projet en bref

```
wavhunt/            côté Python, un module par travail ; chaque module n'importe que ceux au-dessus de lui
  core.py           dossiers, réglages, journal, library.json, token, chemins (norm_path, within, scan_files)
  audio.py          formats et qualité, décodage (soundfile, puis ffmpeg), forme d'onde, WAV → AIFF
  beatgrid.py       BPM et grille d'un fichier audio, calée sur l'attaque du kick (numpy)
  keys.py           notations de tonalité, cache d'analyse par fichier (keys.json)
  analysis.py       analyse tonalité/BPM en tâche de fond
  cleanup.py        nettoyage sûr des fichiers non liés et des doublons (aperçu, suppression, purge des caches)
  rekordbox.py      export rekordbox.xml, dossier AIFF (correspondances « mirror »)
  api.py            actions de l'interface (routes /api/*)
  server.py         serveur HTTP local (port 8765)
ui/                 interface (HTML/CSS/JS, sans build)
  js/settings.js    vue Paramètres
  js/grid-model.js  grille : état et opérations (sans DOM)
  js/grid-draw.js   rendu de l'éditeur de grille
  js/grid-audio.js  lecture Web Audio de l'éditeur de grille
  js/grid.js        éditeur de grille : état, gestes, sauvegarde/fermeture
manager.py          entrée en ligne de commande ; Wavhunt.pyw = lanceur double-clic
```

- Données : `%APPDATA%\Wavhunt\` (`library.json`, `config.json`, `keys.json`, `app.log`).
- Lancer : `python manager.py serve` (navigateur, http://127.0.0.1:8765), ou `Wavhunt.pyw`.
- Vérifier : `python -m py_compile <fichiers>` et `node --check ui/js/<fichier>.js` ; banc principal sur données jetables : `python tests/test_hors_sc.py` (faux SoundCloud, compteur PASS/FAIL, code de sortie non nul) ; les autres bancs sont listés dans `README.md` (`tests/`).
- L'interface et les messages destinés à l'utilisateur sont **en français**.

Invariants à respecter :

- `library.json` fait foi : `local_path` (fichier principal), `alt_paths` (autres versions), `mirror` (source →
  copie AIFF), `ignored_files` (« chemin|membre »).
- Les écritures passent par `LOCK` (`core.LOCK`) et les actions longues par `require_idle()` (refus pendant une
  synchro).
- Les chemins se comparent avec `norm_path()` (casse, chemins relatifs) et se valident avec `within()` : ne jamais
  supprimer hors du dossier autorisé.
- Ne pas annuler ni reformater les modifications non liées déjà présentes dans le dépôt.

## Méthode pour une fonctionnalité destructive (validée)

### 1. Cartographier avant de coder

Chercher **toutes** les références aux données concernées : qui les lit, qui les écrit, qui les duplique. Pour un
fichier audio : `local_path`, `alt_paths`, `mirror`, `ignored_files`, `keys.json`, l'analyse en cours, le dossier
AIFF, les liens durs. Un fichier « non lié » peut quand même être protégé par l'une de ces références.

### 2. Lister les scénarios, puis le comportement attendu de chacun

Passer en revue au minimum :

| Scénario | Décision attendue |
|---|---|
| Cas normal (ce que la fonctionnalité doit faire) | agir |
| Fichier/référence encore utilisé ailleurs | protéger |
| Autre version du même son (`alt_paths`) | protéger |
| Copie générée par l'app (AIFF, `mirror`) | protéger, ou retirer seulement la référence morte |
| Élément ignoré volontairement par l'utilisateur | protéger |
| Fichier caché / hors dossier autorisé / non concerné | ignorer |
| Même fichier écrit autrement (casse, chemin relatif, lien dur) | reconnaître et protéger (`norm_path`, inode) |
| Opération en cours (synchro, analyse) sur l'élément | différer ou refuser explicitement |
| Fichier verrouillé / disparu entre l'aperçu et l'action | continuer, compter l'erreur, ne pas bloquer le reste |
| Cache/métadonnées devenus morts après l'action | purger (uniquement les entrées réellement mortes) |
| Référence croisée devenue morte (ex. `mirror`) | retirer la référence, pas la copie |
| Dossier de destination ambigu (même dossier que la source, dossier surveillé, introuvable) | refuser avec un message clair |

Chaque scénario reçoit un fix **avant** de considérer la fonctionnalité finie — pas après un bug signalé.

### 3. Aperçu + confirmation + recalcul serveur

- L'API est en **aperçu par défaut** (`{preview: true}`) et ne touche à rien.
- L'interface affiche la liste exacte (noms, taille, éléments conservés) et demande une confirmation explicite qui
  dit que l'action est irréversible.
- L'action réelle (`{preview: false}`) **recalcule la liste côté serveur** : un aperçu peut avoir vieilli.
- L'aperçu et l'action partagent la même fonction de sélection, pour ne pas diverger.

### 4. Tester sur des données temporaires, scénario par scénario

- Dossier et données jetables (`tempfile.mkdtemp`), jamais les vrais fichiers.
- Un test par ligne du tableau ci-dessus, avec un compteur PASS/FAIL et un code de sortie non nul en cas d'échec.
- Inclure les cas système réels : fichier verrouillé (ouvrir un handle), attribut caché Windows, lien dur, dossier
  absent, permission refusée.
- Vérifier aussi l'API (aperçu par défaut, suppression, refus pendant une synchro) et l'état final des caches.

### 5. Vérifier la non-régression avant de conclure

1. `python -m py_compile` sur les modules touchés, `node --check` sur les JS touchés.
2. Lancer l'app et **exercer l'aperçu sur les vraies données** : vérifier les compteurs (protégés, ignorés, en
   analyse), sans valider de suppression.
3. Vérifier l'interface réelle (bouton présent, libellé, message d'aperçu) et l'absence d'erreur console.
4. Relire le diff ciblé : aucun fichier ou diff non lié modifié.
5. Ne supprimer des fichiers réels qu'avec l'accord explicite de l'utilisateur.

### 6. Documenter

Mettre à jour `README.md` (comportement visible) et le docstring du module : ce qui est protégé, ce qui est purgé,
ce qui est refusé.

## Limites connues de la méthode

- Les tests temporaires ne reproduisent pas toutes les particularités du vrai dossier (attributs, liens durs,
  antivirus) : l'aperçu réel de l'étape 5 reste obligatoire.
- Un aperçu n'est jamais une garantie : seul le recalcul serveur au moment d'agir fait foi.
- `forget_under` ne purge un cache que si le dossier parent existe encore (préserve un disque externe débranché) ;
  une entrée morte sous un dossier disparu reste volontairement en place.

## Agent skills

### Issue tracker

Les tickets vivent en Markdown local, un dossier par fonctionnalité sous `.scratch/<fonctionnalité>/`. Voir
`docs/agents/issue-tracker.md`.

### Triage labels

Les cinq rôles standard (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`), écrits sur
la ligne `Status:` de chaque ticket. Voir `docs/agents/triage-labels.md`.

### Domain docs

Un seul contexte : `GLOSSARY.md` et `docs/adr/` à la racine, créés au besoin. Voir `docs/agents/domain.md`.
