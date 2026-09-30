"""Packs without a key press: a daily schedule ("sunset at 07:30") and shuffle ("a random
pack every 45 minutes"). The listener runs them; the CLI edits them in packs.json:

    "auto": {"schedule": [{"at": "07:30", "pack": "sunset"}, {"at": "21:00", "pack": "night"}],
             "shuffle": {"every": 45, "pool": "keys"}}

A pool is "all", "keys" (packs on a hotkey), "stash", or a list of pack names. Any switch —
a key, the board, the CLI — restarts the shuffle timer, so shuffle never fights you.
"""

from __future__ import annotations

import datetime as dt
import json
import random
import sys

from . import config
from .config import *  # noqa: F401,F403
from .switch import apply


def parse_hhmm(s: str) -> dt.time:
    h, _, m = s.strip().partition(":")
    t = dt.time(int(h), int(m or 0))
    return t


def due_entry(schedule: list[dict], last: dt.datetime, now: dt.datetime) -> str | None:
    """The pack whose time was crossed in (last, now] — the latest one if several were."""
    hit = None
    for e in schedule:
        t = parse_hhmm(e["at"])
        for day in {last.date(), now.date()}:
            at = dt.datetime.combine(day, t)
            if last < at <= now and (hit is None or at > hit[0]):
                hit = (at, e["pack"])
    return hit[1] if hit else None


def shuffle_pool(data: dict, pool) -> list[str]:
    packs = data["packs"]
    if isinstance(pool, list):
        return [n for n in pool if n in packs]
    if pool == "keys":
        return [n for n, p in packs.items() if p.get("key")]
    if pool == "stash":
        return [n for n, p in packs.items() if not p.get("key")]
    return list(packs)


def shuffle_pick(names: list[str], current: str | None, rng=random) -> str | None:
    """A random pack other than the current one (None when there's nothing else)."""
    others = [n for n in names if n != current]
    return rng.choice(others) if others else None


def boot_pick(data: dict, current: str | None, rng=random) -> str | None:
    """The pack to show when the listener starts (logon): "boot" in packs.json is "last"
    (default — nothing changes), "random" (from the shuffle pool, else hotkey packs),
    "random:POOL" or a pack name."""
    boot = data.get("boot", "last")
    if boot == "last":
        return None
    if boot.startswith("random"):
        pool = boot.partition(":")[2] or (data.get("auto", {}).get("shuffle") or {}).get("pool", "keys")
        return shuffle_pick(shuffle_pool(data, pool.split(",") if "," in pool else pool), current, rng)
    return boot if boot in data["packs"] else None


def cmd_boot(args: list[str]) -> None:
    """livery boot                    → what happens at logon
       livery boot last|random|random:all|PACK"""
    data = load_packs()
    if not args:
        print(f"boot: {data.get('boot', 'last')}")
        return
    v = args[0]
    if not (v in ("last", "random") or v.startswith("random:") or v in data["packs"]):
        sys.exit("boot is last, random, random:POOL (keys, all, stash, a,b) or a pack name")
    data["boot"] = v
    save_json(PACKS, validate(data))
    print(f"boot: {v} — applied when the listener starts (at logon)")


def validate_auto(data: dict) -> None:
    a = data.get("auto") or {}
    for e in a.get("schedule", []):
        parse_hhmm(e["at"])
        if e.get("pack") not in data["packs"]:
            raise ValueError(f'auto schedule: no pack {e.get("pack")!r}')
    sh = a.get("shuffle")
    if sh and not (isinstance(sh.get("every"), (int, float)) and sh["every"] >= 1):
        raise ValueError('auto shuffle: "every" is minutes (≥ 1)')


def current_pack() -> str | None:
    try:
        return json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
    except (OSError, ValueError):
        return None


def cmd_shuffle(args: list[str]) -> None:
    """livery shuffle            → a random pack now
       livery shuffle 45 [POOL]  → every 45 minutes (POOL: all, keys, stash, or a,b,c)
       livery shuffle off"""
    data = load_packs()
    auto = data.setdefault("auto", {})
    if not args or args[0] == "now":
        sh = auto.get("shuffle") or {}
        name = shuffle_pick(shuffle_pool(data, sh.get("pool", "keys")), current_pack())
        if not name:
            sys.exit("nothing to shuffle to")
        apply(name)
        return
    if args[0] == "off":
        auto.pop("shuffle", None)
        print("shuffle off")
    else:
        pool = args[1] if len(args) > 1 else "keys"
        auto["shuffle"] = {"every": float(args[0]), "pool": pool.split(",") if "," in pool else pool}
        print(f"a random pack ({pool}) every {float(args[0]):g} min — the listener picks this up by itself")
    validate_auto(data)
    save_json(PACKS, validate(data))


def cmd_at(args: list[str]) -> None:
    """livery at               → the schedule
       livery at 07:30 sunset  → switch to sunset every day at 07:30
       livery at 07:30 off     → remove that time;   livery at clear → remove all"""
    data = load_packs()
    auto = data.setdefault("auto", {})
    sched = auto.setdefault("schedule", [])
    if not args:
        for e in sorted(sched, key=lambda e: parse_hhmm(e["at"])):
            print(f"  {e['at']}  {e['pack']}")
        sh = auto.get("shuffle")
        print(f"  shuffle: every {sh['every']:g} min from {sh['pool']}" if sh else "  shuffle: off")
        return
    if args[0] == "clear":
        sched.clear()
    elif len(args) >= 2:
        t = parse_hhmm(args[0]).strftime("%H:%M")
        sched[:] = [e for e in sched if parse_hhmm(e["at"]).strftime("%H:%M") != t]
        if args[1] != "off":
            if args[1] not in data["packs"]:
                sys.exit(f"no pack {args[1]!r}")
            sched.append({"at": t, "pack": args[1]})
    else:
        sys.exit("usage: livery at [HH:MM PACK|off] | clear")
    validate_auto(data)
    save_json(PACKS, validate(data))
    cmd_at([])
