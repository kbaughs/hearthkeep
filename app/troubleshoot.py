"""Troubleshooting tools: create the Mods folder, back up, clear caches, clear out mods,
and a broken-mods scan that also reads the game's error logs (lastException files)."""
from __future__ import annotations

import re
import shutil
import time
import zipfile
from pathlib import Path

from . import classify, config, scanner, sorter

RESOURCE_CFG = """Priority 500
PackedFile *.package
PackedFile */*.package
PackedFile */*/*.package
PackedFile */*/*/*.package
PackedFile */*/*/*/*.package
PackedFile */*/*/*/*/*.package
DirectoryFiles shaders autoupdate
"""

CACHE_FILES = ["localthumbcache.package", "avatarcache.package"]
CACHE_DIRS = ["cache", "cachestr", "onlinethumbnailcache", "lotcachedata"]
DELETE_WORD = "DELETE"


def _stamp() -> str:
    return time.strftime("%Y-%m-%d %H.%M.%S")


# ------------------------------------------------------------------ mods folder
def create_mods_folder(settings: dict) -> dict:
    mods = config.mods_dir(settings)
    created = []
    if not mods.exists():
        mods.mkdir(parents=True)
        created.append(str(mods))
    cfg = mods / "Resource.cfg"
    if not cfg.exists():
        cfg.write_text(RESOURCE_CFG, encoding="utf-8")
        created.append(str(cfg))
    sf = config.script_folder(settings)
    if not sf.exists():
        sf.mkdir()
        created.append(str(sf))
    tray = config.tray_dir(settings)
    if not tray.exists():
        tray.mkdir(parents=True)
        created.append(str(tray))
    return {"ok": True, "created": created, "mods": str(mods)}


# ---------------------------------------------------------------------- backup
def backup(settings: dict, include: list[str], progress=lambda pct, msg: None) -> dict:
    roots = {"mods": config.mods_dir(settings), "tray": config.tray_dir(settings),
             "saves": config.saves_dir(settings)}
    chosen = [(k, roots[k]) for k in include if k in roots and roots[k].exists()]
    if not chosen:
        return {"ok": False, "error": "None of the chosen folders exist yet."}
    files = [(k, r, p) for k, r in chosen for p in r.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for _, _, p in files) or 1
    label = " + ".join(k.capitalize() for k, _ in chosen)
    dest = config.backups_dir() / f"Backup {_stamp()} ({label}).zip"
    done = 0
    # Packages are already compressed, so storing them is much faster and nearly as small.
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for key, root, p in files:
            arc = f"{root.name}/{p.relative_to(root).as_posix()}"
            ctype = zipfile.ZIP_DEFLATED if p.suffix.lower() in (".save", ".cfg", ".txt") \
                else zipfile.ZIP_STORED
            zf.write(p, arc, compress_type=ctype)
            done += p.stat().st_size
            progress(int(done * 100 / total), f"Saving {p.name}")
    return {"ok": True, "path": str(dest), "size": dest.stat().st_size, "files": len(files)}


def list_backups() -> list[dict]:
    out = []
    for p in sorted(config.backups_dir().glob("*.zip"), key=lambda x: x.stat().st_mtime,
                    reverse=True):
        out.append({"name": p.name, "path": str(p), "size": p.stat().st_size,
                    "time": p.stat().st_mtime})
    return out


# ----------------------------------------------------------------------- cache
def cache_items(settings: dict) -> list[dict]:
    sims = config.sims_dir(settings)
    out = []
    for f in CACHE_FILES:
        p = sims / f
        if p.exists():
            out.append({"path": str(p), "name": f, "size": p.stat().st_size})
    for d in CACHE_DIRS:
        p = sims / d
        if p.exists():
            size = sum(x.stat().st_size for x in p.rglob("*") if x.is_file())
            out.append({"path": str(p), "name": d + "/ (contents)", "size": size})
    return out


def clear_cache(settings: dict) -> dict:
    """Permanently deletes cache files. The game rebuilds them on its next launch."""
    sorter.guard(settings)
    sims = config.sims_dir(settings)
    freed = 0
    removed = 0
    for f in CACHE_FILES:
        p = sims / f
        if p.exists():
            freed += p.stat().st_size
            p.unlink()
            removed += 1
    for d in CACHE_DIRS:
        p = sims / d
        if p.exists():
            for child in p.iterdir():
                try:
                    if child.is_dir():
                        freed += sum(x.stat().st_size for x in child.rglob("*") if x.is_file())
                        shutil.rmtree(child)
                    else:
                        freed += child.stat().st_size
                        child.unlink()
                    removed += 1
                except OSError:
                    continue
    return {"ok": True, "removed": removed, "freed": freed}


# ------------------------------------------------------------ clearing out mods
def _mods_children(settings: dict) -> list[Path]:
    mods = config.mods_dir(settings)
    if not mods.exists():
        return []
    return [c for c in mods.iterdir() if c.name.lower() != "resource.cfg"]


def remove_all_mods(settings: dict) -> dict:
    """Move everything out of Mods into a dated folder. Undo puts it all back."""
    sorter.guard(settings)
    dest = config.removed_dir() / f"Removed {_stamp()}"
    ops: list = []
    for child in _mods_children(settings):
        sorter._move(child, dest / child.name, ops)
    entry = sorter._record("Removed all mods", ops)
    return {"ok": True, "count": len(ops), "folder": str(dest), "journal": entry["id"]}


def delete_all_mods(settings: dict, word: str) -> dict:
    """Permanently delete everything in Mods except Resource.cfg. Needs the typed word."""
    if word.strip() != DELETE_WORD:
        return {"ok": False, "error": f"Type {DELETE_WORD} to confirm."}
    sorter.guard(settings)
    count = 0
    for child in _mods_children(settings):
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
        count += 1
    return {"ok": True, "count": count}


# --------------------------------------------------------------- error logs
LE_PATTERNS = ("lastException*.txt", "lastUIException*.txt", "lastCrash*.txt",
               "lastSyncDelta*.txt")
SCRIPT_RE = re.compile(r"Mods[\\/]+(?:[^\\/<>\"\n]+[\\/]+)*([^\\/<>\"\n]+?\.ts4script)", re.I)
PACKAGE_RE = re.compile(r"([A-Za-z0-9_\-\[\]\(\) .]{3,80}\.package)", re.I)


def read_error_logs(settings: dict, files: list[dict]) -> list[dict]:
    sims = config.sims_dir(settings)
    by_name = {}
    for f in files:
        by_name.setdefault(f["name"].lower(), f["id"])
    logs = []
    for pat in LE_PATTERNS:
        for p in sims.glob(pat):
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            names = {m.group(1).strip() for m in SCRIPT_RE.finditer(text)}
            names |= {m.group(1).strip() for m in PACKAGE_RE.finditer(text)}
            mods = sorted({by_name[n.lower()] for n in names if n.lower() in by_name})
            kind = "UI error" if "UI" in p.name else "Crash" if "Crash" in p.name else "Game error"
            first = re.search(r"(?i)(\w*(?:Error|Exception)[^\n<]{0,140})", text)
            logs.append({"name": p.name, "path": str(p), "time": p.stat().st_mtime, "kind": kind,
                         "mods": mods, "summary": first.group(1).strip() if first else ""})
    return sorted(logs, key=lambda x: x["time"], reverse=True)


def set_aside_logs(settings: dict) -> dict:
    sims = config.sims_dir(settings)
    ops: list = []
    dest = config.set_aside_dir() / f"Error logs {_stamp()}"
    for pat in LE_PATTERNS:
        for p in sims.glob(pat):
            sorter._move(p, dest / p.name, ops)
    sorter._record("Cleared error logs", ops)
    return {"ok": True, "count": len(ops)}


# ------------------------------------------------------------ broken mods scan
def broken_scan(settings: dict, progress=lambda pct, msg: None) -> dict:
    progress(5, "Reading your Mods folder")
    st = config.load_state()
    result = scanner.scan(settings, st)
    progress(70, "Reading the game's error logs")
    logs = read_error_logs(settings, result["files"])
    progress(90, "Putting the report together")

    by_id = {f["id"]: f for f in result["files"]}
    sections = []

    kept = {f["id"] for f in result["files"] if f.get("keep")}

    def add(key, title, why, ids, action=None):
        ids = sorted(set(ids) - kept)
        if ids:
            sections.append({"key": key, "title": title, "why": why, "files": ids,
                             "action": action})

    add("damaged", "Damaged files", "These files can't be opened at all. Re-download them.",
        [f["id"] for f in result["files"] if f.get("error") and f["kind"] in ("package", "script")],
        "set_aside")
    add("in_logs", "Named in recent error logs",
        "The game's error logs point at these mods. Update them or pause them to test.",
        [m for log in logs for m in log["mods"] if m in by_id], "pause")
    add("marked", "Marked broken by you", "You set these to Broken.",
        [f["id"] for f in result["files"] if f["status"] == "broken"], "pause")
    add("patch", "Older than the latest patch",
        "Script mods last changed before the game updated. Many still work; check the "
        "creator's page or the EA list.", [f["id"] for f in result["files"] if f["patch_check"]],
        "pause")
    add("needs", "Missing something they need",
        "These need a pack you don't have, a helper mod, or another mod you tagged.",
        [f["id"] for f in result["files"] if f.get("unmet_packs") or f.get("unmet_mods")
         or f["needs"] and any(not l["installed"] for l in result["libraries"]
                               if l["id"] in f["needs"])], None)
    add("depth", "In a folder the game can't see",
        "Script mods more than one folder deep never load.",
        next((i["files"] for i in result["issues"] if i["id"] == "script_too_deep"), []),
        "lift_scripts")
    add("versions", "Two versions installed",
        "Old and new copies of the same mod clash.",
        next((i["files"] for i in result["issues"] if i["id"] == "old_versions"), []),
        "set_aside")
    progress(100, "Done")
    return {"sections": sections, "logs": logs, "scanned_at": time.time(),
            "patch": result["patch"], "links": result.get("links", {}),
            "counts": {"files": len(result["files"]),
                       "flagged": len({x for s in sections for x in s["files"]})}}
