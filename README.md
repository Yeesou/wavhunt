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
  lossy-only store, streaming only, dead link) and sorts your tracks accordingly.
- **Knows what you already have.** It scans your music folder and matches files to tracks by name and duration,
  even messy names like `[INNERGATE RECORDS] KUKO - VOICEMAIL.wav` or `3Litres.mp3`.
- **Catches downloads as they land.** While the app is open it watches your Downloads folder, including the `.zip`
  files that gates hand out. One click moves the file into your folder, renames it `Artist - Title.wav` and links it.
- **Flags low quality.** Stream rips and low-bitrate MP3s are marked *LQ*.
- **Exports to rekordbox.** It writes a `rekordbox.xml` with one playlist per SoundCloud playlist and clean
  artist/title/genre/label tags, which is handy for WAVs that have no tags at all.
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

**Inbox.** *Inbox* lists the audio files in your watched folders (zips included) that look like a missing track. If a
name means nothing (`YOSHI TOMSKU EDIT M1.wav`), tick *fichiers sans correspondance* and search in the
*Correspond à* column, or search SoundCloud from there.

<p align="center"><img src="docs/screenshots/soundcloud-search.png" alt="Finding a local file's track on SoundCloud" width="900"></p>

## Importing into rekordbox

`rekordbox.xml` contains the tracks you have, grouped in a **SoundCloud** folder with one playlist per SoundCloud
playlist, plus *likes* and *hors playlists*. It is rewritten after every sync, import or link.

1. rekordbox → *Preferences* → *Advanced* → *Database* → *rekordbox xml* → *Imported Library*: pick
   `rekordbox.xml` (the *Export rekordbox* link at the bottom of the sidebar shows where it is).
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
| `ui_accent`, `ui_density` | `acid`, `comfortable` | accent colour and list density |

## Troubleshooting

- **The sync fails right away.** SoundCloud may have changed its website. Check the log (*Journal*, or `app.log` in
  your data folder) and open an issue with the error line.
- **A file isn't recognised.** Use *Fichiers non liés* (unlinked files) or the track's *Trouver un fichier…* button
  to link it by hand.
- **Something else.** Open an issue with what you did, what you expected, and the end of `app.log`. Never paste your
  token.

## Building a release

`.github/workflows/release.yml` builds the three versions with PyInstaller on GitHub's machines and publishes them:

```
git tag v0.3.1
git push origin v0.3.1
```

Keep `__version__` in `manager.py` in step with the tag. To try a build without publishing anything:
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

[MIT](LICENSE)
