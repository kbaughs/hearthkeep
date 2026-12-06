"""Getting mods back where they belong.

  * Restore from Set Aside: put files from Hearthkeep's Set Aside folder back into Mods,
    sorted like a new download. Files that look like they were set aside by mistake are
    ticked; ones that are already in Mods, or older than what's there, are not.
  * Bring mods over from another folder: move everything from another Mods folder (for
    example a second Sims 4 folder the game doesn't use) into the real one. A script mod
    and the files beside it travel together. Identical copies are left where they are.

Both are a single entry in History, so one Undo reverses the whole thing.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from . import classify, config, dbpf, sorter

TRAVELS_WITH_SCRIPT = {"gameplay", "other", "overrides", ""}
CHOICE_BATCHES = ("Rejected downloads", "Duplicates", "Checkup", "Organize", "Undone",
                  "Error logs")
SIMS_KINDS = {"package", "script", "tray"}


def _batch_label(name: str) -> str:
    if name.startswith("Replaced"):
        return "Replaced by a download"
    for prefix, label in (("Rejected downloads", "Downloads you set aside"),
                          ("Duplicates", "Duplicates you set aside"),
                          ("Checkup", "Checkup fixes"), ("Organize", "Clutter from organizing"),
                          ("Undone", "Undone placements"), ("Error logs", "Error logs")):
        if name.startswith(prefix):
            return label
    return "Other"


# ------------------------------------------------------------- Set Aside
def list_set_aside(settings: dict, progress=lambda p, m: None) -> dict:
    root = config.set_aside_dir()
    reg = classify.registry(settings.get("registry_url", ""))
    index = sorter._installed_index(config.mods_dir(settings))
    batches = []
    dirs = sorted([d for d in root.iterdir() if d.is_dir()], key=lambda d: d.name)
    for n, d in enumerate(dirs):
        progress(int(n * 100 / max(1, len(dirs))), f"Checking {d.name}")
        files = []
        for p in sorted(d.rglob("*")):
            if not p.is_file() or classify.file_kind(p.name) not in SIMS_KINDS:
                continue
            try:
                item = sorter.plan_item(p, settings, reg, index)
            except Exception as exc:  # noqa: BLE001
                files.append({"path": str(p), "name": p.name, "size": p.stat().st_size,
                              "ticked": False, "note": f"Can't read this file: {exc}",
                              "dest": ""})
                continue
            mistake_batch = d.name.startswith("Replaced")
            if item["status"] == "installed":
                ticked, note = False, "Already in your Mods folder."
            elif item["is_update"]:
                newer = max((Path(pl["replaces"]).stat().st_mtime for pl in item["placements"]
                             if pl["replaces"] and Path(pl["replaces"]).exists()), default=0)
                if newer >= p.stat().st_mtime:
                    ticked, note = False, "A newer copy of this mod is in your Mods folder."
                else:
                    ticked, note = False, ("This is newer than the copy in your Mods folder. "
                                           "Restoring it swaps them.")
            elif item["status"] in ("blocked", "manual", "skip"):
                ticked, note = False, " ".join(item["warnings"]) or "Can't be restored."
            else:
                ticked = mistake_batch
                note = ("Nothing like it is in your Mods folder, so it was probably set aside "
                        "by mistake." if mistake_batch else "Not in your Mods folder.")
            dest = next((pl["rel"] for pl in item["placements"] if not pl["same"]), "")
            files.append({"path": str(p), "name": p.name, "size": p.stat().st_size,
                          "ticked": ticked, "note": note, "dest": dest,
                          "restorable": item["status"] not in ("blocked", "manual", "skip",
                                                               "installed")})
        if files:
            batches.append({"name": d.name, "label": _batch_label(d.name), "files": files})
    progress(100, "Done")
    return {"batches": batches,
            "ticked": sum(1 for b in batches for f in b["files"] if f["ticked"])}


def restore(settings: dict, paths: list[str], progress=lambda p, m: None) -> dict:
    sorter.guard(settings)
    root = config.set_aside_dir().resolve()
    reg = classify.registry(settings.get("registry_url", ""))
    index = sorter._installed_index(config.mods_dir(settings))
    ops: list = []
    restored, skipped = 0, []
    for n, path in enumerate(paths):
        progress(int(n * 100 / max(1, len(paths))), f"Restoring {Path(path).name}")
        p = Path(path)
        try:
            p.resolve().relative_to(root)
        except ValueError:
            skipped.append({"name": p.name, "reason": "Not in Set Aside"})
            continue
        if not p.is_file():
            skipped.append({"name": p.name, "reason": "No longer there"})
            continue
        item = sorter.plan_item(p, settings, reg, index)
        if item["status"] in ("blocked", "manual", "skip", "installed"):
            skipped.append({"name": p.name, "reason": item["status"]})
            continue
        sorter._place_item(p, item, settings, ops, after="none", index=index)
        restored += 1
    _prune_empty(root, ops, keep_root=True)
    entry = sorter._record(f"Restored {restored} file{'s' if restored != 1 else ''} from Set Aside", ops)
    progress(100, "Done")
    return {"ok": True, "restored": restored, "skipped": skipped, "journal": entry["id"]}


# ------------------------------------------------------- another folder
def _check_source(folder: str, settings: dict) -> Path:
    src = Path(folder)
    if not src.is_dir():
        raise ValueError("That folder doesn't exist.")
    mods = config.mods_dir(settings).resolve()
    s = src.resolve()
    if s == mods or mods in s.parents or s in mods.parents:
        raise ValueError("That's your current Mods folder (or holds it). Pick the other one.")
    return src


def _units(src: Path) -> tuple[list, int]:
    """Split a folder into things to place: a script mod with its files, or single files."""
    units, archives = [], 0
    for dirpath, _dirs, names in os.walk(src):
        d = Path(dirpath)
        files = [d / n for n in sorted(names)]
        archives += sum(1 for f in files if classify.file_kind(f.name) == "archive")
        sims = [f for f in files if classify.file_kind(f.name) in SIMS_KINDS | {"companion"}]
        scripts = [f for f in sims if classify.file_kind(f.name) == "script"]
        used = set()
        if scripts and d != src:
            group = []
            for f in sims:
                k = classify.file_kind(f.name)
                if k in ("script", "companion"):
                    group.append(f)
                elif k == "package":
                    info = dbpf.inspect_package(str(f), [])
                    if classify.category_from_info(info, f.name) in TRAVELS_WITH_SCRIPT:
                        group.append(f)
            units.append((d, group))
            used |= set(group)
        elif scripts:
            for sc in scripts:
                norm = classify.normalized_stem(sc.name)
                group = [f for f in sims if f not in used and
                         (f == sc or classify.normalized_stem(f.name) == norm)]
                units.append((d, group))
                used |= set(group)
        for f in sims:
            if f not in used and classify.file_kind(f.name) in SIMS_KINDS:
                units.append((f, None))
    return units, archives


def plan_import(settings: dict, folder: str, progress=lambda p, m: None) -> dict:
    src = _check_source(folder, settings)
    reg = classify.registry(settings.get("registry_url", ""))
    index = sorter._installed_index(config.mods_dir(settings))
    progress(5, "Looking through the folder")
    units, archives = _units(src)
    items = []
    for n, (u, group) in enumerate(units):
        progress(5 + int(n * 90 / max(1, len(units))), f"Reading {u.name}")
        try:
            it = sorter.plan_item(u, settings, reg, index, group=group)
        except Exception as exc:  # noqa: BLE001
            it = {"title": u.name, "status": "blocked", "warnings": [str(exc)], "placements": [],
                  "kind": "", "category": ""}
        items.append({"title": it["title"], "status": it["status"], "kind": it["kind"],
                      "category": it["category"], "warnings": it["warnings"],
                      "files": len(group) if group else 1,
                      "dest": next((pl["rel"] for pl in it["placements"] if not pl["same"]), "")})
    counts: dict[str, int] = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    progress(100, "Done")
    return {"folder": str(src), "items": items, "counts": counts, "archives": archives,
            "files": sum(it["files"] for it in items)}


def apply_import(settings: dict, folder: str, include_held: bool = False,
                 progress=lambda p, m: None) -> dict:
    sorter.guard(settings)
    src = _check_source(folder, settings)
    reg = classify.registry(settings.get("registry_url", ""))
    index = sorter._installed_index(config.mods_dir(settings))
    units, _ = _units(src)
    ops: list = []
    moved_units, left, held = 0, 0, 0
    for n, (u, group) in enumerate(units):
        progress(int(n * 100 / max(1, len(units))), f"Moving {u.name}")
        if group is not None and not all(p.exists() for p in group):
            continue
        if group is None and not u.exists():
            continue
        item = sorter.plan_item(u, settings, reg, index, group=group)
        if item["status"] == "installed":
            left += 1
            continue
        if item["status"] in ("blocked", "manual", "skip"):
            left += 1
            continue
        if item["status"] == "held" and not include_held:
            held += 1
            continue
        sorter._place_item(u, item, settings, ops, after="none", index=index)
        moved_units += 1
    _prune_empty(src, ops, keep_root=True)
    moved = sum(1 for o in ops if o["op"] == "move")
    entry = sorter._record(f"Brought {moved} files over from {src.name}", ops)
    progress(100, "Done")
    return {"ok": True, "moved": moved, "mods": moved_units, "left": left, "held": held,
            "journal": entry["id"]}


def _prune_empty(root: Path, ops: list, keep_root: bool) -> None:
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda x: len(x.parts),
                    reverse=True):
        try:
            if not any(d.iterdir()):
                d.rmdir()
                ops.append({"op": "rmdir", "dst": str(d)})
        except OSError:
            continue


# ------------------------------------------------------------ Sims folders
def sims_candidates(settings: dict) -> list[dict]:
    """Every Sims 4 folder on this PC Hearthkeep can find, with signs of which one the
    game actually uses (saves, GameVersion.txt)."""
    home = Path.home()
    cands = [config.default_sims_dir(), home / "Documents" / "Electronic Arts" / "The Sims 4",
             home / "OneDrive" / "Documents" / "Electronic Arts" / "The Sims 4"]
    for od in home.glob("OneDrive*"):
        cands.append(od / "Documents" / "Electronic Arts" / "The Sims 4")
    current = config.sims_dir(settings)
    seen, out = set(), []
    for c in [current] + cands:
        try:
            key = str(c.resolve()).lower()
        except OSError:
            continue
        if key in seen or not c.exists():
            continue
        seen.add(key)
        saves = c / "saves"
        save_files = [p for p in saves.glob("*.save")] if saves.exists() else []
        gv = c / "GameVersion.txt"
        mods = c / "Mods"
        mod_count = 0
        if mods.exists():
            for _r, _d, names in os.walk(mods):
                mod_count += sum(1 for n in names if n.lower().endswith((".package", ".ts4script")))
        last = max([p.stat().st_mtime for p in save_files] + ([gv.stat().st_mtime] if gv.exists() else []),
                   default=0)
        out.append({"path": str(c), "current": key == str(current.resolve()).lower(),
                    "saves": len(save_files), "game_version": gv.exists(), "mods": mod_count,
                    "mods_path": str(mods), "last_played": last,
                    "looks_used": bool(save_files) or gv.exists()})
    return out
