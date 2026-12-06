"""Small automatic updates.

Hearthkeep.exe holds Python and the window helper, which rarely change. The app's own
code (this folder and ui/) is what changes from version to version, so that's all an
update downloads: usually under 1 MB.

  1. Ask GitHub for the latest release of Hearthkeep.
  2. Read its update.json: the version, the code package, its SHA-256 checksum, and the
     oldest Hearthkeep.exe it works with.
  3. Download the code package, check the checksum, and unpack it into
     %LOCALAPPDATA%\\Hearthkeep\\code\\<version>.
  4. Point current.txt at it. Hearthkeep.exe loads it on the next start, and falls back to
     the code it shipped with if anything goes wrong.

When a release needs a newer Hearthkeep.exe, the app says so and links the installer.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import config

REPO = "kbaughs/hearthkeep"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
UA = f"Hearthkeep/{config.APP_VERSION} (+https://github.com/{REPO})"
ALLOWED_PREFIX = f"https://github.com/{REPO}/releases/download/"


def updates_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    d = Path(base) / "Hearthkeep" / "code"
    d.mkdir(parents=True, exist_ok=True)
    return d


def vtuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def launcher_version() -> int:
    return int(getattr(sys.modules.get("__main__"), "LAUNCHER_VERSION", 0) or 0)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _get(url: str, limit: int = 50_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(limit)


def check() -> dict:
    """What's the newest version, and can it be installed in place?"""
    current = config.APP_VERSION
    try:
        rel = json.loads(_get(API_LATEST))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"Couldn't reach GitHub ({exc.__class__.__name__}).",
                "current": current}
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    latest = (rel.get("tag_name") or "").lstrip("v")
    out = {"ok": True, "current": current, "latest": latest, "notes": rel.get("body") or "",
           "page": rel.get("html_url") or RELEASES_PAGE,
           "installer": next((u for n, u in assets.items() if n.lower().endswith("setup.exe")
                              or "setup" in n.lower() and n.lower().endswith(".exe")), ""),
           "available": bool(latest) and vtuple(latest) > vtuple(current), "kind": "none"}
    if not out["available"]:
        return out
    manifest_url = assets.get("update.json")
    if not is_frozen():
        out["kind"] = "manual"       # running from the Python files: download it yourself
        return out
    if not manifest_url:
        out["kind"] = "full"
        return out
    try:
        manifest = json.loads(_get(manifest_url, 200_000))
    except Exception:  # noqa: BLE001
        out["kind"] = "full"
        return out
    out["manifest"] = manifest
    need = int(manifest.get("min_launcher", 1))
    out["kind"] = "code" if need <= launcher_version() else "full"
    out["size"] = manifest.get("size", 0)
    return out


def install() -> dict:
    """Download and unpack the latest code update. Takes effect on restart."""
    info = check()
    if not info.get("ok"):
        return info
    if info.get("kind") != "code":
        return {"ok": False, "error": "This update needs the full installer.", **info}
    m = info["manifest"]
    url = m.get("url", "")
    if not url.startswith(ALLOWED_PREFIX):
        return {"ok": False, "error": "The update link isn't from Hearthkeep's GitHub page."}
    data = _get(url)
    if hashlib.sha256(data).hexdigest() != m.get("sha256", "").lower():
        return {"ok": False, "error": "The download didn't match its checksum, so it wasn't "
                                      "installed. Try again later."}
    version = m["version"]
    root = updates_root()
    target = root / version
    tmp = Path(tempfile.mkdtemp(prefix="hk_update_", dir=root))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for member in zf.namelist():
                dest = (tmp / member).resolve()
                if not str(dest).startswith(str(tmp.resolve())):
                    raise ValueError("Unsafe path in update")
            zf.extractall(tmp)
        if not (tmp / "app" / "__init__.py").exists() or not (tmp / "ui" / "index.html").exists():
            raise ValueError("The update is missing files")
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        tmp.rename(target)
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(tmp, ignore_errors=True)
        return {"ok": False, "error": f"Couldn't unpack the update: {exc}"}
    (root / "current.txt").write_text(version, encoding="utf-8")
    (root / "bad.txt").unlink(missing_ok=True)
    # keep the two newest versions, remove older ones
    versions = sorted([d for d in root.iterdir() if d.is_dir() and re.match(r"^\d", d.name)],
                      key=lambda d: vtuple(d.name), reverse=True)
    for old in versions[2:]:
        shutil.rmtree(old, ignore_errors=True)
    return {"ok": True, "version": version, "restart": True}


def restart() -> None:
    """Start a fresh copy of Hearthkeep, then close this one."""
    import subprocess
    import threading
    import time
    if is_frozen():
        subprocess.Popen([sys.executable], close_fds=True)
    else:
        subprocess.Popen([sys.executable, str(Path(sys.argv[0]).resolve())], close_fds=True)
    threading.Thread(target=lambda: (time.sleep(0.8), os._exit(0)), daemon=True).start()
