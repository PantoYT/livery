"""orgb — minimal client for the OpenRGB SDK server (TCP 127.0.0.1:6742), stdlib only.

livery uses OpenRGB as its LED driver: OpenRGB owns the hardware access (USB HID, SMBus via
PawnIO for RAM), livery only sends colors through OpenRGB's official network protocol.

Protocol version 3, negotiated at connect. Not 0: from v3 a mode carries brightness, and
the server validates UPDATEMODE field by field — a v0 mode (no brightness) is silently
rejected, the device keeps its old mode. Newer layouts (segments, zone flags) aren't needed.

    python orgb.py list              # devices, modes, LED counts
    python orgb.py color #ff8800     # every LED of every device
    python orgb.py selftest
"""

from __future__ import annotations

import socket
import struct
import sys

HOST, PORT = "127.0.0.1", 6742
MAGIC = b"ORGB"
REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
PROTOCOL = 3
SET_CLIENT_NAME = 50
RESIZE_ZONE = 1000
UPDATE_LEDS = 1050
UPDATE_MODE = 1101
ZONE_LINEAR = 1
DEFAULT_ARGB_LEDS = 60  # unknown fan chain length: more than connected is harmless
SET_CUSTOM_MODE = 1100


def header(dev: int, pkt: int, size: int) -> bytes:
    return MAGIC + struct.pack("<III", dev, pkt, size)


# ─── controller data (protocol v0) ──────────────────────────────────────────

class Reader:
    def __init__(self, b: bytes):
        self.b, self.o = b, 0

    def u16(self):
        v = struct.unpack_from("<H", self.b, self.o)[0]; self.o += 2; return v

    def u32(self):
        v = struct.unpack_from("<I", self.b, self.o)[0]; self.o += 4; return v

    def i32(self):
        v = struct.unpack_from("<i", self.b, self.o)[0]; self.o += 4; return v

    def s(self):
        n = self.u16(); v = self.b[self.o:self.o + n].rstrip(b"\0").decode("utf-8", "replace"); self.o += n; return v

    def skip(self, n):
        self.o += n


def parse_controller(b: bytes) -> dict:
    r = Reader(b)
    r.u32()  # data size
    dev = {"type": r.i32(), "name": r.s(), "vendor": r.s(), "description": r.s(), "version": r.s(),
           "serial": r.s(), "location": r.s()}
    modes = []
    n_modes = r.u16()
    dev["active_mode"] = r.i32()
    for _ in range(n_modes):
        m = {"name": r.s(), "value": r.i32(), "flags": r.u32()}
        for k in ("speed_min", "speed_max", "brightness_min", "brightness_max", "colors_min", "colors_max",
                  "speed", "brightness", "direction", "color_mode"):
            m[k] = r.u32()
        m["colors"] = [r.u32() for _ in range(r.u16())]
        modes.append(m)
    dev["modes"] = modes
    zones = []
    for _ in range(r.u16()):
        name, ztype = r.s(), r.i32()
        r.skip(8)  # leds_min, leds_max
        count = r.u32()
        mlen = r.u16()
        r.skip(mlen)
        zones.append({"name": name, "type": ztype, "leds": count})
    dev["zones"] = zones
    dev["leds"] = r.u16()
    return dev


MODE_COLORS_MODE_SPECIFIC = 2


def pack_str(s: str) -> bytes:
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<H", len(b)) + b


def pkt_update_mode(idx: int, m: dict, rgb: tuple[int, int, int]) -> bytes:
    """UPDATEMODE payload (protocol v3): u32 size, i32 mode index, then the mode itself with
    every mode color replaced by rgb and brightness at max. RGBColor = bytes r, g, b, 0."""
    n = max(len(m["colors"]), m["colors_min"], 1)
    body = (struct.pack("<i", idx) + pack_str(m["name"]) + struct.pack("<iI", m["value"], m["flags"])
            + struct.pack("<10I", m["speed_min"], m["speed_max"], m["brightness_min"], m["brightness_max"],
                          m["colors_min"], m["colors_max"], m["speed"], max(m["brightness_max"], m["brightness_min"]),
                          m["direction"], m["color_mode"])
            + struct.pack("<H", n) + bytes((rgb[0], rgb[1], rgb[2], 0)) * n)
    return struct.pack("<I", 4 + len(body)) + body


def pkt_update_leds(n: int, rgb: tuple[int, int, int]) -> bytes:
    """UPDATELEDS payload: u32 size (incl. itself), u16 count, count × (r, g, b, 0)."""
    body = struct.pack("<H", n) + bytes((rgb[0], rgb[1], rgb[2], 0)) * n
    return struct.pack("<I", 4 + len(body)) + body


# ─── connection ──────────────────────────────────────────────────────────────

class OpenRGB:
    def __init__(self, host: str = HOST, port: int = PORT, timeout: float = 3.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        name = b"livery\0"
        self.sock.sendall(header(0, SET_CLIENT_NAME, len(name)) + name)
        self.sock.sendall(header(0, REQUEST_PROTOCOL_VERSION, 4) + struct.pack("<I", PROTOCOL))
        h = self._recv(16)
        server = struct.unpack("<I", self._recv(struct.unpack_from("<I", h, 12)[0]))[0]
        if server < PROTOCOL:
            raise ConnectionError(f"OpenRGB SDK protocol {server} < {PROTOCOL} — update OpenRGB")

    def _recv(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB closed the connection")
            buf += chunk
        return buf

    def _request(self, dev: int, pkt: int, payload: bytes = b"") -> bytes:
        self.sock.sendall(header(dev, pkt, len(payload)) + payload)
        h = self._recv(16)
        if h[:4] != MAGIC:
            raise ConnectionError("not an OpenRGB server")
        _, rpkt, size = struct.unpack("<III", h[4:])
        return self._recv(size)

    def devices(self) -> list[dict]:
        count = struct.unpack("<I", self._request(0, REQUEST_CONTROLLER_COUNT))[0]
        ver = struct.pack("<I", PROTOCOL)
        return [parse_controller(self._request(i, REQUEST_CONTROLLER_DATA, ver)) for i in range(count)]

    def fix_empty_zones(self, devices: list[dict]) -> bool:
        """Addressable headers default to 0 LEDs in OpenRGB, so nothing reaches the fans.
        RESIZEZONE (the SDK equivalent of the GUI "Resize") gives them a length."""
        changed = False
        for i, d in enumerate(devices):
            for z_idx, z in enumerate(d["zones"]):
                if z["type"] == ZONE_LINEAR and z["leds"] == 0:
                    self.sock.sendall(header(i, RESIZE_ZONE, 8) + struct.pack("<ii", z_idx, DEFAULT_ARGB_LEDS))
                    changed = True
        return changed

    def color_all(self, rgb: tuple[int, int, int], zones: dict | None = None) -> list[str]:
        """zones = {device name: {zone name: (r, g, b)}} — per-zone colors (already channel-
        corrected). A device with zone colors goes to Direct mode with per-LED colors; the rest
        get Static with rgb."""
        done = []
        zones = zones or {}
        devices = self.devices()
        if self.fix_empty_zones(devices):
            devices = self.devices()  # LED counts changed
        for i, d in enumerate(devices):
            per_zone = zones.get(d["name"])
            if per_zone and d["leds"]:
                leds = []
                for z in d["zones"]:
                    leds += [per_zone.get(z["name"], rgb)] * z["leds"]
                body = struct.pack("<H", len(leds)) + b"".join(bytes((r, g, b, 0)) for r, g, b in leds)
                self.sock.sendall(header(i, SET_CUSTOM_MODE, 0))
                self.sock.sendall(header(i, UPDATE_LEDS, 4 + len(body)) + struct.pack("<I", 4 + len(body)) + body)
                done.append(f"{d['name']} (direct, zones: {', '.join(per_zone)})")
                continue
            # Static = hardware effect the device keeps on its own (RAM goes dark in Direct
            # mode without constant refreshes). Direct only as a fallback for devices without it.
            static = next((k for k, m in enumerate(d["modes"]) if m["name"].lower() == "static"
                           and m["color_mode"] == MODE_COLORS_MODE_SPECIFIC), None)
            if static is not None:
                payload = pkt_update_mode(static, d["modes"][static], rgb)
                self.sock.sendall(header(i, UPDATE_MODE, len(payload)) + payload)
                done.append(f"{d['name']} (static)")
            elif d["leds"]:
                self.sock.sendall(header(i, SET_CUSTOM_MODE, 0))
                payload = pkt_update_leds(d["leds"], rgb)
                self.sock.sendall(header(i, UPDATE_LEDS, len(payload)) + payload)
                done.append(f"{d['name']} (direct, {d['leds']})")
        return done

    def close(self):
        self.sock.close()


def led_rgb(hex_color: str) -> tuple[int, int, int]:
    """Screen color → LED color. A pastel accent (mint #b5f4e7) reads as plain white on
    LEDs, so keep the hue, push saturation up and brightness to full. Near-greys stay white."""
    import colorsys
    r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if s >= 0.06:
        s = min(1.0, max(s * 2.2, 0.75))
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, s, 1.0))


def fix_order(rgb: tuple[int, int, int], order: str | None) -> tuple[int, int, int]:
    """Pre-compensate a header whose LEDs have their channels wired differently.
    order = what to send, in terms of the wanted color: "brg" sends (b, r, g). Found by test:
    light the header green; if it shows red, the wiring is displayed = (g, b, r) of what's
    sent, and "brg" undoes it."""
    if not order or order.lower() == "rgb":
        return rgb
    o = order.lower()
    if sorted(o) != ["b", "g", "r"]:
        raise ValueError(f"bad channel order {order!r}")
    want = dict(zip("rgb", rgb))
    return tuple(want[ch] for ch in o)


def set_color(hex_color: str, raw: bool = False, zones: dict | None = None) -> list[str]:
    """zones = {device: {zone: {"color": "#hex", "order": "brg"}}} from packs.json."""
    to_rgb = (lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))) if raw else led_rgb
    rgb = to_rgb(hex_color)
    per_dev = {dev: {z: fix_order(to_rgb(v["color"]), v.get("order")) for z, v in zs.items()}
               for dev, zs in (zones or {}).items()}
    c = OpenRGB()
    try:
        return c.color_all(rgb, per_dev)
    finally:
        c.close()


def selftest() -> int:
    ok = fail = 0

    def check(c, m):
        nonlocal ok, fail
        ok, fail = (ok + 1, fail) if c else (ok, fail + 1)
        if not c:
            print("  FAIL:", m)

    check(header(3, UPDATE_LEDS, 10) == b"ORGB" + struct.pack("<III", 3, 1050, 10), "packet header")
    p = pkt_update_leds(2, (1, 2, 3))
    check(p == struct.pack("<IH", 14, 2) + bytes([1, 2, 3, 0, 1, 2, 3, 0]), "UPDATELEDS payload")

    def s(t):
        b = t.encode() + b"\0"
        return struct.pack("<H", len(b)) + b

    mode = s("Direct") + struct.pack("<iI", 0xFFFF, 0) + bytes(24) + struct.pack("<I", 1) + struct.pack("<H", 1) + bytes(4)
    zone = s("D_LED1") + struct.pack("<i", 2) + bytes(8) + struct.pack("<I", 30) + struct.pack("<H", 0)
    mode = s("Direct") + struct.pack("<iI", 0xFFFF, 0) + bytes(8) + struct.pack("<II", 0, 100) + bytes(12) + struct.pack("<I", 100) + bytes(4) + struct.pack("<I", 1) + struct.pack("<H", 1) + bytes(4)
    body = (struct.pack("<i", 0) + s("B550") + s("Gigabyte") + s("desc") + s("1.0") + s("") + s("HID")
            + struct.pack("<Hi", 1, 0) + mode + struct.pack("<H", 1) + zone + struct.pack("<H", 30))
    d = parse_controller(struct.pack("<I", 4 + len(body)) + body)
    check(d["name"] == "B550" and d["modes"][0]["name"] == "Direct", "controller name and modes")
    check(d["zones"] == [{"name": "D_LED1", "type": 2, "leds": 30}] and d["leds"] == 30, "zones and LED count")
    sm = {"name": "Static", "value": 1, "flags": 0x50, "speed_min": 0, "speed_max": 0, "brightness_min": 0,
          "brightness_max": 100, "colors_min": 1, "colors_max": 1, "speed": 0, "brightness": 20,
          "direction": 0, "color_mode": 2, "colors": [0]}
    u = pkt_update_mode(1, sm, (10, 20, 30))
    check(struct.unpack_from("<I", u)[0] == len(u), "UPDATEMODE size field = whole payload")
    check(u.endswith(struct.pack("<H", 1) + bytes([10, 20, 30, 0])), "one mode color r,g,b,0 at the end")
    check(u[4:8] == struct.pack("<i", 1) and pack_str("Static") in u, "mode index + name")
    off = 8 + len(pack_str("Static")) + 8
    check(struct.unpack_from("<10I", u, off)[2:4] == (0, 100) and struct.unpack_from("<10I", u, off)[7] == 100,
          "v3: brightness range kept, brightness set to max")
    # the cooler: wired "brg" — sending green showed red, i.e. physical = (sent g, sent b, sent r)
    def seen(sent, o="brg"):  # what a "brg"-wired LED displays for a sent color
        return (sent[1], sent[2], sent[0]) if o == "brg" else sent
    check(seen((0, 255, 0)) == (255, 0, 0), "model matches the observation (green sent → red seen)")
    check(seen(fix_order((255, 0, 0), "brg")) == (255, 0, 0), "brg fix: red shows red")
    check(seen(fix_order((10, 200, 90), "brg")) == (10, 200, 90), "brg fix: any color round-trips")
    check(fix_order((1, 2, 3), "rgb") == (1, 2, 3) and fix_order((1, 2, 3), None) == (1, 2, 3), "rgb/None untouched")
    mint = led_rgb("#b5f4e7")
    check(mint[1] == 255 and mint[0] < 90 and mint[2] > 150, f"pastel mint -> saturated teal-green {mint}")
    check(led_rgb("#808080") == (255, 255, 255), "grey stays white (full brightness)")
    check(led_rgb("#ff0000") == (255, 0, 0), "saturated red unchanged")
    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
    elif a[0] == "selftest":
        sys.exit(selftest())
    elif a[0] == "list":
        c = OpenRGB()
        try:
            for i, d in enumerate(c.devices()):
                print(f"[{i}] {d['name']} — {d['leds']} LED, mode {d['active_mode']}: "
                      + ", ".join(m["name"] for m in d["modes"]))
                for z in d["zones"]:
                    print(f"      {z['name']}: {z['leds']}")
        finally:
            c.close()
    elif a[0] == "color" and len(a) > 1:
        for n in set_color(a[1]):
            print("ok:", n)
    else:
        print(__doc__)
        sys.exit(2)
