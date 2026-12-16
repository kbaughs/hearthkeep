"""Arrivals (download inbox), placing files, fixes, pausing and undo.

Hearthkeep never deletes a mod on its own. Anything it takes out of Mods goes to
Documents/Hearthkeep/Set Aside so you can look at it, restore it, or delete it yourself.
"""
from __future__ import annotations

import hashlib
import io
import shutil
import time
import uuid
import zipfile
from pathlib import Path

import os

from . import classify, config, dbpf, matching, sorting

SIMS_KINDS = {"package", "script", "tray"}


# ----------------------------------------------------------------- helpers
def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 2
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def _move(src: Path, dst: Path, ops: list) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst = _unique(dst)
    shutil.move(str(src), str(dst))
    ops.append({"op": "move", "src": str(src), "dst": str(dst)})
    return dst


def _stamp() -> str:
    return time.strftime("%Y-%m-%d %H.%M.%S")


def _hash_bytes(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()


def _hash_file(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(p: Path, mods: Path) -> str | None:
    try:
        return str(Path(p).relative_to(mods)).replace("\\", "/")
    except ValueError:
        return None


def _carry_state(ops: list, settings: dict, mark_updated: dict | None = None) -> None:
    """Keep notes, tags and links attached to a file when Hearthkeep moves it inside Mods."""
    mods = config.mods_dir(settings)
    st = config.load_state()
    changed = False
    for op in ops:
        if op["op"] != "move":
            continue
        a, b = _rel(op["src"], mods), _rel(op["dst"], mods)
        if a and b and a in st["mods"]:
            st["mods"][b] = st["mods"].pop(a)
            changed = True
    for old_rel, new_rel in (mark_updated or {}).items():
        rec = st["mods"].pop(old_rel, None)
        if rec is not None:
            rec["status"] = "updated"
            rec.pop("fingerprint", None)
            rec["update_note"] = "Replaced with a newer download"
            st["mods"][new_rel] = rec
            changed = True
    if changed:
        config.save_state(st)


def _record(title: str, ops: list) -> dict:
    entry = {"id": uuid.uuid4().hex[:10], "time": time.time(), "title": title, "ops": ops}
    if ops:
        j = config.load_journal()
        j.append(entry)
        config.save_journal(j)
    return entry


def game_running() -> bool:
    import subprocess
    import sys
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                             timeout=6, creationflags=0x08000000).stdout.lower()
    except Exception:  # noqa: BLE001
        return False
    return any(x in out for x in ('"ts4_x64.exe"', '"ts4_dx9_x64.exe"', '"ts4.exe"'))


class GameRunning(Exception):
    pass


def guard(settings: dict) -> None:
    if settings.get("guard_game_running", True) and game_running():
        raise GameRunning("The Sims 4 is running. Close the game before moving mods.")


# ------------------------------------------------------------ installed index
def _installed_index(mods: Path) -> dict:
    idx: dict[tuple, list[Path]] = {}
    if not mods.exists():
        return idx
    for p in mods.rglob("*"):
        if p.is_file():
            k = classify.file_kind(p.name)
            if k in ("package", "script"):
                idx.setdefault((k, classify.normalized_stem(p.name)), []).append(p)
    return idx


# ------------------------------------------------------------------- plans
def _members(src: Path, group: list | None = None):
    """Return [(member_name, kind, loader)] for a download.

    Zip contents are read up front and the zip is closed right away, because Windows
    will not let us move a file that is still open. A `group` is a set of loose files
    that belong together (a script mod and its packages); their member names are their
    full paths, so placing them moves the real files.
    """
    out = []
    if group is not None:
        for p in group:
            out.append((str(p), classify.file_kind(p.name), (lambda q=p: q.read_bytes())))
        return out
    if classify.ext_of(src.name) == ".zip":
        with zipfile.ZipFile(src) as zf:
            for info in zf.infolist():
                if info.is_dir() or "__macosx" in info.filename.lower():
                    continue
                name = info.filename
                kind = classify.file_kind(Path(name).name)
                data = zf.read(info) if kind in SIMS_KINDS | {"companion"} else b""
                out.append((name, kind, (lambda d=data: d)))
    else:
        out.append((None, classify.file_kind(src.name), (lambda p=src: p.read_bytes())))
    return out


def plan_item(src: Path, settings: dict, reg: dict, index: dict,
              group: list | None = None) -> dict:
    mods = config.mods_dir(settings)
    tray = config.tray_dir(settings)
    cats = settings["category_folders"]
    ext = "" if group is not None else classify.ext_of(src.name)
    if group is not None:
        size = sum(p.stat().st_size for p in group)
        mtime = max(p.stat().st_mtime for p in group)
        main = next((p for p in group if p.suffix.lower() == ".ts4script"), group[0])
        main_name = main.name
    else:
        st = src.stat()
        size, mtime, main_name = st.st_size, st.st_mtime, src.name
    item = {"id": str(src), "name": main_name,
            "folder": str(src.parent if (group is None or src.is_file()) else src),
            "title": classify.clean_title(main_name), "size": size, "mtime": mtime,
            "warnings": [], "placements": [], "status": "ready", "kind": "", "category": "",
            "is_update": False, "needs": [], "files": [str(p) for p in group] if group else []}

    if ext in (".rar", ".7z"):
        item["status"] = "manual"
        item["warnings"].append("Right-click and choose Extract All (or use 7-Zip), then "
                                "Hearthkeep will pick up the files.")
        item["kind"] = "archive"
        return item

    try:
        members = _members(src, group)
    except zipfile.BadZipFile:
        item["status"] = "blocked"
        item["warnings"].append("This zip is damaged. Download it again.")
        return item

    sims, danger, nested, junk, companions = [], [], [], [], []
    for name, kind, load in members:
        if kind in SIMS_KINDS:
            sims.append((name, kind, load))
        elif kind == "danger":
            danger.append(name or src.name)
        elif kind == "archive":
            nested.append(name)
        elif kind == "companion":
            companions.append((name, kind, load))
        else:
            junk.append(name)

    if danger:
        item["status"] = "blocked"
        item["warnings"].append("Contains programs or shortcuts (" + ", ".join(
            Path(d).name for d in danger[:3]) + "). Real Sims mods never include these. "
            "Do not open it. Delete it and scan your PC.")
        return item
    if not sims:
        if nested:
            item["status"] = "manual"
            item["warnings"].append("This zip holds more zips. Unzip it once by hand.")
        elif junk and all(classify.ext_of(j or "") == ".txt" for j in junk):
            item["status"] = "blocked"
            item["warnings"].append("This download is only a text file. Real mods are never "
                                    "just a text file, and this is a known malware trick. "
                                    "Do not follow links inside it.")
        else:
            item["status"] = "skip"
        return item
    if nested:
        item["warnings"].append("Also contains another zip that was not unpacked.")

    scripts = [s for s in sims if s[1] == "script"]
    packages = [s for s in sims if s[1] == "package"]
    trays = [s for s in sims if s[1] == "tray"]
    markers = classify.marker_words(reg)

    pkg_infos = []
    has_cas = False
    for name, kind, load in packages:
        data = load()
        info = dbpf.inspect_package(data, markers)
        pkg_infos.append((name, data, info))
        if info.ok and info.type_counts.get(dbpf.T_CASP):
            has_cas = True
        if not info.ok:
            item["warnings"].append(f"{Path(name or src.name).name} could not be read: "
                                    f"{info.error}")

    script_datas = []
    for name, kind, load in scripts:
        data = load()
        res = classify.inspect_script(io.BytesIO(data), reg)
        script_datas.append((name, data, res))
        if res["suspicious"]:
            item["status"] = "held"
            item["warnings"].append("Script contains unusual code (" +
                                    "; ".join(res["suspicious"][:2]) + ").")
        if not res["ok"]:
            item["status"] = "held"
            item["warnings"].append(res["error"])

    if scripts and has_cas:
        item["status"] = "held"
        item["warnings"].append("This looks like CAS custom content but includes a script "
                                "file. CC almost never needs one, and this is how most Sims "
                                "malware spreads. Only place it if you trust the creator.")

    # Folder names leave out version numbers, so v1.5 lands in the same folder as v1.4.
    title = classify.clean_title(classify.VERSION_RE.sub("", Path(main_name).stem) + ".x")
    item["group"] = title
    creator = classify.guess_creator(main_name) or (
        classify.guess_creator(Path(sims[0][0]).name) if sims[0][0] else "")
    planned: set[str] = set()

    def find_installed(kind, fname, data):
        """An installed file that is this same mod: identical, or an older version of it.
        Names only shortlist candidates; the contents decide (V1 and V2 are often
        different designs, not versions)."""
        for old in index.get((kind, classify.normalized_stem(fname)), []):
            if not old.exists() or str(old) in planned:
                continue
            if old.stat().st_size == len(data) and _hash_file(old) == _hash_bytes(data):
                return old, True
            if matching.same_mod(kind, old, data):
                return old, False
        return None, False

    def add(name, kind, data, dest: Path):
        fname = Path(name).name if name else src.name
        same = False
        replaces = None
        if dest.exists() and str(dest) not in planned:
            if _hash_file(dest) == _hash_bytes(data):
                same = True
            elif kind == "companion":
                same = True  # keep the player's own settings file
            elif kind in ("package", "script") and matching.same_mod(kind, dest, data):
                replaces = str(dest)
            else:
                # A different mod that happens to share the file name: keep both.
                dest = _unique(dest)
                while str(dest) in planned:
                    dest = _unique(dest.with_name(dest.stem + "_" + dest.suffix))
        elif kind in ("package", "script"):
            old, identical = find_installed(kind, fname, data)
            if old is not None and identical:
                same, dest = True, old
            elif old is not None:
                replaces = str(old)
        if replaces:
            item["is_update"] = True
        planned.add(str(dest))
        item["placements"].append({"member": name, "kind": kind, "dest": str(dest),
                                   "rel": _display(dest, mods, tray),
                                   "replaces": replaces, "same": same})

    if scripts:
        item["kind"] = "script"
        item["category"] = "script"
        # Script mods and everything that came with them share one folder, one level
        # inside Mods. If the mod is already installed somewhere that works, update it there.
        folder = None
        for name, data, _ in script_datas:
            old, _same = find_installed("script", Path(name or src.name).name, data)
            if old is not None and len(old.relative_to(mods).parts) <= 2:
                folder = old.parent
                break
        if folder is None:
            folder = config.script_folder(settings)
        for name, data, _ in script_datas:
            add(name, "script", data, folder / Path(name or src.name).name)
        for name, data, _ in pkg_infos:
            add(name, "package", data, folder / Path(name or src.name).name)
        for name, kind, load in companions:
            add(name, "companion", load(), folder / Path(name).name)
    elif packages:
        # Each file is sorted on its own: a zip can hold a hair and its matching earrings.
        known = sorting.known_creators(mods, settings)
        archive_creator = sorting.creator(src.name, None, known) if group is None else ""
        votes: dict[str, int] = {}
        for name, data, info in pkg_infos:
            fname = Path(name or src.name).name
            cat, sub = sorting.classify(info, fname)
            votes[cat] = votes.get(cat, 0) + 1
            who = sorting.creator(fname, info, known) or archive_creator
            old, _same = find_installed("package", fname, data)
            if old is not None:
                dest = old.parent / fname
            else:
                dest = mods / sorting.package_folder(settings, cat, sub, who, fname) / fname
            add(name, "package", data, dest)
            item.setdefault("subs", []).append(sub)
        cat = max(votes, key=votes.get)
        item["kind"] = "package"
        item["category"] = cat
        item["sub"] = max(set(item["subs"]), key=item["subs"].count) if cat == "cas" else ""
    for name, kind, load in trays:
        if not item["kind"]:
            item["kind"] = "tray"
            item["category"] = "tray"
        add(name, "tray", load(), tray / Path(name or src.name).name)

    if item["placements"] and all(p["same"] for p in item["placements"]):
        item["status"] = "installed"

    needs = set()
    for _, _, info in pkg_infos:
        needs |= set(classify.libraries_from_markers(info.markers, reg))
    for _, _, res in script_datas:
        needs |= set(res["needs"])
    for lib in reg["libraries"]:
        if lib["id"] in needs and not any(
                classify.library_by_filename(p.name, reg) == lib["id"]
                for plist in index.values() for p in plist):
            item["needs"].append({"name": lib["name"], "url": lib["url"]})
    return item


def _display(dest: Path, mods: Path, tray: Path) -> str:
    for base, label in ((mods, "Mods"), (tray, "Tray")):
        try:
            return f"{label}/" + str(dest.relative_to(base)).replace("\\", "/")
        except ValueError:
            continue
    return str(dest)


def _inbox_file(path: str, settings: dict) -> Path | None:
    p = Path(path)
    if any(p.parent == d for d in config.inbox_dirs(settings)) and p.is_file():
        return p
    return None


def _belongs_to(script: Path, other: Path) -> bool:
    """A loose file that came with a loose script mod: same folder, name starts with the
    script's name (tyjokr_ColorSliders.ts4script -> tyjokr_ColorSliders_CAS.package)."""
    stem = script.stem.lower()
    name = other.name.lower()
    if len(stem) < 6 or other == script or not name.startswith(stem):
        return False
    return name[len(stem)] in "._- "


def inbox_units(settings: dict) -> list[tuple[Path, list | None]]:
    """Downloads to show in Arrivals: (file, None) or (script, [script + its loose files])."""
    files = []
    for d in config.inbox_dirs(settings):
        if d.exists():
            files += [p for p in d.iterdir() if p.is_file()
                      and not p.name.endswith((".crdownload", ".part", ".tmp"))]
    units, used = [], set()
    for sc in [p for p in files if classify.file_kind(p.name) == "script"]:
        mates = [p for p in files if p.parent == sc.parent and _belongs_to(sc, p)
                 and classify.file_kind(p.name) in ("package", "companion")]
        if mates:
            units.append((sc, [sc] + mates))
            used.update([sc, *mates])
    for p in files:
        if p in used:
            continue
        kind = classify.file_kind(p.name)
        if kind in SIMS_KINDS or kind == "archive":
            units.append((p, None))
    return sorted(units, key=lambda u: u[0].stat().st_mtime, reverse=True)


def _unit_group(src: Path, settings: dict) -> list | None:
    for p, group in inbox_units(settings):
        if p == src:
            return group
    return None


def list_inbox(settings: dict) -> dict:
    reg = classify.registry(settings.get("registry_url", ""))
    dirs = config.inbox_dirs(settings)
    out = {"folders": [{"path": str(d), "exists": d.exists()} for d in dirs], "items": []}
    index = _installed_index(config.mods_dir(settings))
    for p, group in inbox_units(settings):
        try:
            item = plan_item(p, settings, reg, index, group=group)
        except Exception as exc:  # noqa: BLE001
            item = {"id": str(p), "name": p.name, "folder": str(p.parent), "title": p.name,
                    "status": "blocked", "warnings": [f"Could not read: {exc}"],
                    "placements": [], "size": 0, "mtime": 0, "kind": "", "category": "",
                    "is_update": False, "needs": []}
        if item["status"] != "skip":
            out["items"].append(item)
    return out


def _place_item(src: Path, item: dict, settings: dict, ops: list, after: str = "processed",
                index: dict | None = None) -> None:
    """Carry out one planned item. Files are moved (loose files and groups) or unpacked
    (zips). Whatever it replaces is set aside. `after`: what to do with a zip afterwards."""
    mods = config.mods_dir(settings)
    replaced: dict = {}
    group_files: list = []
    aside = config.set_aside_dir() / f"Replaced {_stamp()}"
    loads = {name: load for name, _, load in _members(src)} \
        if src.is_file() and classify.ext_of(src.name) == ".zip" else {}
    for pl in item["placements"]:
        if pl["same"]:
            r = _rel(Path(pl["dest"]), mods)
            if r:
                group_files.append(r)
            continue
        old_rel = None
        if pl["replaces"]:
            old = Path(pl["replaces"])
            old_rel = _rel(old, mods)
            if old.exists():
                _move(old, aside / old.name, ops)
        dest = _unique(Path(pl["dest"]))
        dest.parent.mkdir(parents=True, exist_ok=True)
        member = pl["member"]
        if member is None:
            shutil.move(str(src), str(dest))
            ops.append({"op": "move", "src": str(src), "dst": str(dest)})
        elif os.path.isabs(member) and Path(member).is_file():
            shutil.move(member, str(dest))
            ops.append({"op": "move", "src": member, "dst": str(dest)})
        else:
            dest.write_bytes(loads[member]())
            ops.append({"op": "extract", "dst": str(dest)})
        if index is not None and pl["kind"] in ("package", "script"):
            index.setdefault((pl["kind"], classify.normalized_stem(dest.name)), []).append(dest)
        new_rel = _rel(dest, mods)
        if new_rel:
            group_files.append(new_rel)
            if old_rel:
                replaced[old_rel] = new_rel
    if after == "processed" and src.is_file() and src.exists():
        _move(src, config.processed_dir() / src.name, ops)
    _carry_state([], settings, replaced)
    if group_files:
        st = config.load_state()
        st["groups"][item.get("group") or item["title"]] = sorted(set(group_files))
        config.save_state(st)


def place(item_ids: list[str], settings: dict, force: bool = False) -> dict:
    guard(settings)
    reg = classify.registry(settings.get("registry_url", ""))
    mods = config.mods_dir(settings)
    placed, skipped = [], []
    for iid in item_ids:
        src = _inbox_file(iid, settings)
        if src is None:
            skipped.append({"id": iid, "reason": "File is no longer in the folder"})
            continue
        index = _installed_index(mods)
        group = _unit_group(src, settings)
        item = plan_item(src, settings, reg, index, group=group)
        if item["status"] in ("blocked", "manual", "skip") or (
                item["status"] == "held" and not force):
            skipped.append({"id": iid, "reason": item["status"]})
            continue
        ops: list = []
        _place_item(src, item, settings, ops)
        entry = _record(f"Placed {item['title']}", ops)
        placed.append({"id": iid, "journal": entry["id"], "title": item["title"]})
    return {"placed": placed, "skipped": skipped}


def set_aside_inbox(item_ids: list[str], settings: dict) -> dict:
    ops: list = []
    dest = config.set_aside_dir() / f"Rejected downloads {_stamp()}"
    for iid in item_ids:
        src = _inbox_file(iid, settings)
        if src is not None:
            for f in _unit_group(src, settings) or [src]:
                if f.exists():
                    _move(f, dest / f.name, ops)
    _record("Set aside downloads", ops)
    return {"ok": True, "count": len(ops)}


# -------------------------------------------------------------------- fixes
def apply_fix(fix: str, rels: list[str], settings: dict) -> dict:
    guard(settings)
    mods = config.mods_dir(settings)
    ops: list = []
    done = 0
    stamp = _stamp()
    for rel in rels:
        p = (mods / rel)
        try:
            p.resolve().relative_to(mods.resolve())
        except ValueError:
            continue
        if fix == "remove_empty":
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
                ops.append({"op": "rmdir", "dst": str(p)})
                done += 1
            continue
        if not p.exists():
            continue
        if fix == "set_aside":
            _move(p, config.set_aside_dir() / f"Checkup {stamp}" / rel, ops)
        elif fix == "to_inbox":
            _move(p, config.inbox_dirs(settings)[0] / p.name, ops)
        elif fix == "to_tray":
            _move(p, config.tray_dir(settings) / p.name, ops)
        elif fix == "lift_packages":
            parts = Path(rel).parts
            _move(p, mods / parts[0] / p.name, ops)
        elif fix == "lift_scripts":
            # Bring the script and everything in its folder into the Script Mods folder.
            parent = p.parent
            if parent == mods or not parent.exists():
                continue
            target = config.script_folder(settings)
            for child in list(parent.iterdir()):
                if child.is_file():
                    _move(child, target / child.name, ops)
        else:
            return {"ok": False, "error": f"Unknown fix {fix}"}
        done += 1
    _carry_state(ops, settings)
    entry = _record(f"Checkup fix: {fix}", ops)
    return {"ok": True, "count": done, "journal": entry["id"]}


# ------------------------------------------------------------------ move to
def mods_folders(settings: dict, depth: int = 3) -> list[str]:
    mods = config.mods_dir(settings)
    out = []
    if not mods.exists():
        return out
    for p in sorted(mods.rglob("*")):
        if p.is_dir():
            rel = p.relative_to(mods)
            if len(rel.parts) <= depth:
                out.append(str(rel).replace("\\", "/"))
    return out


def move_to(rels: list[str], folder: str, settings: dict) -> dict:
    """Move chosen mods into a folder inside Mods. Script mods can only go one folder deep,
    so they're refused anywhere deeper."""
    guard(settings)
    mods = config.mods_dir(settings)
    parts = [p for p in folder.replace("\\", "/").split("/") if p and p not in (".", "..")]
    target = mods.joinpath(*parts) if parts else mods
    ops: list = []
    refused = []
    for rel in rels:
        p = mods / rel
        try:
            p.resolve().relative_to(mods.resolve())
        except ValueError:
            continue
        if not p.is_file():
            continue
        if classify.file_kind(p.name) == "script" and len(parts) > 1:
            refused.append(rel)
            continue
        if p.parent == target:
            continue
        _move(p, target / p.name, ops)
    _carry_state(ops, settings)
    entry = _record(f"Moved {len(ops)} file{'s' if len(ops) != 1 else ''} to {'/'.join(parts) or 'Mods'}", ops)
    return {"ok": True, "moved": len(ops), "refused": refused, "journal": entry["id"]}


# ------------------------------------------------------------ pause / resume
def _group_for(rel: str, settings: dict) -> list[Path]:
    """Files that belong with this one, so pausing a script also pauses its packages."""
    mods = config.mods_dir(settings)
    p = mods / rel
    if not p.exists():
        return []
    st = config.load_state()
    for files in st["groups"].values():
        if rel in files:
            return [mods / f for f in files if (mods / f).exists()]
    if classify.file_kind(p.name) != "script":
        return [p]
    depth = len(Path(rel).parts) - 1
    if depth == 1 and p.parent != config.script_folder(settings):
        return [c for c in p.parent.rglob("*") if c.is_file()]
    norm = classify.normalized_stem(p.name)
    return [c for c in p.parent.iterdir() if c.is_file() and
            classify.normalized_stem(c.name) == norm]


def pause(rels: list[str], settings: dict, area: str = "paused") -> dict:
    """Switch mods off by moving them out of Mods (to Paused Mods or Quarantine)."""
    guard(settings)
    mods = config.mods_dir(settings)
    dest = config.holding_dir(area)
    ops: list = []
    seen = set()
    for rel in rels:
        for f in _group_for(rel, settings):
            if f in seen:
                continue
            seen.add(f)
            _move(f, dest / f.relative_to(mods), ops)
    _record("Quarantined mods" if area == "quarantine" else "Paused mods", ops)
    return {"ok": True, "count": len(ops)}


def remove(rels: list[str], settings: dict, with_group: bool = True) -> dict:
    """Delete mods by moving them to Set Aside. Undo from History puts them back.

    with_group: also take the files that belong with a script mod (from Collection).
    Off for Checkup, where only the exact flagged file should go.
    """
    guard(settings)
    mods = config.mods_dir(settings)
    dest = config.set_aside_dir() / f"Deleted {time.strftime('%Y-%m-%d %H.%M.%S')}"
    ops: list = []
    seen: set = set()
    for rel in rels:
        p = mods / rel
        try:
            p.resolve().relative_to(mods.resolve())
        except (ValueError, OSError):
            continue
        files = _group_for(rel, settings) if with_group else ([p] if p.exists() else [])
        for f in files:
            if f in seen or not f.is_file():
                continue
            seen.add(f)
            _move(f, dest / f.relative_to(mods), ops)
    n = len(ops)
    entry = _record(f"Deleted {n} file{'s' if n != 1 else ''} (in Set Aside)", ops)
    return {"ok": True, "count": n, "journal": entry["id"]}


def pause_all_scripts(settings: dict) -> dict:
    mods = config.mods_dir(settings)
    rels = [str(p.relative_to(mods)) for p in mods.rglob("*.ts4script")] if mods.exists() else []
    return pause(rels, settings)


def list_paused(area: str = "paused") -> list[dict]:
    root = config.holding_dir(area)
    out = []
    for p in root.rglob("*"):
        if p.is_file():
            out.append({"id": str(p.relative_to(root)).replace("\\", "/"), "name": p.name,
                        "kind": classify.file_kind(p.name), "size": p.stat().st_size})
    return sorted(out, key=lambda x: x["id"].lower())


def resume(rels: list[str], settings: dict, area: str = "paused") -> dict:
    guard(settings)
    mods = config.mods_dir(settings)
    root = config.holding_dir(area)
    ops: list = []
    for rel in rels:
        p = root / rel
        if p.exists() and p.is_file():
            _move(p, mods / rel, ops)
    for d in sorted((d for d in root.rglob("*") if d.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    _record("Brought mods back from Quarantine" if area == "quarantine" else "Turned mods back on", ops)
    return {"ok": True, "count": len(ops)}


# --------------------------------------------------------------------- undo
def history() -> list[dict]:
    return [{"id": e["id"], "time": e["time"], "title": e["title"], "count": len(e["ops"]),
             "undone": e.get("undone", False)} for e in reversed(config.load_journal())]


def undo(entry_id: str, settings: dict | None = None) -> dict:
    if settings:
        guard(settings)
    j = config.load_journal()
    entry = next((e for e in j if e["id"] == entry_id), None)
    if not entry or entry.get("undone"):
        return {"ok": False, "error": "Nothing to undo"}
    aside = config.set_aside_dir() / f"Undone {_stamp()}"
    problems = []
    back_ops = []
    for op in reversed(entry["ops"]):
        try:
            if op["op"] == "move":
                dst, src = Path(op["dst"]), Path(op["src"])
                if dst.exists() and not src.exists():
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                    back_ops.append({"op": "move", "src": str(dst), "dst": str(src)})
                else:
                    problems.append(f"Could not restore {src.name}")
            elif op["op"] == "extract":
                dst = Path(op["dst"])
                if dst.exists():
                    target = _unique(aside / dst.name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(target))
            elif op["op"] == "rmdir":
                Path(op["dst"]).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            problems.append(str(exc))
    if settings:
        _carry_state(back_ops, settings)
    entry["undone"] = True
    config.save_journal(j)
    return {"ok": not problems, "problems": problems}
