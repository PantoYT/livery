"""wled — pack color on a WLED LED strip (ESP32/ESP8266) over its JSON API, stdlib only.

    python wled.py info HOST             # name, version, LED count
    python wled.py color HOST #ff8800    # solid color on every segment
    python wled.py selftest

livery: "leds": [..., "wled"] and "wled": {"host": "192.168.x.y"} in packs.json.
API (kno.wled.ge/interfaces/json-api): POST /json/state; fx 0 = Solid; no auth by default.
Brightness is left alone (whatever you set in WLED stays); a switched-off strip is turned on;
no crossfade (a fade green → pink flashes yellow on the way). Every segment gets the color, since a strip is often split
into several. Only changed fields are sent: re-sending "on" or the effect restarts the segment
and flashes.
"""

from __future__ import annotations

import json
import sys
import urllib.request

TIMEOUT = 3.0
TRANSITION = 0  # ×100 ms — instant like OpenRGB/keyboard; a fade between far-apart hues passes through a third color


def _url(host: str, path: str) -> str:
    host = host.strip().rstrip("/")
    if not host.startswith("http"):
        host = "http://" + host
    return host + path


def get(host: str, path: str) -> dict:
    with urllib.request.urlopen(_url(host, path), timeout=TIMEOUT) as r:
        return json.loads(r.read())


def post_state(host: str, body: dict, tries: int = 2) -> dict:
    """One retry: a WiFi hiccup now and then would otherwise leave the strip on the old color."""
    for attempt in range(tries):
        req = urllib.request.Request(_url(host, "/json/state"), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read() or b"{}")
        except OSError:
            if attempt == tries - 1:
                raise
    return {}


def state_body(rgb: tuple[int, int, int], segments: list[dict], on: bool = False,
               bri: int | None = None, cur_bri: int | None = None) -> dict:
    """Only what changes: re-sending "on" or the effect id makes WLED restart the segment,
    which shows as a flash on every switch. bri (1-255, packs.json "wled": {"bri": N}) is sent
    only when it differs from the strip's current brightness."""
    body: dict = {"transition": TRANSITION}
    if not on:
        body["on"] = True
    if bri is not None and bri != cur_bri:
        body["bri"] = max(1, min(255, int(bri)))
    seg = []
    for s in segments or [{"id": 0}]:
        one = {"id": s.get("id", 0), "col": [list(rgb)]}
        if s.get("fx", 0) != 0:
            one["fx"] = 0
        seg.append(one)
    body["seg"] = seg
    return body


def turn_off(host: str) -> None:
    """Lights out (the PC is shutting down or going to sleep); the next set_color turns it on."""
    post_state(host, {"on": False}, tries=3)


def ping(host: str) -> bool:
    """Keep the WiFi link warm: after minutes of silence the first packet to the ESP can take
    seconds (ARP entry expired, the access point parks the idle client), and at shutdown
    Windows only waits a few seconds. A tiny GET every ~20 s avoids that."""
    try:
        get(host, "/json/info")
        return True
    except (OSError, ValueError):
        return False


def set_color(host: str, hex_color: str, saturate: bool = True, bri: int | None = None) -> str:
    """livery LED plugin entry. Pastel accents look white on LEDs, so by default the same hue
    at full saturation is sent (like OpenRGB and the keyboard get)."""
    if saturate:
        import orgb
        rgb = orgb.led_rgb(hex_color)
    else:
        rgb = tuple(int(hex_color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    try:
        state = get(host, "/json/state")
        segments = [s for s in state.get("seg", []) if "id" in s]
        on = bool(state.get("on"))
        cur_bri = state.get("bri")
    except (OSError, ValueError):
        segments, on, cur_bri = [], False, None
    post_state(host, state_body(rgb, segments, on, bri, cur_bri))
    return "#" + bytes(rgb).hex()


def selftest() -> int:
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    ok = fail = 0

    def check(c, m):
        nonlocal ok, fail
        ok, fail = (ok + 1, fail) if c else (ok, fail + 1)
        if not c:
            print("  FAIL:", m)

    b = state_body((1, 2, 3), [{"id": 0, "fx": 0}, {"id": 2, "fx": 9}])
    check(b["on"] is True and b["transition"] == TRANSITION and "bri" not in b, "off strip: on, crossfade, brightness untouched")
    check(b["seg"] == [{"id": 0, "col": [[1, 2, 3]]}, {"id": 2, "fx": 0, "col": [[1, 2, 3]]}],
          "every segment gets the color; effect only reset where it isn't Solid")
    check("on" not in state_body((1, 2, 3), [{"id": 0}], on=True), "already on → \"on\" not re-sent")
    check(state_body((1, 2, 3), [], bri=50, cur_bri=128)["bri"] == 50 and
          "bri" not in state_body((1, 2, 3), [], bri=50, cur_bri=50), "brightness only when it changes")
    check(state_body((9, 9, 9), [])["seg"][0]["id"] == 0, "no segment list → segment 0")
    check(_url("192.168.1.5", "/json") == "http://192.168.1.5/json" and _url("http://x/", "/j") == "http://x/j",
          "host with or without scheme")

    received = []

    class FakeWLED(BaseHTTPRequestHandler):  # a tiny stand-in for the real device
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"on": False, "bri": 80, "seg": [{"id": 0}, {"id": 1}]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"{}")

    srv = HTTPServer(("127.0.0.1", 0), FakeWLED)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{srv.server_address[1]}"
    sent = set_color(host, "#ff0000", saturate=False)
    srv.shutdown()
    check(sent == "#ff0000" and len(received) == 1, "one POST per switch")
    check([s["id"] for s in received[0]["seg"]] == [0, 1] and received[0]["seg"][1]["col"] == [[255, 0, 0]],
          "both segments of the fake strip colored")
    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
    elif a[0] == "selftest":
        sys.exit(selftest())
    elif a[0] == "info" and len(a) > 1:
        i = get(a[1], "/json/info")
        print(f"{i.get('name')}  WLED {i.get('ver')}  {i.get('leds', {}).get('count')} LEDs")
    elif a[0] == "color" and len(a) > 2:
        print("ok:", set_color(a[1], a[2]))
    else:
        print(__doc__)
        sys.exit(2)
