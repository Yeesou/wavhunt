/* Fixtures du harnais navigateur de l'éditeur de grille : dossier temporaire, WAV écrits en node (sans dépendance),
   FLAC et MP3 optionnels générés par tests/ui/fixtures.py (soundfile, puis ffmpeg pour le MP3). Rien n'est lu ni écrit
   dans les données réelles : config.json et library.json vivent dans le dossier temporaire. */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SECONDS = 60;
const FIXTURE_BPM = 150;

function writeWav(filePath, {sampleRate = 44100, seconds = SECONDS, bpm = FIXTURE_BPM} = {}) {
  const frames = Math.round(sampleRate * seconds);
  const dataBytes = frames * 4;  // stéréo, 16 bits
  const buf = Buffer.alloc(44 + dataBytes);
  buf.write("RIFF", 0, "ascii");
  buf.writeUInt32LE(36 + dataBytes, 4);
  buf.write("WAVE", 8, "ascii");
  buf.write("fmt ", 12, "ascii");
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);              // PCM
  buf.writeUInt16LE(2, 22);              // stéréo
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 4, 28); // octets par seconde
  buf.writeUInt16LE(4, 32);              // alignement d'un bloc
  buf.writeUInt16LE(16, 34);             // bits par échantillon
  buf.write("data", 36, "ascii");
  buf.writeUInt32LE(dataBytes, 40);
  const period = 60 / bpm;
  const pulseLen = 0.18;
  const TWO_PI = Math.PI * 2;
  for (let i = 0; i < frames; i++) {
    const t = i / sampleRate;
    const bt = t % period;
    let v = 0.08 * Math.sin(TWO_PI * 220 * t);
    if (bt < pulseLen) v += 0.7 * Math.exp(-bt * 22) * Math.sin(TWO_PI * (55 + 120 * Math.exp(-bt * 30)) * bt);
    const left = Math.max(-32767, Math.min(32767, Math.round(v * 32767)));
    const right = Math.max(-32767, Math.min(32767, Math.round(left * 0.8)));
    const off = 44 + i * 4;
    buf.writeInt16LE(left, off);
    buf.writeInt16LE(right, off + 2);
  }
  fs.writeFileSync(filePath, buf);
}

function normCase(filePath) {
  const abs = path.resolve(filePath);
  return process.platform === "win32" ? abs.toLowerCase() : abs;
}

export function createFixtures(python = "python") {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "wavhunt-ui-"));
  try {
    const dataDir = path.join(root, "data");
    const sonsDir = path.join(root, "sons");
    const coversDir = path.join(root, "covers");
    const inboxDir = path.join(root, "inbox");
    for (const d of [dataDir, sonsDir, coversDir, inboxDir]) fs.mkdirSync(d, {recursive: true});

    const wav44 = path.join(sonsDir, "fixture-44100.wav");
    const wav48 = path.join(sonsDir, "fixture-48000.wav");
    writeWav(wav44, {sampleRate: 44100});
    writeWav(wav48, {sampleRate: 48000});

    const helper = path.join(HERE, "fixtures.py");
    const py = spawnSync(python, [helper, sonsDir], {encoding: "utf8", windowsHide: true, timeout: 120000});
    if (py.error) throw new Error(`impossible de lancer ${python} pour générer le FLAC : ${py.error.message}`);
    let info = null;
    for (const line of String(py.stdout || "").trim().split(/\r?\n/).reverse()) {
      try {
        const j = JSON.parse(line);
        if (j && (j.flac || j.error)) { info = j; break; }
      } catch {}
    }
    if (py.status !== 0 || !info || info.error) {
      const detail = info?.error || String(py.stderr || py.stdout || "").trim().slice(-500) || `code ${py.status}`;
      throw new Error(`génération du FLAC impossible : ${detail}`);
    }
    const flac = info.flac;
    if (!flac || !fs.existsSync(flac)) throw new Error(`FLAC annoncé mais introuvable : ${flac}`);
    const mp3 = info.mp3 && fs.existsSync(info.mp3) ? info.mp3 : null;

    const defs = [
      {key: "wav44", path: wav44, format: "WAV", sampleRate: 44100, title: "Fixture WAV 44,1 kHz 60 s"},
      {key: "flac", path: flac, format: "FLAC", sampleRate: 44100, title: "Fixture FLAC 44,1 kHz 60 s"},
      {key: "wav48", path: wav48, format: "WAV", sampleRate: 48000, title: "Fixture WAV 48 kHz 60 s"},
    ];
    if (mp3) defs.push({key: "mp3", path: mp3, format: "MP3", sampleRate: 44100, title: "Fixture MP3 60 s"});
    const list = defs.map((d, i) => ({...d, id: i + 1, name: path.basename(d.path)}));
    const tracks = Object.fromEntries(list.map(t => [t.key, t]));

    const config = port => ({
      playlists: [],
      likes: "",
      tracks_dir: sonsDir,
      covers_dir: coversDir,
      inbox_dirs: [inboxDir],
      rekordbox_xml: path.join(root, "rekordbox.xml"),
      sync_on_start: false,
      detect_keys: false,
      write_tags: false,
      aiff_enabled: false,
      export_grid: false,
      ui_accent: "acid",
      ui_density: "comfortable",
      port,
    });

    const library = () => ({
      version: 1,
      tracks: list.map(t => ({
        id: t.id,
        artist: "Fixture",
        title: t.title,
        local_path: t.path,
        alt_paths: [],
        playlists: [],
        first_seen: "2026-12-20T00:00:00",
        grid_manual: {
          bpm: FIXTURE_BPM, inizio: 0, battito: 1, sure: true,
          file: normCase(t.path), at: "2026-12-20T00:00:00",
        },
      })),
      playlists: [],
      likes: null,
    });

    return {
      root, dataDir, sonsDir, coversDir, inboxDir,
      tracks, list, mp3Skipped: info.mp3_skipped || null,
      config, library,
    };
  } catch (e) {
    try { fs.rmSync(root, {recursive: true, force: true, maxRetries: 5, retryDelay: 100}); } catch {}
    throw e;
  }
}
