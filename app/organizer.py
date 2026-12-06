"""Organize an existing Mods folder into Hearthkeep's layout.

Hearthkeep builds a plan first, grouped by the folders already in Mods. The player
ticks which folders to reorganize; nothing moves until they apply it, and it can be
undone from History.

Rules:
  * Script mods (and the gameplay files that sit with them) go to Mods/Script Mods.
  * CAS, Build Buy, poses and other packages go to their category folder, then a
    creator folder when the creator is known.
  * Tray files go to Tray, zips go to Arrivals, programs and clutter go to Set Aside.
  * Folders Hearthkeep already manages are left alone.
  * Folders whose names suggest load order (starting with ! _ ~ or zz) are not ticked,
    because moving them can change which override wins.
"""
from __future__ import annotations

import time
from pathlib import Path

from . import classify, config, scanner, sorter, sorting

LOAD_ORDER_PREFIXES = ("!", "_", "~", "zz")
TRAVELS_WITH_SCRIPT = {"gameplay", "other", "overrides", ""}


def _is_load_order(name: str) -> bool:
    return name.lower().startswith(LOAD_ORDER_PREFIXES)


def _managed_names(settings: dict) -> set[str]:
    names = {n.lower() for n in settings["category_folders"].values()}
    names.add((settings.get("script_folder") or "Script Mods").lower())
    return names


def _unit_key(f: dict, managed: set, include_managed: bool) -> str:
    """Folders are grouped by their top folder; when re-sorting Hearthkeep's own folders,
    by their second level too ("CAS/Pralinesims"), so each can be ticked on its own."""
    if include_managed and f["folder"].lower() in managed:
        parts = f["id"].split("/")
        return "/".join(parts[:2]) if len(parts) > 2 else parts[0]
    return f["folder"] or ""


def plan(settings: dict, include_managed: bool = False) -> dict:
    mods = config.mods_dir(settings)
    if not mods.exists():
        return {"exists": False, "units": [], "summary": {}}
    scan = scanner.scan(settings, config.load_state())
    files = scan["files"]
    cats = settings["category_folders"]
    script_dir = config.script_folder(settings)
    tray = config.tray_dir(settings)
    inbox = config.inbox_dirs(settings)[0]
    aside = config.set_aside_dir() / "Organize"
    managed = _managed_names(settings)
    script_name = (settings.get("script_folder") or "Script Mods").lower()
    unsorted_name = settings["category_folders"]["other"].lower()
    known = sorting.known_creators(mods, settings)

    def skip_folder(f) -> bool:
        """Folders left alone: Hearthkeep's own (unless re-sorting them), never Script Mods.
        Unsorted is always worth another look."""
        top = f["folder"].lower()
        if top == script_name:
            return True
        if top in managed and top != unsorted_name:
            return not include_managed
        return False

    by_dir: dict[str, list[dict]] = {}
    for f in files:
        by_dir.setdefault(str(Path(f["path"]).parent), []).append(f)

    moves: dict[str, dict] = {}   # src path -> move

    def add(f, dest: Path, why: str):
        if Path(f["path"]) == dest:
            return
        moves[f["path"]] = {"src": f["id"], "src_path": f["path"], "dst_path": str(dest),
                            "dst": _display(dest, mods, tray, inbox), "why": why,
                            "unit": _unit_key(f, managed, include_managed)}

    # 1. Script mods and what travels with them
    handled = set()
    for f in files:
        if f["kind"] != "script" or skip_folder(f):
            continue
        here = Path(f["path"]).parent
        if here == mods:
            norm = f["norm"]
            group = [g for g in by_dir[str(here)] if g["norm"] == norm or g["path"] == f["path"]]
        else:
            group = [g for g in by_dir[str(here)]
                     if g["kind"] in ("script", "companion")
                     or (g["kind"] == "package" and g["category"] in TRAVELS_WITH_SCRIPT)]
        for g in group:
            if g["path"] in handled:
                continue
            handled.add(g["path"])
            add(g, script_dir / g["name"], "Script mod" if g["kind"] == "script"
                else "Belongs with a script mod")

    # 2. Everything else
    for f in files:
        if f["path"] in handled or skip_folder(f):
            continue
        k = f["kind"]
        if k == "package":
            if f["name"].lower().startswith(("!", "zz", "~")):
                continue   # named to load first or last; moving it could change what wins
            who = known.get(sorting._norm(f["creator"]), f["creator"]) if f["creator"] else ""
            dest = mods / sorting.package_folder(settings, f["category"] or "other",
                                                 f.get("sub", ""), who, f["name"])
            label = _cat_label(f["category"])
            if f["category"] == "cas" and f.get("sub"):
                label = sorting.CAS_SUB_LABELS.get(f["sub"], "CAS")
            add(f, dest / f["name"], label)
        elif k == "tray":
            add(f, tray / f["name"], "Tray file")
        elif k == "archive":
            add(f, inbox / f["name"], "Zip file, unpack it from Arrivals")
        elif k == "danger":
            add(f, aside / f["id"], "Program or shortcut, not a mod")
        elif k == "junk":
            add(f, aside / f["id"], "Readme or picture the game ignores")

    # 3. Collisions: two files that would land on the same name
    taken: dict[str, str] = {}
    existing = {f["path"] for f in files}
    for m in moves.values():
        d = m["dst_path"]
        clash = (d in existing and d not in moves) or d in taken
        if clash:
            p = Path(d)
            n = 2
            while str(p) in existing or str(p) in taken:
                p = Path(d).with_name(f"{Path(d).stem} ({n}){Path(d).suffix}")
                n += 1
            if Path(d).suffix.lower() in classify.COMPANION_EXTS:
                m["skip"] = "Another mod already has a settings file with this name"
                continue
            m["dst_path"] = str(p)
            m["dst"] = _display(p, mods, tray, inbox)
            m["why"] += " (renamed, a file with this name is already there)"
        taken[m["dst_path"]] = m["src_path"]

    # 4. Group into units the player can tick
    units: dict[str, dict] = {}
    for f in files:
        key = _unit_key(f, managed, include_managed)
        top = key.split("/")[0]
        if key not in units:
            kind = ("loose" if not key else "managed" if top.lower() in managed
                    else "load_order" if _is_load_order(key) else "folder")
            units[key] = {"key": key, "label": key or "Loose files in Mods", "kind": kind,
                          "selected": kind in ("loose", "folder", "managed"), "files": 0,
                          "moves": [],
                          "skipped": []}
        units[key]["files"] += 1
    for m in moves.values():
        u = units[m["unit"]]
        (u["skipped"] if m.get("skip") else u["moves"]).append(m)
    for u in units.values():
        u["moves"].sort(key=lambda m: m["dst"].lower())
        if u["kind"] == "load_order":
            u["note"] = ("The name suggests it controls load order, so it's not ticked. "
                         "Moving it can change which override wins.")
        elif u["kind"] == "managed" and not u["moves"]:
            u["note"] = "Already where Hearthkeep would put it."
        elif not u["moves"]:
            u["note"] = "Already in good shape."

    ordered = sorted(units.values(), key=lambda u: (u["kind"] != "loose", -len(u["moves"]),
                                                    u["label"].lower()))
    to_move = [m for u in ordered for m in u["moves"]]
    return {
        "exists": True,
        "units": [u for u in ordered if u["moves"] or u["skipped"] or u["kind"] == "load_order"],
        "already_tidy": [u["label"] for u in ordered if not u["moves"] and u["kind"] != "load_order"],
        "summary": {
            "files": len(files), "moves": len(to_move),
            "scripts": sum(1 for m in to_move if m["dst_path"].startswith(str(script_dir))),
            "set_aside": sum(1 for m in to_move if m["dst_path"].startswith(str(aside))),
        },
    }


def _cat_label(cat: str) -> str:
    return {"cas": "CAS", "buildbuy": "Build Buy", "gameplay": "Gameplay tuning",
            "poses": "Poses and animations", "overrides": "Override or default",
            "other": "Not sure what it is"}.get(cat, "Package")


def _display(dest: Path, mods: Path, tray: Path, inbox: Path) -> str:
    for base, label in ((mods, "Mods"), (tray, "Tray"), (config.set_aside_dir(), "Set Aside"),
                        (inbox, "Arrivals")):
        try:
            return f"{label}/" + str(dest.relative_to(base)).replace("\\", "/")
        except ValueError:
            continue
    return str(dest)


def apply(settings: dict, unit_keys: list[str], include_managed: bool = False) -> dict:
    sorter.guard(settings)
    p = plan(settings, include_managed)
    mods = config.mods_dir(settings)
    chosen = [u for u in p["units"] if u["key"] in unit_keys]
    ops: list = []
    stamp = time.strftime("%Y-%m-%d %H.%M.%S")
    source_dirs = set()
    for u in chosen:
        for m in u["moves"]:
            src = Path(m["src_path"])
            if not src.exists():
                continue
            dst = Path(m["dst_path"])
            if m["dst"].startswith("Set Aside/"):
                dst = config.set_aside_dir() / f"Organize {stamp}" / m["src"]
            source_dirs.add(src.parent)
            sorter._move(src, dst, ops)
    # Tidy up folders the move left empty (recorded, so Undo recreates them)
    for d in sorted(source_dirs, key=lambda x: len(x.parts), reverse=True):
        cur = d
        while cur != mods and cur.exists() and not any(cur.iterdir()):
            cur.rmdir()
            ops.append({"op": "rmdir", "dst": str(cur)})
            cur = cur.parent
    sorter._carry_state(ops, settings)
    entry = sorter._record("Organized Mods folder", ops)
    moved = sum(1 for o in ops if o["op"] == "move")
    return {"ok": True, "moved": moved, "journal": entry["id"]}
