"""Find duplicate mods and set aside the older copies.

Three kinds:
  exact      the same file more than once, even under different names
  version    the same mod with different version numbers in the name
  same_item  two package files that hold exactly the same CAS parts or objects
             (the same CC downloaded twice from different places)

When one package holds only part of what another holds (often a merged CC file),
Hearthkeep shows the overlap but doesn't tick it, so a big merged file is never set
aside by accident.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import time
from pathlib import Path

from . import config, dbpf, matching, scanner, sorter

MAX_OVERLAPS = 150
BIG_GROUP = 4          # a "same item" group bigger than this is shown but not ticked
COPY_RE = re.compile(r"(?i)(\bcopy\b|\(\d+\)|\s-\s?copy|_copy)")
VER_RE = re.compile(r"(?i)(?:^|[\s_\-.(])v?(?:er(?:sion)?)?[\s.]?(\d+(?:[._]\d+){0,3})[a-z]?(?=$|[\s_\-.)])")


def version_of(name: str) -> tuple:
    stem = Path(name).stem
    found = VER_RE.findall(stem)
    if not found:
        return ()
    return tuple(int(x) for x in re.split(r"[._]", found[-1]) if x.isdigit())


STRAY_FOLDERS = ("unsorted/", "set aside/", "downloads/")


def _tidiness(m: dict) -> tuple:
    """Higher is tidier: not named like a copy, not in Unsorted, in a creator folder."""
    rel = m["id"].replace("\\", "/").lower()
    copyish = bool(COPY_RE.search(m["name"])) or m["name"].lower().startswith("copy")
    return (not copyish, not rel.startswith(STRAY_FOLDERS), rel.count("/"))


def _rank(members: list[dict], exact: bool = False) -> list[dict]:
    """Best copy first: highest version in the name (when names have them), then newest
    date, then a name without 'Copy' or '(2)'. Identical copies have nothing newer to
    prefer, so the one in the tidiest place is kept."""
    if exact:
        return sorted(members, key=_tidiness, reverse=True)
    versions = [version_of(m["name"]) for m in members]
    use_versions = all(versions) and len(set(versions)) > 1
    return sorted(members, key=lambda m: (version_of(m["name"]) if use_versions else (),
                                          round(m["mtime"] / 60),
                                          not COPY_RE.search(m["name"])), reverse=True)


def _sha1(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _brief(f: dict) -> dict:
    return {"id": f["id"], "name": f["name"], "mtime": f["mtime"], "size": f["size"]}


def find(settings: dict, progress=lambda pct, msg: None) -> dict:
    progress(5, "Reading your Mods folder")
    scan = scanner.scan(settings, config.load_state())
    files = [f for f in scan["files"] if f["kind"] in ("package", "script")]
    groups: list[dict] = []
    removed: set[str] = set()

    def add_group(kind, members, why):
        members = _rank(members, exact=(kind == "exact"))
        keep, rest = members[0], [m for m in members[1:] if m["id"] not in removed]
        if not rest:
            return
        ticked = True
        if kind == "same_item" and len(members) > BIG_GROUP:
            ticked = False
            why += (f" That's {len(members)} files holding one item, which is unusual. "
                    "Look them over before setting any aside.")
        if ticked:
            removed.update(m["id"] for m in rest)
        groups.append({"kind": kind, "keep": _brief(keep), "remove": [_brief(m) for m in rest],
                       "ticked": ticked, "why": why,
                       "space": sum(m["size"] for m in rest)})

    # 1. exact copies
    progress(20, "Looking for exact copies")
    by_size: dict[int, list] = {}
    for f in files:
        by_size.setdefault(f["size"], []).append(f)
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_hash: dict[str, list] = {}
        for f in same_size:
            try:
                by_hash.setdefault(_sha1(f["path"]), []).append(f)
            except OSError:
                continue
        for same in by_hash.values():
            if len(same) > 1:
                add_group("exact", same, "These files are identical.")

    # 2. older versions
    progress(45, "Looking for older versions")
    by_norm: dict[tuple, list] = {}
    for f in files:
        if f["id"] not in removed:
            by_norm.setdefault((f["kind"], f["norm"]), []).append(f)
    for lst in by_norm.values():
        if len(lst) < 2 or len({x["name"].lower() for x in lst}) < 2:
            continue
        # Similar names aren't enough: V1 and V2 are often different designs. Only files
        # that hold the same items (or mostly the same tuning) are versions of one mod.
        clusters: list[list] = []
        for f in lst:
            for c in clusters:
                if matching.same_mod(f["kind"], c[0]["path"], f["path"]):
                    c.append(f)
                    break
            else:
                clusters.append([f])
        for c in clusters:
            if len(c) > 1:
                add_group("version", c, "Same mod, different versions. The highest version, "
                                        "or the newest file, is kept.")

    # 3. same CC item in different files
    progress(65, "Reading inside your CC")
    keyed = []
    for f in files:
        if f["kind"] != "package" or f["id"] in removed or f["category"] not in ("cas", "buildbuy", "other"):
            continue
        try:
            keys = dbpf.read_item_keys(f["path"])
        except OSError:
            continue
        if keys:
            keyed.append((f, frozenset(keys)))
    by_keys: dict[frozenset, list] = {}
    for f, keys in keyed:
        by_keys.setdefault(keys, []).append(f)
    for same in by_keys.values():
        if len(same) > 1:
            add_group("same_item", same, "These files contain the same in-game item.")

    # 4. partial overlaps (shown, not ticked)
    progress(85, "Checking for overlaps")
    owners: dict[str, list] = {}
    for f, keys in keyed:
        if f["id"] in removed:
            continue
        for k in keys:
            owners.setdefault(k, []).append((f, keys))
    seen_pairs = set()
    overlaps = []
    for lst in owners.values():
        if len(lst) < 2:
            continue
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                (a, ka), (b, kb) = lst[i], lst[j]
                pair = tuple(sorted((a["id"], b["id"])))
                if pair in seen_pairs or ka == kb:
                    continue
                seen_pairs.add(pair)
                small, big = (a, b) if len(ka) <= len(kb) else (b, a)
                shared = len(ka & kb)
                overlaps.append({"kind": "overlap", "keep": _brief(big), "remove": [_brief(small)],
                                 "ticked": False, "space": small["size"],
                                 "why": f"{small['name']} shares {shared} item"
                                        f"{'s' if shared > 1 else ''} with {big['name']}. "
                                        "Often one is a merged file. Check before setting it aside."})
                if len(overlaps) >= MAX_OVERLAPS:
                    break
    progress(100, "Done")
    groups += overlaps
    ticked = [g for g in groups if g["ticked"]]
    return {"groups": groups,
            "summary": {"groups": len(groups),
                        "files": sum(len(g["remove"]) for g in ticked),
                        "space": sum(g["space"] for g in ticked)}}


def set_aside(settings: dict, rels: list[str]) -> dict:
    sorter.guard(settings)
    mods = config.mods_dir(settings)
    ops: list = []
    dest = config.set_aside_dir() / f"Duplicates {time.strftime('%Y-%m-%d %H.%M.%S')}"
    for rel in rels:
        p = mods / rel
        try:
            p.resolve().relative_to(mods.resolve())
        except ValueError:
            continue
        if p.is_file():
            sorter._move(p, dest / rel, ops)
    entry = sorter._record(f"Set aside {len(ops)} duplicate{'s' if len(ops) != 1 else ''}", ops)
    return {"ok": True, "count": len(ops), "journal": entry["id"]}


# ------------------------------------------------------------------ Set Aside
def set_aside_info() -> dict:
    root = config.set_aside_dir()
    files = [p for p in root.rglob("*") if p.is_file()]
    return {"folder": str(root), "files": len(files), "size": sum(p.stat().st_size for p in files)}


def empty_set_aside() -> dict:
    """Permanently delete everything in Set Aside."""
    root = config.set_aside_dir()
    info = set_aside_info()
    for child in list(root.iterdir()):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
    return {"ok": True, "deleted": info["files"], "freed": info["size"]}
