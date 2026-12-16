"""Quick backups: keep one copy of the Mods folder up to date by copying only what changed.

The first backup copies everything. After that only new or changed files are copied, so it
usually takes seconds. Files you've removed from Mods since the last backup aren't thrown
away: they move into "Removed from Mods/<date>" inside the backup, so the main copy always
matches your Mods folder and nothing is lost.

Backups live outside OneDrive by default (C:\\Users\\<you>\\Hearthkeep Backups), because a
copy of a large Mods folder would otherwise be uploaded to the cloud.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import config

REMOVED = "Removed from Mods"


def default_dir() -> Path:
    return Path.home() / "Hearthkeep Backups"


def backup_root(settings: dict) -> Path:
    return Path(settings.get("backup_dir") or default_dir())


def folders(settings: dict) -> list[tuple[str, Path]]:
    """(name, source folder) for each folder this backup covers."""
    out = [("Mods", config.mods_dir(settings))]
    extra = settings.get("backup_include") or []
    if "saves" in extra:
        out.append(("saves", config.saves_dir(settings)))
    if "tray" in extra:
        out.append(("Tray", config.tray_dir(settings)))
    return [(n, p) for n, p in out if p.exists()]


def in_onedrive(path: Path) -> bool:
    return "onedrive" in str(path).lower()


def _same(src_stat, dst: Path) -> bool:
    try:
        d = dst.stat()
    except OSError:
        return False
    return d.st_size == src_stat.st_size and int(d.st_mtime) == int(src_stat.st_mtime)


def plan(settings: dict) -> dict:
    """What a backup would copy, without copying anything."""
    root = backup_root(settings)
    to_copy, keep, total_bytes, copy_bytes = [], set(), 0, 0
    for name, src in folders(settings):
        for dirpath, _, names in os.walk(src):
            for n in names:
                p = Path(dirpath) / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                rel = Path(name) / p.relative_to(src)
                keep.add(rel)
                total_bytes += st.st_size
                if not _same(st, root / rel):
                    to_copy.append((p, rel, st.st_size))
                    copy_bytes += st.st_size
    stale = []
    for name, _ in folders(settings):
        base = root / name
        if base.exists():
            for dirpath, _, names in os.walk(base):
                for n in names:
                    rel = (Path(dirpath) / n).relative_to(root)
                    if rel not in keep:
                        stale.append(rel)
    return {"root": root, "copy": to_copy, "stale": stale, "total_bytes": total_bytes,
            "copy_bytes": copy_bytes, "files": len(keep)}


MOD_EXTS = (".package", ".ts4script")


def _mod_files(settings: dict):
    mods = config.mods_dir(settings)
    if not mods.exists():
        return
    for dirpath, _, names in os.walk(mods):
        for n in names:
            if n.lower().endswith(MOD_EXTS):
                yield Path(dirpath) / n


def status(settings: dict) -> dict:
    """Last backup, and whether mods were added, changed or removed since."""
    last = config.load_state().get("last_backup") or {}
    root = backup_root(settings)
    count, changed = 0, False
    since = last.get("time", 0)
    for p in _mod_files(settings):
        count += 1
        if since and not changed:
            try:
                st = p.stat()
                changed = max(st.st_mtime, st.st_ctime) > since
            except OSError:
                pass
    if since and last.get("mod_count") is not None and last["mod_count"] != count:
        changed = True
    return {"folder": str(root), "default_folder": str(default_dir()), "last": last,
            "in_onedrive": in_onedrive(root), "exists": root.exists(),
            "changed_since": bool(since and changed), "mod_count": count}


def run(settings: dict, progress=lambda pct, msg: None) -> dict:
    root = backup_root(settings)
    if not folders(settings):
        return {"ok": False, "error": "Your Mods folder wasn't found, so there's nothing to back up."}
    progress(0, "Checking what changed")
    p = plan(settings)
    root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(root).free
    if p["copy_bytes"] > free - 512 * 1024 * 1024:
        gb = lambda b: f"{b / 1024**3:.1f} GB"  # noqa: E731
        return {"ok": False, "error": f"Not enough space. This backup needs {gb(p['copy_bytes'])} "
                                      f"and the drive has {gb(free)} free. Choose a backup folder "
                                      f"on a bigger drive in Settings."}
    stamp = time.strftime("%Y-%m-%d %H.%M")
    for rel in p["stale"]:
        src = root / rel
        dst = root / REMOVED / stamp / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(src), str(dst))
        except OSError:
            pass
    total = p["copy_bytes"] or 1
    done = 0
    copied = 0
    for src, rel, size in p["copy"]:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".hkpart")
        shutil.copy2(src, tmp)          # copy then swap, so a cut-off backup never leaves half a file
        os.replace(tmp, dst)
        copied += 1
        done += size
        progress(int(done * 100 / total), f"Copying {src.name}")
    # tidy empty folders left in the copy
    for name, _ in folders(settings):
        base = root / name
        for d in sorted((d for d in base.rglob("*") if d.is_dir()), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
    st = config.load_state()
    st["last_backup"] = {"time": time.time(), "files": p["files"], "copied": copied,
                         "copied_bytes": p["copy_bytes"], "total_bytes": p["total_bytes"],
                         "removed": len(p["stale"]), "folder": str(root),
                         "mod_count": sum(1 for _ in _mod_files(settings))}
    config.save_state(st)
    progress(100, "Done")
    return {"ok": True, **st["last_backup"]}
