"""livery update — a newer livery over this one, settings untouched.

    livery version                  this version, the code folder, the settings folder
    livery update FILE.zip|FOLDER   update from a livery ZIP (or an unpacked one)
    livery update                   a git clone: git pull; otherwise the newest GitHub release
                                    (once the repo is public)
    livery update --check           only say whether there is something newer

Only the code is replaced: packs.json, state/, plugins/ and media/ live in the settings folder
(and are skipped even in a portable setup where they sit next to the code). Files are written
in place, never through rename (some Windows Home installs can't rename inside AppData). Code
files the new version no longer has are removed (only livery's own .py files). Afterwards
the listener is restarted, so hotkeys run the new code at once.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

from .config import HERE, HOME

RELEASES = "https://api.github.com/repos/PantoYT/livery/releases/latest"
KEEP = {"packs.json", "packs.json.bak", "settings.toml", "state", "plugins", "media",  # a portable setup's own things
        "python", "unins000.exe", "unins000.dat"}  # the installer's Python and uninstaller
OWN_CODE = ("liverylib", "integrations")  # .py files missing from the new version go from here


def version_of(text: str | None) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in (text or "").strip().lstrip("v").split("."))
    except ValueError:
        return (0,)


def current_version() -> str:
    try:
        return (HERE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0"


def read_source(src: Path) -> dict[str, bytes]:
    """{relative path: bytes} of a livery ZIP or folder (the folder holding livery.py)."""
    files: dict[str, bytes] = {}
    if src.is_dir():
        root = src if (src / "livery.py").exists() else next((p.parent for p in src.rglob("livery.py")), None)
        if root is None:
            raise ValueError(f"no livery.py in {src}")
        for p in root.rglob("*"):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and "__pycache__" not in rel and rel.split("/")[0] not in KEEP and not rel.startswith(".git/"):
                files[rel] = p.read_bytes()
        return files
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        top = next((n[:-len("livery.py")] for n in names if n.endswith("livery.py") and n.count("/") <= 1), None)
        if top is None:
            raise ValueError(f"{src.name} is not a livery ZIP (no livery.py in it)")
        for n in names:
            if n.startswith(top) and "__pycache__" not in n:
                rel = n[len(top):]
                if rel.split("/")[0] not in KEEP:
                    files[rel] = z.read(n)
    return files


def write_in_place(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as f:
        f.seek(0)
        f.truncate()
        f.write(data)


def install_files(files: dict[str, bytes], dest: Path = HERE) -> tuple[int, int, int]:
    """(changed, added, removed). Unchanged files aren't touched."""
    changed = added = removed = 0
    for rel, data in files.items():
        p = dest / rel
        if p.exists():
            if p.read_bytes() == data:
                continue
            changed += 1
        else:
            added += 1
        write_in_place(p, data)
    for folder in OWN_CODE:
        for p in (dest / folder).glob("*.py"):
            if f"{folder}/{p.name}" not in files:
                p.unlink()
                removed += 1
    return changed, added, removed


def latest_release() -> tuple[str, str] | None:
    """(version, zip URL) of the newest GitHub release, or None when there's none to reach."""
    import urllib.request
    try:
        req = urllib.request.Request(RELEASES, headers={"Accept": "application/vnd.github+json",
                                                        "User-Agent": "livery-update"})
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.loads(r.read())
    except Exception:
        return None
    asset = next((a["browser_download_url"] for a in rel.get("assets", []) if a["name"].endswith(".zip")),
                 rel.get("zipball_url"))
    return (rel.get("tag_name") or "0").lstrip("v"), asset


def cmd_version(_args: list[str]) -> None:
    print(f"livery {current_version()}")
    print(f"  code:     {HERE}")
    print(f"  settings: {HOME}")


def cmd_update(args: list[str]) -> None:
    force = "--force" in args
    check = "--check" in args
    args = [a for a in args if a not in ("--force", "--check")]
    have = current_version()
    if args:
        src = Path(" ".join(args).strip().strip('"'))
        if not src.exists():
            sys.exit(f"error: no such file or folder: {src}")
        try:
            files = read_source(src)
        except (ValueError, zipfile.BadZipFile) as e:
            sys.exit(f"error: {e}")
        new = (files.get("VERSION") or b"0").decode("utf-8", "replace").strip()
        where = src.name
    elif (HERE / ".git").exists():  # a git clone: pull, the same way as any other repo
        import subprocess
        if check:
            subprocess.run(["git", "-C", str(HERE), "fetch", "-q"], check=False)
            r = subprocess.run(["git", "-C", str(HERE), "rev-list", "--count", "HEAD..@{u}"],
                               capture_output=True, text=True)
            n = r.stdout.strip() or "?"
            print(f"installed {have} (git clone), {n} new commit(s) upstream")
            return
        before = subprocess.run(["git", "-C", str(HERE), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        r = subprocess.run(["git", "-C", str(HERE), "pull", "--ff-only"], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        if r.returncode != 0:
            sys.exit("error: git pull failed (local changes? see above) — nothing restarted")
        after = subprocess.run(["git", "-C", str(HERE), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        if before != after:
            print(f"livery {have} → {current_version()} (git), settings in {HOME} untouched")
            try:
                from .listener import listener_pids, restart_listener
                if listener_pids():
                    print("  " + restart_listener())
            except Exception as e:
                print(f"  restart the listener yourself (livery restart): {e}")
        return
    else:
        found = latest_release()
        if found is None:
            sys.exit("no GitHub release to reach (livery's repo isn't public yet) — update from the ZIP you got: "
                     "livery update C:\\path\\to\\livery.zip")
        new, url = found
        if check:
            print(f"installed {have}, newest {new}" + ("  — livery update gets it" if version_of(new) > version_of(have) else ""))
            return
        if version_of(new) <= version_of(have) and not force:
            print(f"livery {have} is the newest")
            return
        import urllib.request
        print(f"downloading livery {new}…")
        with urllib.request.urlopen(url, timeout=120) as r:
            blob = r.read()
        files = read_source_zip_bytes(blob)
        where = f"GitHub release {new}"
    if check:
        print(f"installed {have}, {where} has {new}")
        return
    if version_of(new) < version_of(have) and not force:
        sys.exit(f"{where} has {new}, older than the installed {have} — add --force to go back")
    if version_of(new) == version_of(have) and not force:
        print(f"{where} has {new}, the same version; updating changed files anyway")
    changed, added, removed = install_files(files)
    print(f"livery {have} → {new}: {changed} files changed, {added} added, {removed} removed "
          f"(settings in {HOME} untouched)")
    if changed or added or removed:
        try:
            from .listener import listener_pids, restart_listener
            if listener_pids():
                print("  " + restart_listener())
        except Exception as e:
            print(f"  restart the listener yourself (livery restart): {e}")


def read_source_zip_bytes(blob: bytes) -> dict[str, bytes]:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "livery.zip"
        p.write_bytes(blob)
        return read_source(p)
