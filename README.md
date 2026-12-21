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
- **Handles tracks that aren't on SoundCloud at all.** A track bought on Bandcamp or sent by a friend gets its own
  sheet, filled in from the file's tags, or created beforehand without a file from its origin link, tagged *hors
  SoundCloud*: it lives like the others and the sync never touches it.
- And more: a player with a waveform for every format (WAV, AIFF, FLAC, MP3, OGG; M4A, AAC and Opus with ffmpeg),
  covers, notes, *to buy* and *nowhere to be found* lists, duplicate detection, alternate versions (extended, radio
  edit…), 8 accent colours.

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
*Importer* puts the file in your sounds folder, renamed and linked: **moved** when it's on the same drive (your
Downloads, JDownloader), **copied** when it comes from another drive (a friend's USB stick, an external disk: the
original is left alone), extracted when it's in a zip. A file copied or extracted this way isn't offered again,
unless it changes or its copy in your sounds folder disappears (the track needs it again).
Files that don't look like anything in your list (`YOSHI TOMSKU EDIT M1.wav`) go to *Fichiers non liés* (unlinked
files), section *Dans tes Téléchargements*: pick the right track in the *Correspond à* column, or click
**SoundCloud…** to search for it (or paste its link); it joins your list and the file is imported. Samples, stems or
anything you don't want to link: click the **×** to ignore it. Ignored files go to a folded *Fichiers ignorés* section
at the bottom of the page (nothing is deleted), where *Ne plus ignorer* brings them back.

**Tracks that aren't on SoundCloud.** For a track that has no SoundCloud page (bought on Bandcamp, ripped from your own
vinyl, sent by a friend, like *Y que fue*), click **Sans SoundCloud…** on its file, in *Fichiers non liés* or in the
*Inbox*. The sheet is filled in from the file's tags (artist, title, genre, label, year, embedded cover), or from its
name (`Artist - Title`) when it has none; nothing is written while it's read. Correct what you need (artist and
title are required: they name the imported file and the cover), add the link to its page (Bandcamp, YouTube…) if you
want, and pick the cover: the file's own, an image from anywhere on your disk (only read, and only if it really is a
JPEG, PNG or WebP), or none. The cover is copied into your covers folder (the image you picked stays where it is).
Then **Créer le son**:
- a file from your sounds folder (*Fichiers non liés*) is linked where it is; a file from the *Inbox* (or a file in
  one of its zips) is imported like any other: moved, copied or extracted, and renamed `Artist - Title`;
- the track joins your list with the *hors SoundCloud* tag and has an entry of its own in the sidebar, next to
  *Hors playlists*. It is *En local* and gets its versions, grid, key, tags, AIFF copy and place in
  `rekordbox.xml`, like a SoundCloud track. Its link icon (and its sheet) opens its own page instead of SoundCloud,
  or shows nothing if it has no link;
- the sync never asks SoundCloud about it, never rewrites its sheet, never marks it as removed and never guesses a
  cover for it; it follows its files when you move or rename them, and attaches its other versions as usual;
- its files are protected like those of any track: *Fichiers non liés*, *Doublons* and the clean-up never offer them;
- it's refused while a sync is running, when the file is outside your sounds folder (to link) or your watched folders
  (to import), when it's hidden (name starting with `.`, like macOS `._` files, or Windows hidden attribute), already
  linked to a track (even written differently, or through a hard link), already imported, or ignored by you. Those
  are said as soon as you click **Sans SoundCloud…**, before you fill in the sheet. It's also refused when the covers
  folder can't be found (unplugged drive) or written to;
- a file another program keeps open can't be moved: the import says so and leaves it where it was, without a
  half-made copy in your sounds folder (this goes for every import). If the import fails, the track and its copied
  cover are removed again. The creation is written to the *Journal*.

  You can also create a track you don't have yet, with no file: click **Nouveau son hors SoundCloud** at the top of
  the *Sons* view. It opens the same sheet (no file cover option: an image from your disk or none). Its status comes
  from its origin link, through the same analysis and cache as SoundCloud *Buy it* links: a store (Bandcamp,
  Beatport…) gives *À acheter*, a download gate *Free DL*, anything else or no link *Aucun DL*. It appears in *À
  acheter* or *Introuvables* according to that status with their filters, and changing its link in the sheet
  recomputes it. When a matching file arrives in the *Inbox*, the Inbox offers it and it's imported like a SoundCloud
  track's file; a file dropped in your sounds folder is attached automatically by the next sync, with the same
  threshold as for a SoundCloud track. Its creation is written to the *Journal*. Creating from a file checks no
  origin link (no network); the link-check cache (`links.json`) is written only once a creation or change succeeds,
  never on a refusal or failure.

  A track that isn't on SoundCloud keeps an editable sheet: change its artist, title, genre, label, year, link or cover
  whenever you want (artist and title still required). Its cover can be kept, taken from its main file, picked as an
  image from anywhere on your disk or removed; the new cover is copied into your covers folder and the previous copy
  stays on disk (nothing is deleted). A new artist or title follows everywhere: the names shown for its versions,
  `rekordbox.xml`, the title, artist and album tags of its files (when *taguer les fichiers* is on, without overwriting a
  tag you put yourself) and its AIFF-folder copies (when that folder is kept up to date), including for versions
  remaining after its main file is gone. Changing its link only checks it again when the track has no file yet (a track
  with a file keeps its status and no link is visited); if the sheet or the link changed in the meantime the save is
  refused — reopen the sheet. The change is refused while a sync is running, and written to the *Journal*. SoundCloud
  tracks keep a read-only sheet. **Retirer de ma liste** in the same sheet removes the track only after a confirmation:
  the server first shows an overview of what is lost (the typed sheet, its notes, the hand-set grid and corrected key
  of its main version, and for each other version its typed mix name, hand-set grid and corrected key) and what stays
  (the linked files and other versions, if any, which go back to *Fichiers non liés* with their sizes — a file missing
  on disk is marked as such —, the copied cover, and the AIFF copies, each with its size). Once confirmed, the list is
  checked again (refused while a sync is running), the track leaves your list and `rekordbox.xml`, and no file is
  deleted or moved; the removal is written to the *Journal*. It's final: to get the track back, create it again or
  link its file.

  When the track turns up on SoundCloud, click **Lier à SoundCloud…** in its sheet: search SoundCloud or paste the
  track's link (the same search as *Trouver sur SoundCloud*), pick the track, then check the overview and confirm.
  The overview says which case applies, what changes in the sheet and what is kept; nothing is written before you
  confirm, and the overview itself never writes anything (it also works during a sync). The confirmation says no file
  is deleted but that the link is irreversible. The real action is refused while a sync is running, and the server
  checks everything again at that moment (an overview can have gone stale; if a link it has to check changed in the
  meantime it is refused — reopen the link). The link-check cache is written only once the link succeeds. The action:

- if the SoundCloud track isn't in your library yet, your track takes its SoundCloud id and sheet, built like a
  SoundCloud track added by hand (it becomes a track added by hand, *hors playlists* when it's in none of your
  playlists), and loses the *hors SoundCloud* tag and its origin link. It keeps its files, versions, mix names,
  manual grids and keys, notes, and its copied cover unless SoundCloud provides real artwork (the uploader's avatar
  doesn't count; the old copy stays on disk);
- if the SoundCloud track is already in your library, the two merge into it and the *hors SoundCloud* track leaves
  the list. If the SoundCloud track had no file, it gets the main file and other versions of your track; if it
  already had one, it keeps it and your files become other versions, except those it already cites. Version data and
  corrections follow their files (for files the SoundCloud track already cites too, unless it has its own data for
  them), notes are joined end to end, and the lists (*Pas un doublon*, rejected and replaced files, twin references)
  are merged; your copied cover is kept only when the SoundCloud track has neither its own cover nor real SoundCloud
  artwork. A SoundCloud track that isn't in your list (a like outside your playlists without a file, say) becomes
  added by hand so the merged track stays in your list. Two files of the same mix are then offered by the *Doublons*
  screen like any others.
  No file is deleted or moved: files, the old copied cover and the AIFF copies stay on disk. The next sync treats
  the linked track as any SoundCloud track (added by hand, or in its playlists). The link is written to the *Journal*.

**Versions in the list.** Each version of a track (its main file and its *other versions*) has its own row in
*Sons*, under the name it gets everywhere (see *How a track's versions are named* below): `HOMICIDE` and
`HOMICIDE (Extended Mix)` are two rows. A track with a single version keeps a single row, as before.
- A row shows its version's duration, key, BPM and file (format, quality). The duration is measured in the file; when
  the file doesn't give it, the main version shows SoundCloud's and another version shows `—` (SoundCloud's is the
  main mix's). The cover, artist, playlists, status, genre and date are the track's, on every row.
- The search looks at each row's name and mix, and at the track's artist and other details (SoundCloud title, genre,
  label, tags, notes): `homicide` shows every version of HOMICIDE, `extended` the Extended Mixes, main files included.
  The *Original Mix* a main file gets when its name has no mix in it is shown nowhere, so it isn't searched either.
- A track whose main file is gone (deleted, or linked to another track) keeps its row, without a file and not
  *En local*, and its other versions still on disk keep theirs, playable, until the sync makes one of them the main
  file. *Principale* in the sheet does it right away. While it has no main file, its remaining versions still get
  their names in `rekordbox.xml`, their tags and their AIFF-folder copies, and follow an artist or title change.
- Sorting applies to rows. When rows tie, a track's versions stay together, the main one first.
- The counts (sidebar, status chips, total under the list) count tracks, not rows: HOMICIDE and its Extended Mix
  count as one.
- A row's play button plays its version, and the player shows its name. Clicking a row opens the track's sheet with
  that version selected: its file comes first in *Fichier local*, and its row is highlighted in *Versions*.
- The key correction and the grid editor work per version: click an other version's row (or its BPM in the list) and
  key and grid changes apply to that version's file only. Each version has its own manual grid and key, its own tags
  and its own AIFF copy; they follow the file when it becomes the main one, is renamed or moves to another track.
  Changes tied to a version's file (mix name, grid, key, *Ce n'est pas une version…*) are only accepted for a file
  of the track inside your sounds folder.

**The Versions section of the sheet.** As soon as a track has a choice to make (two versions or more, or other
versions left without a main file), its sheet has a *Versions* section, one row per file, the main one first:
- the **mix name**, editable right in the row: type `No Predrop` and press Enter (Escape cancels). Empty the field to
  go back to the name guessed from the file. A version whose mix can't be guessed is tagged **à nommer** (to name).
  Under it, the name the version gets everywhere, its duration and its file;
- **Écouter** plays that version; **Principale** makes it the main file (the main row is tagged *principale*);
- **Ce n'est pas une version…** is for a remix or another DJ's edit filed here by mistake. Nothing happens before
  you confirm: the confirmation says what goes with it (the mix name you typed for it, its hand-set grid, its
  corrected key), the link to its AIFF-folder copy (the copy itself stays in the AIFF folder), and what you'll have
  to do again if you ever link it back (type the mix name, set the grid, set the key again). Once confirmed (the list
  is checked again at that moment; refused while a sync is running), the file leaves the track's versions and goes
  back to *Fichiers non liés*, where you can import it as a track of its own. It isn't moved or deleted, and the sync
  never attaches it to this track again. It's final: to make it a version of the track again, link the file again
  (*Lier comme version*) and redo its settings. The main row has no such button: use *Délier*, or make another
  version the main one first.

**Replaced files and other versions.** When a better file replaces a track's file (import, link), the old one stays
in your sounds folder, in *Fichiers non liés*: Wavhunt remembers it was replaced, and the sync never links it again
on its own (neither as an *other version* of the track, nor to a second SoundCloud entry of the same song).
Otherwise it would reach rekordbox as a duplicate (`Adrenalin` next to `Adrenalin`).
The sync also never attaches as an *other version* a file that lasts as long as the track's main file (±2 s): that's
the same mix in another file, not an Extended or a Radio Edit. Linking such a file by hand still works, and
*Fichiers non liés* points it out (« même durée que le fichier de … : sans doute le même mix »).

**Remixes filed as versions.** A remix is a track of its own, with its own SoundCloud page: never a version. Wavhunt
spots an *other version* whose file name carries a remix credit (a group in parentheses or brackets ending in
« Remix », like `(Ikkhi Remix)`) that is in neither the track's title nor its main file's name. `Fugue 451 (Von Bikräv
Remix)` is that remix, so its files stay versions; the main file is never picked. Only files directly in your sounds
folder are picked, where *Fichiers non liés* will show them afterwards; one in a sub-folder or elsewhere stays as it
is. When there are some, they're listed at the top of *Fichiers non liés*, under *Remixes rangés comme versions (N)*,
grouped by track; each shows what leaving the versions will lose (typed mix name, hand-set grid, corrected key) and
that its AIFF copy stays on disk. **Les sortir des versions…** asks for confirmation (listing those lost settings and
noting that the AIFF copies remain), then takes them out of the track's versions:
- no file is touched (moved, renamed or deleted). They go back to the *Fichiers non liés* list, and leave
  `rekordbox.xml` until you link them to their own track;
- their AIFF-folder copy stays on disk (only its link to the old track goes), and so do their key and grid analyses
  in `keys.json` (kept per file); their track-level version settings (typed mix name, hand-set grid, corrected key)
  are forgotten, like with *Ce n'est pas une version…*;
- Wavhunt recomputes the list when you confirm, and only touches the files you saw that are still filed as remixes.
  A file gone from disk in the meantime is reported and left alone, without stopping the others; the result toast
  warns and lists the settings actually lost;
- it's refused while a sync is running, and each file is written to the *Journal*.

The sync never attaches such a file as an other version, whether you took it out or it just arrived. It stays in
*Fichiers non liés*, where the sync links it to its own SoundCloud track when that track is in your list without a
file. Otherwise *Fichiers non liés* says « remix (…) : un autre son que … » instead of offering *Lier comme version*,
and **SoundCloud…** finds it. Like any unlinked file, it would be listed by the clean-up of unlinked files below
until you link it. An edit by another DJ (`JALO KICK EDIT`) isn't spotted: take it out with *Ce n'est pas une
version…* in the *Versions* section of the track's sheet.

**Missing, moved or renamed files.** The sync never drops a link just because a file can't be found for a moment:
- *Sounds folder not found* while tracks are linked in it (drive unplugged, folder renamed): the sync stops with a
  message and changes nothing. Plug the drive back in, or pick the right folder in *Paramètres*.
- *A file moved or renamed inside your sounds folder* (same name in a moved folder, or the same audio under another
  name, recognised from its key analysis): everything follows it: link, other versions, AIFF copy, hand-set grid,
  corrected key, typed mix name, ignored files, key analysis and rekordbox settings. A file already linked to another
  track is never taken.
- *A main file that's gone*: its link is kept while its folder is missing (unplugged drive), otherwise for 3 syncs
  (time to bring it back from the Recycle Bin). Meanwhile it doesn't count as *En local*, and another file that matches
  the track can take its place. After that, the link goes, and one of the track's other versions, if any, becomes the
  main file.

Changes you make while a sync is running are kept: the sync only writes what it changed itself.

**Deleting a duplicate file.** When an unlinked file in your sounds folder is the same mix as a track's main file
(same duration ±2 s) and that main file is at least as good, *Fichiers non liés* marks it as a duplicate
(« doublon : même mix que le fichier de … ») with a **Supprimer…** button; with two or more,
**Supprimer les N doublons…** deletes them all at once. Typical case: the M4A left next to the FLAC that replaced it.
"At least as good" means: lossless against an MP3/M4A; between two lossy files, the same bitrate or better (±5 %);
between two lossless files, no fewer bits and no lower sample rate. The track is the one the old file was replaced in,
otherwise the one whose name matches closely. Never offered: a file better than the main file (link it instead), a
file whose track has no file left, another mix (other duration), a file marked **Pas un doublon**, a file holding a
correction you set by hand (a grid or a corrected key, on the main file or on one of its versions), and everything
the safe clean-up below protects. The confirmation lists each file with the file
that is kept, and says it can't be undone. At deletion time Wavhunt checks each file again: still unlinked, same
size, and still a duplicate of the same kept file. Otherwise the file is kept.
Linking a file that belongs to another track moves it there, with its AIFF-folder copy; the other track keeps its
other versions (still protected from the clean-up). Every link is written to the *Journal*.

**Doublons (duplicates).** The *Doublons* screen (in the sidebar, under *Fichiers non liés*; its count is the number
of things to sort out) gathers three cases, and does nothing without your confirmation:

- *Même mix en double sur un son*: a track with several files of the same mix (same duration ±2 s), attached by older
  versions of Wavhunt or by hand. One file stays per track: the main file, or the first lossless one when the main
  file is an MP3/M4A (it then becomes the main file). The others are **set aside**, not deleted: they move to
  *Fichiers non liés* and the sync never links them again. Untick a track to leave it alone. **Pas un doublon** (not a
  duplicate) on a file that really is another mix with the same duration (a VIP, an edit) keeps it as an *other
  version* and it is never offered again. Wavhunt recomputes the list when you confirm and only touches the ticked
  tracks that haven't changed since the list was shown. The confirmation lists the corrections lost with the files
  set aside (hand-set grid, corrected key), and the result toast warns with the grids to set again and corrected
  keys lost.
- *Même morceau, deux sons SoundCloud*: the same song uploaded twice on SoundCloud (by the artist and a label, say),
  each upload with its own file of the same mix, so rekordbox gets both. The better file is marked. **Prendre le
  FLAC** (take the FLAC…) gives one upload the other's file, with its other versions and its AIFF-folder copy: its
  current file is set aside (*Fichiers non liés*) and the other upload keeps no file (it stays in its playlists as a
  track to find, or, if it's a like, goes back to *Likes à trier*: the confirmation says which). The file taken
  brings its own saved corrections (hand-set grid, corrected key), which become the main ones; the old main's
  hand-set grid only follows when it's safe and not replaced by the taken file's own grid, and its corrected key is
  lost with the old file. The confirmation says so, and the result toast warns about what was lost. **Pas un
  doublon** if they're two different songs. When one of the two is a track that isn't on SoundCloud (see *Tracks
  that aren't on SoundCloud* above), the section reads *Même morceau, deux sons* and that track carries its *hors
  SoundCloud* tag.
- *Anciens fichiers remplacés, encore sur le disque*: old files replaced by a better one (import, link, duplicate set
  aside), still in your sounds folder. **Supprimer ces N fichier(s)…** deletes them for good, after a confirmation
  listing them, with the same safe clean-up as below. Files you ignored (×), files linked to another track and files
  the clean-up keeps for another reason (hidden, in a subfolder, being analysed: the reason is shown) are listed but
  kept.

When a better file becomes a track's main file (*Mettre de côté…*, *Prendre*, *Principale*), the new file's own saved
corrections (hand-set grid, corrected key) become the main ones. A grid set by hand on the old file follows it only if
that's safe: same mix, the analyses of both files agree to within 0.1 s (the grid is shifted by the measured gap), and
the kept file doesn't already have its own grid; a corrected key never follows another file. Otherwise the screen
says so before you confirm, and the grid/key is forgotten with the old file: set it again on the new one. rekordbox
keeps the duplicates it already imported: remove them from its collection.

Audio files left in your sounds folder after a better version replaced them can be removed with *Paramètres →
Fichiers → Fichiers non liés → Supprimer…*. Wavhunt lists exactly what it would delete (with a confirmation), and
deletes only the files of that list that are still unlinked at deletion time: a file linked, changed or added since
the list was shown is kept. Linked files, ignored files (×), files brought in by *Reprendre de rekordbox* (your
rekordbox collection uses them), hidden files and the AIFF folder copies are never touched; the key/BPM analysis
and rekordbox settings of the deleted files are removed too, as are the version settings saved for them (typed mix
name, hand-set grid, corrected key). Paramètres shows how many files it would delete, and how many it keeps because
your rekordbox collection uses them.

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
   the switch on, `rekordbox.xml` points to that folder too. The app stays usable while it works (the first run can
   take a few minutes), and a copy's tags are only rewritten when something changed (new key, cover, genre…).
   Copies take as much disk space as your music, except **FLAC, Opus and OGG files**: Wavhunt never writes tags into
   those, so instead of a second copy they get a *hard link* (the same file under two names, no extra space). If you
   edit one of those files' tags with another program (or rekordbox), the change shows up in both folders. On a drive
   that can't do hard links (FAT/exFAT USB stick, another drive), they are copied as before. Copies made by earlier
   versions stay as they are.
3. **Import a folder.** In rekordbox, *File* → *Import* → **Import Folder**, and pick **one** of the two: your music
   folder (original files) or the AIFF folder (artwork for WAVs). Titles, artists and artwork come straight from the
   files.
4. **Tracks already in your collection:** select them → right-click → *Reload Tag*.

**How a track's versions are named.** A track can have several versions: its main file and its *other versions*
(Extended Mix, DJ Cut, Radio Edit, without predrop…). In the list, the player, `rekordbox.xml` and the title tag
Wavhunt writes into the files:
- the main version keeps the track's title as is: `HOMICIDE`;
- another version is named after its mix: `HOMICIDE (Extended Mix)`. The mix is guessed from the file name: its last
  group in parentheses or brackets, skipping a copy number (`(2)`), a group already in the track's title, whatever
  the case or accents (`(Von Bikräv Remix)` for a track that is that remix) and download or release mentions
  (`[FREE DL]`, `[BUY = FREE DOWNLOAD]`, `[OUT NOW]`);
- another version whose mix can't be guessed keeps its file name without the artist
  (`DJ GOT US FALLING IN LOVE AGAIN (2)`).

A mix name you type in the sheet's *Versions* section replaces the guess everywhere: `FOREVER X SAY MY NAME
(No Predrop)` in the list, the player, `rekordbox.xml` and the title tag (see below for a title already written). It's
your choice, not a cache, so `library.json` keeps it per file, in the track's version table (`version_data`), where
the hand-set grid and corrected key of another version are kept too (those of the main version have their own fields
and move with the file when it is demoted or promoted):
- they stay with the file: *Principale* gives each file's own corrections back (a version becoming the main one
  brings its mix name, grid and key; the old main's stay with it), a file moved or renamed in your sounds folder
  keeps them after the sync, and a file linked to another track (or taken with *Prendre* on the *Doublons* screen)
  takes them along — unless the receiving track already has its own data for that file;
- they stay while the file is a version of the track, even when the file can't be found for a while (unplugged drive,
  the 3-sync grace for a missing main file);
- they go only when the file is no longer a version of the track: *Ce n'est pas une version…*, a remix taken out, a
  file set aside on the *Doublons* screen, a file replaced or unlinked, a file the sync forgets (gone, its folder still
  there, or a missing main file another file replaces during its 3-sync grace), a file deleted by the clean-up of
  unlinked files — the screens announce those losses before you confirm. Choosing *Analyse* again clears a key
  correction, and *Revenir à l'analyse* clears a grid (for that file only);
- they're refused for a file that isn't one of the track's versions or is outside your sounds folder, and while a sync
  is running. Typing the same mix name again (extra spaces, parentheses around it) changes nothing.

A track with a single version keeps exactly its name. As with every tag, a title you set yourself is never
overwritten, and a file without a title gets the version's name. The one title Wavhunt rewrites is its own: when you
type a mix name, or empty the field, a title that is exactly the version's previous name
(`FOREVER X SAY MY NAME (without predrop)`, written by Wavhunt) becomes the new one. That happens in the file when
*Faire pareil pour chaque nouveau fichier* (tag new files) is on, and in its AIFF-folder copy when the AIFF folder is
kept up to date. Nothing else changes in the file: the album tag keeps the name it was written with. A file open
elsewhere (rekordbox…) keeps its title; the Journal says so, and the mix name is saved anyway.

Known limit: a version given a new file name on disk before Wavhunt has analysed it (or while the key analysis is
turned off) can't be recognised by the sync: it has no fingerprint yet. It comes back as a new unlinked file and its
typed mix name, hand-set grid and corrected key are lost, like every other reference to that file (AIFF copy link,
ignored file…). A file moved to another folder under the same name is still followed, and renaming after the analysis
(a few seconds per file, in the background) is safe.

### Keys

Wavhunt analyses the key of every file in the background (about 1 to 2 seconds per file, nothing is sent anywhere)
with the model of [OpenKeyScan](https://github.com/rekordcloud/openkeyscan-analyzer), a convolutional network trained
on electronic music. It finds the same keys as OpenKeyScan itself (158 out of 159 files on a test library; the
other one was an MP3 the model hesitated on), without having to install it. WAV, AIFF, FLAC, MP3 and OGG are read
directly, including FLACs whose header doesn't give their length (files encoded on the fly by some download sites);
M4A, AAC and Opus are decoded with ffmpeg if it is installed (`ffmpeg` in the PATH, or
`python -m pip install imageio-ffmpeg`), otherwise they stay without a key. A file that can't be analysed (too short,
unreadable) is not retried at every launch, only when something changes: the file itself, or the decoders available
(ffmpeg installed, new Wavhunt version). Results are saved to `keys.json` at most every 30 seconds during an analysis
and when it ends.

- The key appears in the *Clé* column and in the track sheet, in the notation you pick in *Paramètres* → *rekordbox*
  (Camelot `8A`, classic `Am`, Open Key `1m`). A **?** means the model hesitated (confidence under 40 %): check it by
  ear, the sheet shows its second choice. Pick another key in the sheet (or on a version's row) to correct it; the
  correction is kept for that file and follows it if it becomes the main file, is renamed or moves to another track;
  it is forgotten when the file leaves the track's versions or is replaced.
- It goes into `rekordbox.xml` (*Tonality*) and, with **Écrire les tags** or for every new file, into the file's
  `TKEY` tag (classic notation; `initialkey` in M4A), which rekordbox, Serato and Traktor read. A key already in the file (from the label
  or another tool) is never overwritten, unless you correct the key by hand; the sheet shows it if it differs.
- **Key of a passage.** On hard music the distorted kick (often tuned) can hide the melody. In the track sheet,
  **Trouver la mélodie** proposes the most melodic passages (no kick or bass, clear notes), each with its key; drag on
  the player's waveform to pick another one, **Analyser ce passage**, and **Utiliser cette tonalité** if it sounds right.
- In rekordbox, untick **KEY** in *Preferences* → *Analysis* so that rekordbox keeps these keys instead of computing
  its own.

### BPM and grid

On hard techno, rekordbox's own analysis often locks onto the offbeat (the distorted tail of the kick and the bass
rise about 100 ms after the beat), so the grid and the phrases are half a beat off; it also sometimes reads 80
instead of 160, or "almost round" tempos like 159.97 that drift. Wavhunt places the grid on the **attack of the kick**
(spectral flux between 120 Hz and 4 kHz), with an exact BPM (a whole number whenever that keeps every kick within
4 ms over the whole track), and works out which beat is the first of the bar.

- The BPM shows up in the *BPM* column and in the track sheet; a **?** means the kick isn't regular enough (tempo
  changes, long parts without a kick): rekordbox keeps its own grid for that track.
- **Fix a grid by ear:** click the BPM (or **Vérifier la grille à l'écoute** in the track sheet; the button is
  highlighted, **Caler la grille à l'écoute**, when the analysis isn't sure). The editor loads the whole sound once.
  The playhead is the fixed line in the middle of the zoomed waveform (near the first third of the sound when the
  editor opens): **drag the waveform** to move through the whole sound (drag left to go forward, right to go back;
  a plain click never changes the grid), use the mouse wheel to zoom around the playhead, **Vue large** for about
  16 bars and **Loupe** for 2 beats. Above it, the **overview** shows the whole sound with the player's waveform
  (same look, every format): the white line is the playhead and the outlined *zone affichée* is the part shown in the
  zoomed waveform, both following dragging, zooming and playback (no *zone affichée* until the sound is decoded).
  Click or drag in the overview to bring the playhead there, to jump straight to the drop or the outro (during
  playback, the sound resumes from the new position; while the sound loads, the playhead stays where you put it
  instead of the first third); without a waveform (unreadable file) it shows a flat line and stays clickable.
  At the keyboard, **Home**/**End** jump to the start/end of the sound and **PageUp**/**PageDown** move by one
  wide view (about 16 bars); during playback the sound resumes from the new position (at the end, playback stops).
  These keys do nothing while typing in a field.
  **Écouter** (or Space) plays from the playhead while the waveform scrolls under it; the metronome clicks are
  scheduled on the same Web Audio clock in sliding windows of about one second, so they stay on the beat for the
  whole sound (even several minutes). With **en boucle** ticked, playback loops over 16 beats (4 bars) from where it
  started; unticked, it runs to the end of the sound or stops on **Arrêter**/Space. Dragging during playback cuts the
  sound while dragging and resumes from the new position when you let go; stopping leaves the playhead where playback
  reached. On a correct grid every click lands right on the kick, otherwise you hear a "flam". Changes made during
  playback (shift, BPM, first beat, Ctrl+Z, Revenir à l'analyse) reschedule the upcoming clicks at once. In the
  *BPM* card, **TAP** or the <kbd>T</kbd> key (except while typing in a field; a held key taps once) gives the tempo
  by tapping along with the sound: the BPM is the average of the whole series, applied live from the 4th tap rounded
  to a tenth and anchored on the beat nearest the playhead, and more than 2 s without a tap starts a new series; the
  card shows the tap count and running BPM, and one Ctrl+Z undoes the whole series (a BPM out of 40–300 is refused
  with a message). To place the time 1 exactly on a kick, arm **Placer le temps 1** (in the *Calage* card): a line
  marked `1` follows the mouse over the zoomed waveform and a click without dragging puts the time 1 exactly there
  (same BPM), then the button disarms itself; dragging the waveform still works while armed, Escape disarms the
  button first (a second Escape closes the editor), and Ctrl+Z undoes the placement. Without it armed, a plain click
  never changes the grid.
  The **Son** and **Métronome** sliders in the *Écoute* bar set the sound and metronome volumes separately (shown in
  %, remembered across openings and independent of the player's volume); moving them is heard at once during
  playback, including clicks already scheduled. The **Aide** button in the editor's header unfolds a folded-by-default
  help panel of four short groups (Lecture, Se déplacer, Caler, Temps 1 et BPM); Escape folds it before disarming the
  placement or closing the editor, and a slim hint line under the waveform recalls drag, wheel zoom and Space next to
  the **Vue large** / **Loupe** zoom buttons, the undo button and the displayed time range.
  Fine-tune the *Calage*: ±1/±10 ms (arrow keys), half a beat, BPM ±0.01, round, ÷2/×2 (the beat nearest the
  playhead stays put), which beat is the first of the bar (Alt+click a beat), Ctrl+Z to undo. **Enregistrer** writes
  the grid to `rekordbox.xml` and the BPM to the file (when tags are written; a file locked by rekordbox keeps its
  old tag and you get a message). The manual grid belongs to the version's file it was set on (the main one, or the
  version selected in the sheet; the editor shows its name): **Revenir à l'analyse** drops that file's grid, and when
  another file replaces the track's main file the grid follows or is forgotten with the old file under the rules
  above; the other versions keep their own manual or analysed grid. Saving is refused while a sync runs.
- The grid goes into `rekordbox.xml` (`TEMPO`) and the BPM into the file's `TBPM` tag. For MP3s with a gapless
  header (LAME, FFmpeg), the grid is shifted by the encoder delay (about 25 ms), which rekordbox doesn't trim.
- A grid can't travel inside an audio file, only in `rekordbox.xml`: a folder brought in with *Import Folder*
  has no grid, so rekordbox has to compute one (that's why its **BPM/Grid** box can't be unticked then). Instead,
  in the *rekordbox xml* node, right-click a playlist → **Import To Collection** (this also replaces the data of
  tracks already in your collection), untick **KEY** (and **BPM/Grid** if rekordbox lets you) in *Preferences* →
  *Analysis*, keep **Phrase**, and run the analysis for waveforms and phrases. Check on a few tracks that the grid
  is still on the kick; if rekordbox recomputed it, import from the XML again.

### Bringing back what you set in rekordbox

Grids, keys and cues you set in rekordbox can come back into Wavhunt, along with files of your rekordbox collection
that Wavhunt doesn't know yet. In rekordbox, **Fichier › Exporter la collection au format xml** into
`Music/rekordbox-collection.xml` (or turn on *Preferences › Advanced › Others › XML Auto Export*, which writes it
when rekordbox closes), then click **Reprendre de rekordbox** in the sidebar. Wavhunt shows exactly what differs
and nothing changes until you confirm (the list is computed again when you apply: only what you ticked and is
still identical is applied). *Appliquer* always uses the export file you previewed, and refuses if rekordbox
rewrote it since: click *Relire* and check again.

- **Grids**: proposed when they differ from the grid Wavhunt sends (compared in rekordbox's timeline, MP3 delay
  included). Ticked when they look like something you set in rekordbox. Not ticked, with the reason, when you set
  that grid by hand in Wavhunt (rekordbox may simply not have received yours yet, or *Envoyer BPM et grille à
  rekordbox* is off and it never will), or when they look like
  rekordbox's own analysis next to a confident Wavhunt grid: half a beat off, ×2 / ÷2, an "almost round" BPM that
  drifts, more than 8 ms away from the kick. A taken grid keeps all its markers (tempo changes), is sent back to
  rekordbox unchanged, and the file's BPM tag follows. The grid editor's **Revenir à l'analyse** removes it.
- **Keys**: proposed unticked; tick the ones you corrected in rekordbox. The main file's key becomes a manual
  correction; another version keeps its own. The file's key tag follows (music folder only).
- **Cues**: always kept, and sent back unchanged in `rekordbox.xml`, so an *Import To Collection* never erases them.
- **Files Wavhunt doesn't know**: already in your music folder, they're waiting in **Fichiers non liés** with their
  rekordbox settings and title, which also finds the matching track; elsewhere, they're **copied** into your music
  folder (the original and rekordbox are untouched) and land in *Fichiers non liés* the same way. Once you link
  one to a track, its grid, key and cues come with it. A file recognised as one Wavhunt already has (same path
  with different case or accents, its AIFF copy, a hard link, the same audio under another name) is never copied.
- **Never touched** (counted): ignored files (×), your Downloads (the Inbox handles them), streaming tracks,
  rekordbox's own sampler, hidden or missing files, AIFF copies whose source is gone, and old files Wavhunt
  replaced with a better one (they're duplicates in rekordbox: remove them from its collection). Refused while a sync runs,
  for Wavhunt's own `rekordbox.xml`, and when there isn't enough space for the copies. A locked file is counted
  as an error and the rest goes on. These settings live in `rekordbox_reprise.json`, per file; entries of deleted
  files are purged (not those of an unplugged drive).

### Optional: your SoundCloud playlists with rekordbox.xml

Wavhunt also writes a `rekordbox.xml` with your tracks grouped in a **SoundCloud** folder, one playlist per SoundCloud
playlist, plus *likes*, *hors playlists* and *hors SoundCloud*. Each track's comment is its SoundCloud page, or the
link to its own page for a track that isn't on SoundCloud. It is rewritten a second or two after every sync, import or link (once
for several changes in a row), and always in full: rekordbox never sees a half-written file. **Export rekordbox**
rewrites it right away.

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

**Backups.** Every file is written in full before it replaces the old one, so a crash or power cut can't leave it
half-written. The previous version is kept next to it (`library.json.bak`…), and `library.json`, `config.json` and
`rekordbox_reprise.json` also get one copy a day in `backups\` (the last 7 days). If a file can't be read at start-up,
Wavhunt sets it aside as `library.illisible-<date>.json` (never deleted), reloads the `.bak` and tells you; with no
backup, it starts over with an empty library. To restore an older day: close Wavhunt and copy that day's file from
`backups\` over `library.json`.

About your Downloads folder: Wavhunt lists the names of the audio files and the contents of zips, and reads the header
of files that look like a missing track (format, quality). It never moves anything unless you click *Importer*, and
then only within the same drive: a file on a USB stick or another drive is copied, never moved. When the app is
closed, nothing is watched; when you open it again, the Inbox still finds everything.

The only network requests go to SoundCloud (playlists, likes, search, covers) and to the *Buy it* links of the tracks
you don't have yet and the origin links of tracks that aren't on SoundCloud without a file (to see where they lead);
a track that has a file never checks its origin link, even when you change it.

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
| `rekordbox_collection` | `""` | your rekordbox collection export to bring back (empty = `Music/rekordbox-collection.xml`) |
| `filename_template` | `{artist} - {title}` | name of downloaded/imported files (`{artist}`, `{title}`, `{uploader}`, `{id}`) |
| `cover_size`, `download_covers` | `t500x500`, `all` | cover size (`original` possible) and which covers to download (`all` / `downloaded`) |
| `match_threshold`, `alt_threshold` | `0.75`, `0.85` | how strict automatic matching and alternate versions are |
| `lq_kbps` | `250` | bitrate under which a file is flagged LQ |
| `rekordbox_folder` | `SoundCloud` | name of the playlist folder in `rekordbox.xml` |
| `sync_on_start` | `false` | sync when the app opens |
| `aiff_enabled`, `aiff_dir` | `false`, `""` | keep an AIFF copy of your library up to date for rekordbox (empty folder = `<music folder> AIFF`) |
| `write_tags` | `true` | fill in title/artist/key/cover in new WAV/AIFF/MP3/M4A files (import, link, download) |
| `detect_keys`, `key_notation` | `true`, `camelot` | analyse the key, BPM and grid of your files in the background; key notation shown (`camelot`, `classic`, `openkey`) |
| `export_grid` | `true` | write BPM and grid into `rekordbox.xml` |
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
  versions.py       a track's versions: order, mix name guessed from the file name or typed (version_data, kept per
                    file), hand-set grid and corrected key per version, name shown in rekordbox and tags, remixes filed
                    as versions
  audio.py          file format and quality, decoding (soundfile, then ffmpeg), waveform, WAV → AIFF
  keydetect.py      key of an audio file (OpenKeyScan's model with numpy + onnxruntime; ffmpeg for m4a/aac/opus)
  beatgrid.py       BPM and grid of an audio file, placed on the kick's attack (numpy)
  keys.py           key notations, per-file analysis cache (key + grid), settings brought back from rekordbox, a track's key
  soundcloud.py     SoundCloud API client
  links.py          "Buy it" links (gates, stores)
  library.py        a track's entry and status
  tags.py           tags inside the files (title, artist, key, cover)
  rekordbox.py      AIFF folder, rekordbox.xml
  analysis.py       background key and grid analysis
  sync.py           SoundCloud sync
  inbox.py          downloaded files waiting to be sorted
  cleanup.py        unlinked and duplicate files: preview, safe deletion, cache purge
  api.py            what the interface does to the library
  adopt.py          tracks added by hand (not in your playlists)
  hors_sc.py        tracks that aren't on SoundCloud, described by hand from a file or without a file, and linked to SoundCloud
  rbimport.py       bringing back what you set in rekordbox (its collection XML export)
  settings.py       settings and token
  server.py         local web server (interface, API, audio)
  desktop.py        app window (pywebview)
  cli.py            command line
  models/           the key model (openkeyscan.onnx) and its licence
tools/keymodel/   export_onnx.py (PyTorch → ONNX) and parity.py (checks Wavhunt's keys against OpenKeyScan's)
tests/            scripts run on throwaway data (python tests/test_waveform.py, test_segment_whole.py, test_versions.py,
                  test_export_versions.py, test_remixes.py, test_library_versions.py, test_mix_names.py,
                  test_version_settings.py, test_missing_main.py, test_hors_sc.py…; node tests/test_list_rows.js for
                  the list's rows, the track sheet, Doublons, unlinked files/remixes and the link-to-SoundCloud
                  confirmation, node tests/test_sheet_versions.js for the sheet's Versions section and its
                  removal/not-version previews, node --test tests/test_grid_model.js for the grid model, node
                  tests/test_grid_ui.mjs for the grid editor in headless Chrome), PASS/FAIL count, non-zero exit on
                  failure
tests/ui/         browser harness for tests/test_grid_ui.mjs: harness.mjs (throwaway folder, server, Chrome),
                  fixtures.mjs and fixtures.py (throwaway fixtures), cdp.mjs (Chrome DevTools client)
ui/index.html     the page structure and the icon set
ui/css/           base.css (colours, controls) · layout.css (window) · views.css (lists and tables)
                  settings.css · overlays.css (track sheet, player, dialogs, notifications)
ui/js/            core.js (helpers, state, API calls) · tracks.js · drawer.js · sc-find.js · hors-sc.js · files.js
                  settings.js · player.js · grid-model.js (grid state and operations, no DOM) · grid-draw.js
                  (grid editor rendering) · grid-audio.js (grid editor Web Audio playback and metronome) ·
                  grid.js (grid editor state, gestures, save/close) · rbimport.js · app.js (navigation, events,
                  start-up)
branding/         logo sources and exports
```

There is no build step for the interface: `index.html` loads the scripts in order as plain `<script defer>` files that
share one global scope, and `app.js` starts the app. A change shows up the next time the page loads.

### Browser recette of the grid editor

`node tests/test_grid_ui.mjs` plays the grid editor's key scenarios in headless Chrome: loading fixtures, the
waveform and overview, keyboard playhead movement, playback and its Web Audio graph, Son/Métronome volumes,
the folded help panel, tap tempo, BPM typing during playback, placing beat 1, saving and closing. It requires
Google Chrome (found in the usual install locations; set `CHROME_PATH` to `chrome.exe` if yours is elsewhere), Python with Wavhunt's dependencies
(`soundfile` writes the FLAC fixture; MP3 is generated when an encoder is available, otherwise reported as `SKIP` and
never counted as a pass) and Node 22 or newer. There is nothing to install with npm.

The script creates a throwaway folder, starts `python manager.py serve` on a free port with `WAVHUNT_DATA` pointing to
it, generates its own WAV 44.1 kHz / 48 kHz, FLAC and optional MP3 fixtures there, and drives a temporary Chrome profile
over the DevTools protocol with real mouse and keyboard events. The server, Chrome, profile and folder are cleaned up
when it ends, failures included, and your real library and audio files are never read or modified. It prints a
`N PASS, M FAIL` count and exits non-zero on any failure or when Chrome is missing.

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
