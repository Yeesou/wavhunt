/* Harnais de recette navigateur de l'éditeur de grille, sans dépendance tierce.
   Il crée un dossier temporaire (données, sons de test, profil Chrome), démarre Wavhunt avec WAVHUNT_DATA pointé
   dessus, lance Chrome headless et expose une page CDP prête à l'emploi. Tout est arrêté et supprimé par close(),
   y compris après un échec. Les données réelles (%APPDATA%\Wavhunt) ne sont jamais utilisées. */
import fs from "node:fs";
import path from "node:path";
import net from "node:net";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { connectPage, sleep } from "./cdp.mjs";
import { createFixtures } from "./fixtures.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");

export class HarnessError extends Error {
  constructor(message, exitCode = 1) {
    super(message);
    this.name = "HarnessError";
    this.exitCode = exitCode;
  }
}

export function findChrome() {
  const env = process.env.CHROME_PATH;
  if (env) {
    if (fs.existsSync(env) && fs.statSync(env).isFile()) return env;
    throw new HarnessError(`CHROME_PATH pointe vers un fichier introuvable : ${env}`, 2);
  }
  const candidates = [];
  if (process.platform === "win32") {
    const roots = [process.env.PROGRAMFILES, process.env["PROGRAMFILES(X86)"], process.env.LOCALAPPDATA].filter(Boolean);
    for (const root of roots) {
      candidates.push(path.join(root, "Google", "Chrome", "Application", "chrome.exe"));
      candidates.push(path.join(root, "Chromium", "Application", "chrome.exe"));
    }
  } else if (process.platform === "darwin") {
    candidates.push("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome");
    candidates.push("/Applications/Chromium.app/Contents/MacOS/Chromium");
  } else {
    candidates.push(
      "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
      "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium",
    );
    for (const name of ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]) {
      try {
        const r = spawnSync("which", [name], {encoding: "utf8"});
        if (r.status === 0 && r.stdout.trim()) candidates.push(r.stdout.trim());
      } catch {}
    }
  }
  const found = candidates.find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
  if (!found) {
    throw new HarnessError("Chrome introuvable. Installez Google Chrome ou définissez CHROME_PATH vers chrome.exe.", 2);
  }
  return found;
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const {port} = srv.address();
      srv.close(err => err ? reject(err) : resolve(port));
    });
  });
}

async function waitHttp(url, {timeoutMs = 20000, proc = null, getError = null, logs = null} = {}) {
  const end = Date.now() + timeoutMs;
  let lastErr = null;
  while (Date.now() < end) {
    const err = getError?.();
    if (err) throw new HarnessError(`Lancement impossible : ${err.message}${logs ? "\n" + logs() : ""}`);
    if (proc && proc.exitCode != null) {
      throw new HarnessError(`Le processus s'est arrêté (code ${proc.exitCode}) avant de répondre.${logs ? "\n" + logs() : ""}`);
    }
    try {
      const r = await fetch(url, {signal: AbortSignal.timeout(1500)});
      if (r.ok) {
        try { await r.body?.cancel(); } catch {}
        return;
      }
      lastErr = new Error(`HTTP ${r.status}`);
    } catch (e) {
      lastErr = e;
    }
    await sleep(120);
  }
  throw new HarnessError(`Délai dépassé en attendant ${url}${lastErr ? " : " + lastErr.message : ""}${logs ? "\n" + logs() : ""}`);
}

async function stopProcess(proc) {
  if (!proc || !proc.pid || proc.exitCode != null) return;
  const exited = new Promise(resolve => proc.once("exit", resolve));
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], {stdio: "ignore", windowsHide: true});
  } else {
    try { process.kill(-proc.pid, "SIGTERM"); } catch { try { proc.kill("SIGTERM"); } catch {} }
  }
  await Promise.race([exited, sleep(1600)]);
  if (proc.exitCode == null) {
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], {stdio: "ignore", windowsHide: true});
    } else {
      try { process.kill(-proc.pid, "SIGKILL"); } catch { try { proc.kill("SIGKILL"); } catch {} }
    }
    await Promise.race([exited, sleep(1000)]);
  }
}

export async function startHarness() {
  const chromePath = findChrome();  // avant de créer le dossier temporaire : échec clair si Chrome manque
  const python = process.env.PYTHON || "python";

  let fx;
  try {
    fx = createFixtures(python);
  } catch (e) {
    throw new HarnessError(`Fixtures de test impossibles : ${e.message}`);
  }
  const {root, dataDir, tracks, list, mp3Skipped} = fx;
  let server = null, chrome = null, page = null;
  let serverLog = "", chromeLog = "";
  let closed = false;

  async function close() {
    if (closed) return;
    closed = true;
    try { if (page) await page.close(); } catch {}
    await stopProcess(chrome);
    await stopProcess(server);
    await sleep(150);
    try {
      fs.rmSync(root, {recursive: true, force: true, maxRetries: 12, retryDelay: 150});
    } catch (e) {
      throw new Error(`dossier temporaire non supprimé (${root}) : ${e.message}`);
    }
  }

  try {
    const [port, cdpPort] = await Promise.all([freePort(), freePort()]);
    fs.writeFileSync(path.join(dataDir, "config.json"), JSON.stringify(fx.config(port), null, 2), "utf8");
    fs.writeFileSync(path.join(dataDir, "library.json"), JSON.stringify(fx.library(), null, 2), "utf8");

    let serverError = null;
    server = spawn(python, ["manager.py", "serve", "--port", String(port), "--no-browser"], {
      cwd: REPO,
      env: {...process.env, WAVHUNT_DATA: dataDir},
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
      detached: process.platform !== "win32",
    });
    const appendServer = d => { serverLog = (serverLog + d.toString("utf8")).slice(-6000); };
    server.stdout.on("data", appendServer);
    server.stderr.on("data", appendServer);
    server.on("error", e => { serverError = e; });

    const appUrl = `http://127.0.0.1:${port}/`;
    await waitHttp(appUrl, {
      proc: server, getError: () => serverError, logs: () => serverLog.trim(),
    });

    const profileDir = path.join(root, "chrome-profile");
    fs.mkdirSync(profileDir, {recursive: true});
    let chromeError = null;
    chrome = spawn(chromePath, [
      "--headless=new",
      `--remote-debugging-port=${cdpPort}`,
      `--user-data-dir=${profileDir}`,
      "--autoplay-policy=no-user-gesture-required",
      "--window-size=1280,800",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "about:blank",
    ], {
      stdio: ["ignore", "ignore", "pipe"],
      windowsHide: true,
      detached: process.platform !== "win32",
    });
    chrome.stderr.on("data", d => { chromeLog = (chromeLog + d.toString("utf8")).slice(-4000); });
    chrome.on("error", e => { chromeError = e; });

    const chromeFailure = new Promise((_, reject) => {
      chrome.once("error", e => reject(new HarnessError(`Lancement de Chrome impossible : ${e.message}`, 2)));
      chrome.once("exit", (code, signal) => reject(new HarnessError(
        `Chrome s'est arrêté avant d'ouvrir DevTools (code ${code ?? signal}).${chromeLog.trim() ? "\n" + chromeLog.trim() : ""}`, 2)));
    });
    chromeFailure.catch(() => {});
    try {
      page = await Promise.race([connectPage(cdpPort, {timeoutMs: 20000}), chromeFailure]);
    } catch (e) {
      if (e instanceof HarnessError) throw e;
      const extra = chromeError ? ` (${chromeError.message})` : "";
      throw new HarnessError(`Chrome headless n'a pas répondu : ${e.message}${extra}${chromeLog.trim() ? "\n" + chromeLog.trim() : ""}`, 2);
    }
    await page.goto(appUrl);

    return {
      repo: REPO, root, dataDir, appUrl, tracks, list, mp3Skipped, page, close,
      logs: () => ({server: serverLog.trim(), chrome: chromeLog.trim()}),
    };
  } catch (e) {
    try { await close(); } catch (cleanupErr) { console.error(`Nettoyage : ${cleanupErr.message}`); }
    if (e instanceof HarnessError) throw e;
    throw new HarnessError(e.message || String(e));
  }
}

export {sleep};
