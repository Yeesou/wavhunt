/* Petit client Chrome DevTools Protocol du harnais : WebSocket et fetch intégrés à node, aucune dépendance tierce.
   Évalue du JS, attend un état, envoie de vrais événements souris et clavier, et garde les erreurs console et les
   exceptions de page. */

export const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

export async function connectPage(port, {timeoutMs = 20000, width = 1280, height = 800} = {}) {
  const deadline = Date.now() + timeoutMs;
  let target = null, lastErr = null;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/list`, {signal: AbortSignal.timeout(1200)});
      if (r.ok) {
        const list = await r.json();
        target = list.find(t => t.type === "page" && t.webSocketDebuggerUrl) || null;
        if (target) break;
      }
    } catch (e) {
      lastErr = e;
    }
    await sleep(100);
  }
  if (!target) throw new Error(`DevTools n'a pas exposé de page sur le port ${port}${lastErr ? " : " + lastErr.message : ""}`);

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("délai de connexion WebSocket CDP dépassé")), 10000);
    ws.onopen = () => { clearTimeout(timer); resolve(); };
    ws.onerror = () => { clearTimeout(timer); reject(new Error("connexion WebSocket CDP refusée")); };
  });

  let seq = 0, closed = false;
  const pending = new Map();
  const consoleErrors = [], pageErrors = [];
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.id) {
      const p = pending.get(msg.id);
      if (!p) return;
      pending.delete(msg.id);
      if (msg.error) p.reject(new Error(JSON.stringify(msg.error)));
      else p.resolve(msg.result);
      return;
    }
    if (msg.method === "Runtime.exceptionThrown") {
      const d = msg.params.exceptionDetails;
      pageErrors.push(d.exception?.description || d.text || "exception de page");
    } else if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
      consoleErrors.push(msg.params.args.map(a => a.value ?? a.description ?? "").join(" "));
    } else if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
      consoleErrors.push(msg.params.entry.text);
    }
  };
  ws.onclose = ev => {
    if (closed) return;
    for (const p of pending.values()) p.reject(new Error(`session CDP fermée (code ${ev.code})`));
    pending.clear();
  };
  ws.onerror = () => {
    if (!closed) consoleErrors.push("erreur WebSocket CDP");
  };

  const send = (method, params = {}) => new Promise((resolve, reject) => {
    if (closed) return reject(new Error("session CDP fermée"));
    const id = ++seq;
    pending.set(id, {resolve, reject});
    try {
      ws.send(JSON.stringify({id, method, params}));
    } catch (e) {
      pending.delete(id);
      reject(e);
    }
  });

  async function evalv(expression, {awaitPromise = false} = {}) {
    const r = await send("Runtime.evaluate", {expression, awaitPromise, returnByValue: true});
    if (r.exceptionDetails) {
      throw new Error("évaluation JavaScript : " + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    }
    return r.result.value;
  }

  async function waitFor(expression, {timeoutMs: waitMs = 10000, interval = 60, label = expression} = {}) {
    const end = Date.now() + waitMs;
    let last = null, lastErr = null;
    while (Date.now() < end) {
      try {
        const v = await evalv(expression);
        last = v;
        if (v) return v;
      } catch (e) {
        lastErr = e;
      }
      await sleep(interval);
    }
    const detail = lastErr ? ` (${lastErr.message})` : ` (dernière valeur : ${JSON.stringify(last)})`;
    throw new Error(`délai dépassé : ${label}${detail}`);
  }

  async function goto(url) {
    await send("Page.navigate", {url});
  }

  async function mouse(type, x, y, {button = "left", buttons = 0, modifiers = 0, clickCount = 1, deltaX = 0, deltaY = 0} = {}) {
    await send("Input.dispatchMouseEvent", {type, x, y, button, buttons, modifiers, clickCount, deltaX, deltaY});
  }

  async function clickAt(x, y, modifiers = 0) {
    await mouse("mousePressed", x, y, {button: "left", buttons: 1, modifiers});
    await mouse("mouseReleased", x, y, {button: "left", buttons: 0, modifiers});
  }

  async function rectOf(selector) {
    const sel = JSON.stringify(selector);
    return evalv(`(() => {
      const e = document.querySelector(${sel});
      if (!e) return null;
      const r = e.getBoundingClientRect();
      return {left: r.left, top: r.top, width: r.width, height: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2};
    })()`);
  }

  async function click(selector, {modifiers = 0, settle = 200} = {}) {
    const sel = JSON.stringify(selector);
    await evalv(`(() => {
      const e = document.querySelector(${sel});
      if (e && e.scrollIntoView) e.scrollIntoView({block: "center", inline: "nearest"});
      return true;
    })()`);
    await sleep(30);
    const r = await rectOf(selector);
    if (!r || r.width <= 0 || r.height <= 0) throw new Error(`élément introuvable ou invisible : ${selector}`);
    await clickAt(r.cx, r.cy, modifiers);
    if (settle) await sleep(settle);
    return r;
  }

  async function key(k, code, vk, modifiers = 0, {settle = 100} = {}) {
    const base = {key: k, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk, modifiers};
    await send("Input.dispatchKeyEvent", {type: "keyDown", ...base});
    await send("Input.dispatchKeyEvent", {type: "keyUp", ...base});
    if (settle) await sleep(settle);
  }

  async function insertText(text) {
    await send("Input.insertText", {text});
  }

  async function screenshot(filePath) {
    const r = await send("Page.captureScreenshot", {format: "png"});
    await import("node:fs").then(fs => fs.writeFileSync(filePath, Buffer.from(r.data, "base64")));
  }

  async function close() {
    if (closed) return;
    closed = true;
    try { ws.close(); } catch {}
    for (const p of pending.values()) p.reject(new Error("session CDP fermée"));
    pending.clear();
    await sleep(20);
  }

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Log.enable");
  await send("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: false});

  return {
    send, eval: evalv, evalv, waitFor, goto, mouse, clickAt, rectOf, click, key, insertText, screenshot, close,
    consoleErrors, pageErrors,
  };
}
