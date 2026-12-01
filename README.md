<h1 align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="branding/wavhunt-lockup.svg">
  <img src="branding/wavhunt-lockup-light.svg" alt="Wavhunt" width="420">
</picture></h1>

<p align="center">
  <b>Hunt down the lossless files behind your SoundCloud playlists, and get them into rekordbox.</b><br>
  A free desktop app for DJs · Windows · MIT licensed
</p>

<p align="center"><img src="docs/screenshots/library.png" alt="Wavhunt: your SoundCloud playlists with the status of every track" width="900"></p>

> [!NOTE]
> The interface is in French for now. This README gives the French labels in *italics* so you can find your way around.

## Why

A lot of underground club music lives on SoundCloud: hard techno, schranz, gabber, frenchcore… But what you hear
there is a stream, not a file you want to play on a big system. The real WAV or 320 is usually behind the track's
**Buy it** link: a free download gate (Hypeddit, Droploud, ToneDen…), a Bandcamp *name your price*, a store
(Beatport, Bandcamp, Traxsource…), or sometimes the official **Download** button.

Keeping track of which tracks you already have, which ones are free behind a gate, which ones you need to buy and
which ones are nowhere to be found quickly turns into a spreadsheet nightmare. Wavhunt keeps that list for you.

## What it does

- **Follows your SoundCloud playlists and likes.** Paste a playlist link, click *Synchroniser*.
- **Tells you how to get each track.** It follows every *Buy it* link to see where it really leads (gate, store,
  lossy-only store, streaming only, dead link) and sorts your tracks accordingly. Links in the track description
  count too, including the smart links (Linkfire, FanLink, bit.ly…) and their *Free Download* buttons, and a
  Dropbox / Drive / WeTransfer link posted by the artist. Gates are never skipped: you still land on the gate.
- **Knows what you already have.** It scans your music folder and matches files to tracks by name and duration,
  even messy names like `[INNERGATE RECORDS] KUKO - VOICEMAIL.wav` or `3Litres.mp3`.
- **Catches downloads as they land.** While the app is open it watches your Downloads folder, including the `.zip`
  files that gates hand out. One click moves the file into your folder, renames it `Artist - Title.wav` and links it.
- **Flags low quality.** Stream rips and low-bitrate MP3s are marked *LQ*.
- **Gets your files ready for rekordbox.** It fills in title, artist, genre, label and artwork inside the files
  (WAVs from gates usually have none), so *Import Folder* just works, and can keep an AIFF copy of your library
  so WAVs show their artwork too, without touching your originals. Optionally, a `rekordbox.xml` brings your
  SoundCloud playlists along.
- **Finds the key of every file.** A neural network trained on electronic music
  ([OpenKeyScan](https://openkeyscan.com)'s model) runs on your computer in the background. The key shows up in
  Camelot, classic or Open Key notation, goes into `rekordbox.xml` and the files' own tags, and you can correct it
  by hand. Keys the model isn't sure about are marked with a *?*.
- **Handles files that aren't on your playlists.** Search SoundCloud or paste a track link: the track joins your
  library tagged *hors playlists* (off-playlist) and keeps syncing. Add it to a playlist later and the tag goes away.
- And more: a player with waveform, covers, notes, *to buy* and *nowhere to be found* lists, duplicate detection,
  alternate versions (extended, radio edit…), 8 accent colours.

<p align="center"><img src="docs/screenshots/track.png" alt="A track that is a free download behind a Hypeddit gate" width="900"></p>

## What it doesn't do

- **No stream ripping.** Wavhunt never downloads SoundCloud streams. It downloads a file only through the official
  *Download* button, with your own account, and otherwise sends you to the artist's link.
- **No bypassing.** Gates and stores are opened in your browser: you still follow, like, repost or pay. That's the
  deal with the artists, and the whole point.
- **Nothing leaves your computer.** Your library, settings and token stay on your machine.

## Getting started

### Download the app

Get the latest version from the **[Releases page](../../releases/latest)**:

| System | File | First launch |
|---|---|---|
| Windows 10/11 | `Wavhunt-windows.exe` | Windows may say *"Windows protected your PC"* because the app isn't signed: click **More info → Run anyway**. |
| macOS (Apple Silicon) | `Wavhunt-macos.zip` | Unzip, move **Wavhunt** to Applications, then **right-click → Open** the first time (unsigned app). |
| Linux (x86-64) | `Wavhunt-linux.tar.gz` | Extract and run `./wavhunt` in a terminal: the interface opens in your browser. |

Nothing to install: double-click and go. The macOS and Linux builds are newer and less tested than the Windows one.

### Or run it from the source code

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/). On Windows, tick
   **"Add python.exe to PATH"** during setup.
2. Download Wavhunt: green **Code** button → **Download ZIP**, then unzip it wherever you like.
3. In the unzipped folder, open a terminal (Windows: right-click an empty area → **Open in Terminal**) and run:
   ```
   python -m pip install -r requirements.txt
   ```
4. Double-click **`Wavhunt.pyw`** (or run `python manager.py`). The app opens in its own window.

On Windows, `lancer.cmd` does the same with a console window, which is handy to see what's going on.

## First steps

1. **Add your playlists**: click **+** next to *Playlists* in the sidebar and paste a SoundCloud playlist link
   (share links and mobile links work too). The sync starts right away.
2. **Check the settings** (*Paramètres*, bottom of the sidebar): your music folder (*Dossier des sons*), the folders to
   watch for downloads (your Downloads folder by default), and optionally your profile link to follow your likes.
3. **Work through the lists**: open a track, click its *Free DL* or store button, get the file. When it lands in
   your Downloads, Wavhunt shows it at the bottom right: click *Importer*.
4. **Import into rekordbox** (see below) and prepare your USB as usual.

## Track statuses

| Status | French label | Meaning | What to do |
|---|---|---|---|
| In your folder | *En local* | a file in your music folder is linked to the track | nothing |
| SoundCloud download | *DL SoundCloud* | the track has the official Download button (rare) | automatic with a token, otherwise click Download on SoundCloud |
| Free download | *Free DL (support)* | *Buy it* leads to a gate (Hypeddit, Droploud, ToneDen…) or a Bandcamp *name your price* | do the gate; the file is detected when it arrives |
| To buy | *À acheter* | *Buy it* leads to a store (Beatport, Bandcamp, Traxsource…; iTunes/Amazon are flagged as lossy) | buy it; the file is detected when it arrives |
| No download | *Aucun DL* | no *Buy it*, or a link that only leads to streaming services | look elsewhere, ask the artist, or hide it (*Ignorer*) |

Bandcamp and Beatport pages are not visited (they block bots): for those, Wavhunt relies on the button text
("Free DL", "Name your price"). Link checks are cached.

**Likes.** Your likes are synced too, but a liked track only enters your list if you already have the file or click
*Je le veux* (I want it) in *Likes à trier*. The rest stays out of your counts and out of rekordbox.

**Inbox.** *Inbox* lists the audio files in your watched folders (zips included) that look like a missing track.
Files that don't look like anything in your list (`YOSHI TOMSKU EDIT M1.wav`) go to *Fichiers non liés* (unlinked
files), section *Dans tes Téléchargements*: pick the right track in the *Correspond à* column, or click
**SoundCloud…** to search for it (or paste its link); it joins your list and the file is imported. Samples, stems or
anything you don't want to link: click the **×** to ignore it. Ignored files go to a folded *Fichiers ignorés* section
at the bottom of the page (nothing is deleted), where *Ne plus ignorer* brings them back.

<p align="center"><img src="docs/screenshots/soundcloud-search.png" alt="Finding a local file's track on SoundCloud" width="900"></p>

## Importing into rekordbox

DJ software and CDJs read title, artist and artwork **from the file itself**. Many files from gates don't have any
(WAVs with no tag at all, MP3s whose tag only holds encoder info), so they show up untitled and without artwork.

1. **Write the tags.** In *Paramètres* → *rekordbox*, click **Écrire les tags** (write tags). Wavhunt fills in title,
   artist, genre, label, SoundCloud link and cover wherever they are missing, in WAV, AIFF, MP3 and M4A files. The audio is
   never touched, existing tag data (Serato cues, BPM…) is kept, files that already have a title, an artist and a cover
   are left alone, and every change is written to a verified copy first. New files (imports, links, downloads) get
   the same treatment automatically; there's a switch to turn that off.
   For WAV files, rekordbox (and Windows) read the RIFF *INFO* block, not ID3, so Wavhunt fills in title, artist and
   album there too.
2. **Optional, for WAV covers: an AIFF folder next to yours.** rekordbox and CDJs don't show artwork for WAV files:
   the format has no proper place for it, so rekordbox only keeps it in its own database. AIFF holds **exactly the
   same uncompressed audio** (no quality loss at all, only the byte order changes) and keeps title, artist and artwork
   inside the file, where rekordbox, CDJs, Serato and Traktor all read them.
   **Your files are never changed.** In *Paramètres* → *rekordbox*, **Créer / mettre à jour le dossier AIFF** builds a
   folder next to your music folder (`<your folder> AIFF` by default, or any folder you pick) where every 16/24-bit WAV
   is copied as AIFF (checked sample by sample) and every other file is copied as is, all with tags and artwork
   (M4A files stay M4A: rekordbox reads them natively, and converting AAC to AIFF would only make them bigger). Run it
   again to add what's new, or turn on the switch to keep it up to date automatically (sync, imports, downloads); with
   the switch on, `rekordbox.xml` points to that folder too. It takes as much disk space as your music.
3. **Import a folder.** In rekordbox, *File* → *Import* → **Import Folder**, and pick **one** of the two: your music
   folder (original files) or the AIFF folder (artwork for WAVs). Titles, artists and artwork come straight from the
   files.
4. **Tracks already in your collection:** select them → right-click → *Reload Tag*.

### Keys

Wavhunt analyses the key of every file in the background (about 1 to 2 seconds per file, nothing is sent anywhere)
with the model of [OpenKeyScan](https://github.com/rekordcloud/openkeyscan-analyzer), a convolutional network trained
on electronic music. It finds the same keys as OpenKeyScan itself (158 out of 159 files on a test library; the
other one was an MP3 the model hesitated on), without having to install it. WAV, AIFF, FLAC, MP3 and OGG are read
directly; M4A, AAC and Opus are decoded with ffmpeg if it is installed (`ffmpeg` in the PATH, or
`python -m pip install imageio-ffmpeg`), otherwise they stay without a key.

- The key appears in the *Clé* column and in the track sheet, in the notation you pick in *Paramètres* → *rekordbox*
  (Camelot `8A`, classic `Am`, Open Key `1m`). A **?** means the model hesitated (confidence under 40 %): check it by
  ear, the sheet shows its second choice. Pick another key in the sheet to correct it.
- It goes into `rekordbox.xml` (*Tonality*) and, with **Écrire les tags** or for every new file, into the file's
  `TKEY` tag (classic notation; `initialkey` in M4A), which rekordbox, Serato and Traktor read. A key already in the file (from the label
  or another tool) is never overwritten, unless you correct the key by hand; the sheet shows it if it differs.
- **Key of a passage.** On hard music the distorted kick (often tuned) can hide the melody. In the track sheet,
  **Trouver la mélodie** proposes the most melodic passages (no kick or bass, clear notes), each with its key; drag on
  the player's waveform to pick another one, **Analyser ce passage**, and **Utiliser cette tonalité** if it sounds right.
- In rekordbox, untick **KEY** in *Preferences* → *Analysis* so that rekordbox keeps these keys instead of computing
  its own.

### BPM and beatgrid

On hard techno, rekordbox's own analysis often locks onto the offbeat (the distorted tail of the kick and the bass
rise about 100 ms after the beat), so the grid and the phrases are half a beat off; it also sometimes reads 80
instead of 160, or "almost round" tempos like 159.97 that drift. Wavhunt places the grid on the **attack of the kick**
(spectral flux between 120 Hz and 4 kHz), with an exact BPM (a whole number whenever that keeps every kick within
4 ms over the whole track), and works out which beat is the first of the bar.

- The BPM shows up in the *BPM* column and in the track sheet; a **?** means the kick isn't regular enough (tempo
  changes, long parts without a kick): rekordbox keeps its own grid for that track.
- The grid goes into `rekordbox.xml` (`TEMPO`) and the BPM into the file's `TBPM` tag. For MP3s with a gapless
  header (LAME, FFmpeg), the grid is shifted by the encoder delay (about 25 ms), which rekordbox doesn't trim.
- A beatgrid can't travel inside an audio file, only in `rekordbox.xml`: a folder brought in with *Import Folder*
  has no grid, so rekordbox has to compute one (that's why its **BPM/Grid** box can't be unticked then). Instead,
  in the *rekordbox xml* node, right-click a playlist → **Import To Collection** (this also replaces the data of
  tracks already in your collection), untick **KEY** (and **BPM/Grid** if rekordbox lets you) in *Preferences* →
  *Analysis*, keep **Phrase**, and run the analysis for waveforms and phrases. Check on a few tracks that the grid
  is still on the kick; if rekordbox recomputed it, import from the XML again.

### Optional: your SoundCloud playlists with rekordbox.xml

Wavhunt also writes a `rekordbox.xml` with your tracks grouped in a **SoundCloud** folder, one playlist per SoundCloud
playlist, plus *likes* and *hors playlists*. It is rewritten after every sync, import or link.

1. rekordbox → *Preferences* → *Advanced* → *Database* → *rekordbox xml* → *Imported Library*: pick `rekordbox.xml`
   (its path is in *Paramètres* → *rekordbox*, with a *Copier* button).
2. *Preferences* → *View* → *Layout*: tick *rekordbox xml* so it shows up in the tree.
3. In the tree: *rekordbox xml* → *Playlists* → *SoundCloud*, right-click a playlist → *Import Playlist*.

## SoundCloud token (optional)

Only needed to download automatically the few tracks that have the official *Download* button. SoundCloud only serves
those files to a signed-in account.

1. On soundcloud.com, signed in: press F12 → *Application* tab (Chrome/Edge) or *Storage* (Firefox) → *Cookies* →
   `https://soundcloud.com`.
2. Copy the value of the `oauth_token` cookie (a long string starting with `eyJ`).
3. Paste it in *Paramètres* → *SoundCloud*. Wavhunt checks it with SoundCloud and stores it locally. It is never shown
   again.

This token gives access to your account: never share it. SoundCloud renews it every 24 hours. The settings show when
it expires, and the sync tells you when it needs a fresh one.

## Your data and your privacy

Settings and library live in your user folder, not next to the program:

| System | Folder |
|---|---|
| Windows | `%APPDATA%\Wavhunt` |
| macOS | `~/Library/Application Support/Wavhunt` |
| Linux | `~/.local/share/Wavhunt` |

It holds `config.json` (settings), `library.json` (your library), `links.json` / `cache.json` (caches), `app.log`
(the log) and, if you add one, `oauth_token.txt`. Set the `WAVHUNT_DATA` environment variable to use another folder.

About your Downloads folder: Wavhunt lists the names of the audio files and the contents of zips, and reads the header
of files that look like a missing track (format, quality). It never moves anything unless you click *Importer*. When
the app is closed, nothing is watched; when you open it again, the Inbox still finds everything.

The only network requests go to SoundCloud (playlists, likes, search, covers) and to the *Buy it* links of the tracks
you don't have yet (to see where they lead).

## Command line

```
python manager.py                  # the app (window); falls back to the browser without pywebview
python manager.py serve            # the interface in your browser, on http://127.0.0.1:8765
python manager.py sync             # sync from the command line (--no-download, --no-covers)
python manager.py rekordbox        # rewrite rekordbox.xml
python manager.py app --smoke-test # open the window, check the library loads, close
```

## Configuration

Everything is editable in *Paramètres*, and stored in `config.json`:

| Key | Default | |
|---|---|---|
| `playlists` | `[]` | followed playlist links (also editable from the sidebar) |
| `likes` | `""` | `soundcloud.com/<you>/likes` to follow your likes (empty = off) |
| `tracks_dir`, `covers_dir` | `Music/Wavhunt`, `Music/Wavhunt/covers` | your music folder and the covers folder |
| `inbox_dirs` | your Downloads folder | folders watched by the Inbox |
| `rekordbox_xml` | `""` | path of `rekordbox.xml` (empty = inside the music folder) |
| `filename_template` | `{artist} - {title}` | name of downloaded/imported files (`{artist}`, `{title}`, `{uploader}`, `{id}`) |
| `cover_size`, `download_covers` | `t500x500`, `all` | cover size (`original` possible) and which covers to download (`all` / `downloaded`) |
| `match_threshold`, `alt_threshold` | `0.75`, `0.85` | how strict automatic matching and alternate versions are |
| `lq_kbps` | `250` | bitrate under which a file is flagged LQ |
| `rekordbox_folder` | `SoundCloud` | name of the playlist folder in `rekordbox.xml` |
| `sync_on_start` | `false` | sync when the app opens |
| `aiff_enabled`, `aiff_dir` | `false`, `""` | keep an AIFF copy of your library up to date for rekordbox (empty folder = `<music folder> AIFF`) |
| `write_tags` | `true` | fill in title/artist/key/cover in new WAV/AIFF/MP3/M4A files (import, link, download) |
| `detect_keys`, `key_notation` | `true`, `camelot` | analyse the key, BPM and beatgrid of your files in the background; key notation shown (`camelot`, `classic`, `openkey`) |
| `export_grid` | `true` | write BPM and beatgrid into `rekordbox.xml` |
| `ui_accent`, `ui_density` | `acid`, `comfortable` | accent colour and list density |

## Troubleshooting

- **The sync fails right away.** SoundCloud may have changed its website. Check the log (*Journal*, or `app.log` in
  your data folder) and open an issue with the error line.
- **A file isn't recognised.** Use *Fichiers non liés* (unlinked files) or the track's *Trouver un fichier…* button
  to link it by hand.
- **Something else.** Open an issue with what you did, what you expected, and the end of `app.log`. Never paste your
  token.

## Code layout

```
manager.py        command-line entry point (python manager.py …)
Wavhunt.pyw       double-click launcher (no console window)
wavhunt/          the Python side, one module per job; each one only imports the ones above it:
  core.py           app folders, settings, log, library file, SoundCloud token, paths
  matching.py       title clean-up, matching files to tracks
  audio.py          file format and quality, waveform, WAV → AIFF
  keydetect.py      key of an audio file (OpenKeyScan's model with numpy + onnxruntime; ffmpeg for m4a/aac/opus)
  beatgrid.py       BPM and beatgrid of an audio file, placed on the kick's attack (numpy)
  keys.py           key notations, per-file analysis cache (key + grid), a track's key
  soundcloud.py     SoundCloud API client
  links.py          "Buy it" links (gates, stores)
  library.py        a track's entry and status
  tags.py           tags inside the files (title, artist, key, cover)
  rekordbox.py      AIFF folder, rekordbox.xml
  analysis.py       background key and beatgrid analysis
  sync.py           SoundCloud sync
  inbox.py          downloaded files waiting to be sorted
  api.py            what the interface does to the library
  adopt.py          tracks added by hand (not in your playlists)
  settings.py       settings and token
  server.py         local web server (interface, API, audio)
  desktop.py        app window (pywebview)
  cli.py            command line
  models/           the key model (openkeyscan.onnx) and its licence
tools/keymodel/   export_onnx.py (PyTorch → ONNX) and parity.py (checks Wavhunt's keys against OpenKeyScan's)
ui/index.html     the page structure and the icon set
ui/css/           base.css (colours, controls) · layout.css (window) · views.css (lists and tables)
                  settings.css · overlays.css (track sheet, player, dialogs, notifications)
ui/js/            core.js (helpers, state, API calls) · tracks.js · drawer.js · sc-find.js · files.js
                  settings.js · player.js · app.js (navigation, events, start-up)
branding/         logo sources and exports
```

There is no build step for the interface: `index.html` loads the scripts in order as plain `<script defer>` files that
share one global scope, and `app.js` starts the app. A change shows up the next time the page loads.

## Building a release

`.github/workflows/release.yml` builds the three versions with PyInstaller on GitHub's machines and publishes them:

```
git tag v0.3.1
git push origin v0.3.1
```

Keep `__version__` in `wavhunt/__init__.py` in step with the tag. To try a build without publishing anything:
*Actions* tab → *Release* → *Run workflow*; the files show up under the run's *Artifacts*.

## The logo

The icon and wordmark live in `branding/` (SVG, PNG from 16 to 512 px, `wavhunt.ico`), all generated from one
geometry without any font: `python branding/build.py`. W, Λ and V share the same slope and spacing, so "WAV" reads
as a triangle wave.

## Disclaimer

Wavhunt is an independent project. It is not affiliated with SoundCloud, AlphaTheta / Pioneer DJ (rekordbox), or
any store or download gate. It reads SoundCloud the way the website does, so it can break when SoundCloud changes
things. Respect the artists: get your files the way they offer them.

## License

Wavhunt is released under the [MIT](LICENSE) license. It relies on
[requests](https://github.com/psf/requests) (Apache-2.0), [pywebview](https://github.com/r0x0r/pywebview) (BSD-3-Clause)
and [mutagen](https://github.com/quodlibet/mutagen) (GPL-2.0-or-later, used to edit tags), and for keys on
[numpy](https://github.com/numpy/numpy) (BSD-3-Clause), [onnxruntime](https://github.com/microsoft/onnxruntime) (MIT)
and [python-soundfile](https://github.com/bastibe/python-soundfile) (BSD-3-Clause, with libsndfile, LGPL-2.1).
The key model comes from [openkeyscan-analyzer](https://github.com/rekordcloud/openkeyscan-analyzer) (MIT, © 2025
Alexander Sommer, see [`wavhunt/models/OPENKEYSCAN-LICENSE.txt`](wavhunt/models/OPENKEYSCAN-LICENSE.txt)), itself
based on [MusicalKeyCNN](https://github.com/a1ex90/MusicalKeyCNN) and on Korzeniowski & Widmer's work. The
ready-to-run builds bundle these libraries; their source code is available at the links above.
