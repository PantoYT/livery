// livery for Firefox: polls the livery listener's /palette (colors only, no secrets, 127.0.0.1)
// and applies the "firefox" colors as a dynamic theme. When the listener isn't running, the
// last colors stay; `livery apps off firefox` makes the listener serve none → Firefox's own
// theme comes back.
const URL = "http://127.0.0.1:9003/palette";
let last = "";

async function poll() {
  try {
    const r = await fetch(URL, {cache: "no-store"});
    if (!r.ok) return;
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
    // listener not running — keep what is shown
  }
}

poll();
setInterval(poll, 1000);
