// livery for Firefox: polls the livery listener's /palette (colors only, no secrets, 127.0.0.1)
// and applies the "firefox" colors as a dynamic theme. When the listener isn't running, the
// last colors stay; `livery apps off firefox` makes the listener serve none → Firefox's own
// theme comes back.
//
// The listener's port can be changed (livery port), so the extension looks for it: the first
// port from 9003 on whose /ping answers "livery". Found once, then rechecked only on failure.
const PORTS = Array.from({length: 40}, (_, i) => 9003 + i);
let port = null, last = "", failures = 0, nextScan = 0;

async function isLivery(p) {
  try {
    const r = await fetch(`http://127.0.0.1:${p}/ping`, {cache: "no-store"});
    return r.ok && (await r.text()) === "livery";
  } catch (e) {
    return false;
  }
}

async function findPort() {
  for (const p of PORTS) {
    if (await isLivery(p)) return p;
  }
  return null;
}

async function poll() {
  if (port === null) {
    if (Date.now() < nextScan) return;
    port = await findPort();
    if (port === null) { nextScan = Date.now() + 10000; return; }  // listener not running: keep what is shown
  }
  try {
    const r = await fetch(`http://127.0.0.1:${port}/palette`, {cache: "no-store"});
    if (!r.ok) return;
    failures = 0;
    const p = await r.json();
    const colors = p.firefox;
    const key = JSON.stringify(colors || null);
    if (key === last) return;
    last = key;
    if (colors) {
      await browser.theme.update({colors});
    } else {
      await browser.theme.reset();
    }
  } catch (e) {
    if (++failures >= 5) { port = null; failures = 0; }  // moved or stopped: look again
  }
}

poll();
setInterval(poll, 1000);
