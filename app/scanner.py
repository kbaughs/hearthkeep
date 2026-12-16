"""Scan the Mods folder, look for problems and work out dependencies."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import classify, config, dbpf, matching, packs as packs_mod, sorting


def read_game_version(sims_dir: Path) -> tuple[str, float]:
    p = sims_dir / "GameVersion.txt"
    if not p.exists():
        return "", 0.0
    try:
        raw = p.read_bytes()
    except OSError:
        return "", 0.0
    m = re.search(rb"\d+\.\d+\.\d+(?:\.\d+)?", raw)
    return (m.group(0).decode() if m else ""), p.stat().st_mtime


def update_patch_state(state: dict, sims_dir: Path) -> dict:
    version, mtime = read_game_version(sims_dir)
    if version and version != state.get("game_version"):
        if state.get("game_version"):
            state["previous_version"] = state["game_version"]
            state["patch_seen_at"] = mtime or time.time()
        state["game_version"] = version
        config.save_state(state)
    return {
        "version": state.get("game_version", ""),
        "previous": state.get("previous_version", ""),
        "patched_at": state.get("patch_seen_at", 0),
    }


def _sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_cache() -> dict:
    p = config.data_dir() / "scan_cache.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict) -> None:
    p = config.data_dir() / "scan_cache.json"
    p.write_text(json.dumps(cache), encoding="utf-8")


def analyse_file(path: Path, kind: str, reg: dict) -> dict:
    out = {"category": "", "sub": "", "creator": "", "needs": [], "provides": [],
           "suspicious": [], "error": ""}
    lib = classify.library_by_filename(path.name, reg)
    if lib:
        out["provides"].append(lib)
    if kind == "package":
        info = dbpf.inspect_package(str(path), classify.marker_words(reg))
        out["category"], out["sub"] = sorting.classify(info, path.name)
        out["creator"] = sorting.creator(path.name, info)
        out["needs"] = [x for x in classify.libraries_from_markers(info.markers, reg)
                        if x not in out["provides"]]
        out["error"] = info.error
    elif kind == "script":
        res = classify.inspect_script(str(path), reg)
        out["provides"] = sorted(set(out["provides"]) | set(res["provides"]))
        out["needs"] = [x for x in res["needs"] if x not in out["provides"]]
        out["suspicious"] = res["suspicious"]
        out["error"] = res["error"]
    return out


def scan(settings: dict, state: dict) -> dict:
    mods = config.mods_dir(settings)
    sims = config.sims_dir(settings)
    reg = classify.registry(settings.get("registry_url", ""))
    patch = update_patch_state(state, sims)
    result = {
        "mods_dir": str(mods),
        "exists": mods.exists(),
        "files": [],
        "issues": [],
        "libraries": [],
        "stats": {},
        "patch": patch,
        "links": reg.get("links", {}),
        "scanned_at": time.time(),
        "packs": {"known": False, "owned": [], "game_dir": ""},
    }
    if not mods.exists():
        result["issues"].append({
            "id": "no_mods_folder", "severity": "high",
            "title": "Mods folder not found",
            "detail": f"Looked in {mods}. Start The Sims 4 once and quit to create it, "
                      "or set the right location in Settings.",
            "files": [], "fix": None})
        return result

    cache = _load_cache()
    new_cache = {}
    files = []
    empty_dirs = []
    nested_mods = []
    max_pkg_depth = int(settings.get("max_package_depth", 5))

    for root, dirs, names in os.walk(mods):
        rootp = Path(root)
        rel_root = rootp.relative_to(mods)
        depth = 0 if str(rel_root) == "." else len(rel_root.parts)
        if depth and rootp.name.lower() == "mods":
            nested_mods.append(str(rel_root))
        if depth and not names and not dirs:
            empty_dirs.append(str(rel_root))
        for n in names:
            p = rootp / n
            try:
                st = p.stat()
            except OSError:
                continue
            rel = str(p.relative_to(mods)).replace("\\", "/")
            kind = classify.file_kind(n)
            key = f"v4|{rel}|{st.st_size}|{int(st.st_mtime)}"
            if key in cache:
                info = cache[key]
            else:
                info = analyse_file(p, kind, reg) if kind in ("package", "script") else \
                    {"category": "", "sub": "", "creator": "", "needs": [], "provides": [],
                     "suspicious": [], "error": ""}
            new_cache[key] = info
            user = state["mods"].get(rel, {})
            files.append({
                "id": rel,
                "name": n,
                "folder": rel_root.parts[0] if depth else "",
                "path": str(p),
                "depth": depth,
                "kind": kind,
                "size": st.st_size,
                "mtime": st.st_mtime,
                # When it arrived: creation time on Windows survives moves within the drive,
                # so re-sorting doesn't make old mods look new.
                "added": getattr(st, "st_birthtime", None) or (st.st_ctime if os.name == "nt" else
                                                               min(st.st_ctime, st.st_mtime)),
                "norm": classify.normalized_stem(n),
                **info,
                "creator": info.get("creator") or classify.guess_creator(n),
                "status": user.get("status", "unknown"),
                "url": user.get("url", ""),
                "notes": user.get("notes", ""),
                "update_note": user.get("update_note", ""),
                "tags": user.get("tags", []),
                "needs_packs": user.get("needs_packs", []),
                "needs_mods": user.get("needs_mods", []),
                "picture": user.get("picture", ""),
                "keep": bool(user.get("keep")),
            })
    _save_cache(new_cache)

    # ---- automatic tags, and what each mod needs ------------------------
    auto = {"cas": "CAS", "buildbuy": "Build/Buy", "gameplay": "Gameplay", "poses": "Poses",
            "overrides": "Overrides"}
    for f in files:
        f["auto_tags"] = (["Script"] if f["kind"] == "script" else
                          [auto[f["category"]]] if f["category"] in auto else [])
    owned = packs_mod.owned(settings)
    result["packs"] = {"known": owned["known"], "owned": owned["owned"],
                       "game_dir": owned["game_dir"]}
    lib_names = {lib["name"].lower(): lib["id"] for lib in reg["libraries"]}
    present_names = {f["name"].lower() for f in files} | {f["norm"] for f in files}
    present_libs = {lid for f in files for lid in f["provides"]}
    for f in files:
        f["unmet_packs"] = [c for c in f["needs_packs"]
                            if owned["known"] and c not in owned["owned"]]
        unmet = []
        for name in f["needs_mods"]:
            low = name.lower().strip()
            if low in lib_names:
                if lib_names[low] not in present_libs:
                    unmet.append(name)
                continue
            key = classify.normalized_stem(low + ".package")
            if not any(low in n or key in n for n in present_names):
                unmet.append(name)
        f["unmet_mods"] = unmet

    # ---- patch awareness -------------------------------------------------
    patched_at = patch.get("patched_at") or 0
    for f in files:
        f["patch_check"] = bool(
            patched_at and f["kind"] == "script" and f["mtime"] < patched_at
            and f["status"] not in ("working", "updated") and not f["keep"])

    issues = []

    def add(iid, sev, title, detail, flist, fix=None):
        if flist or iid in ("no_resource_cfg", "onedrive", "no_modguard"):
            issues.append({"id": iid, "severity": sev, "title": title, "detail": detail,
                           "files": flist, "fix": fix})

    add("script_too_deep", "high", "Script mods are too deep",
        "Script files (.ts4script) only load when they sit in Mods or one folder below it. "
        "The fix moves each one, with the files beside it, into your Script Mods folder.",
        [f["id"] for f in files if f["kind"] == "script" and f["depth"] > 1], "lift_scripts")
    add("package_too_deep", "medium", "Packages nested too deep",
        f"The game reads .package files up to {max_pkg_depth} folders deep by default.",
        [f["id"] for f in files if f["kind"] == "package" and f["depth"] > max_pkg_depth],
        "lift_packages")
    add("danger", "high", "Possibly unsafe files in Mods",
        "Programs and shortcuts never belong in Mods. Hearthkeep can set them aside. "
        "Run a virus scan if you did not expect these.",
        [f["id"] for f in files if f["kind"] == "danger"], "set_aside")
    add("suspicious_scripts", "high", "Script mods with unusual contents",
        "These scripts contain programs or code that downloads and runs things. "
        "That is a common malware pattern.",
        [f["id"] for f in files if f["suspicious"]], "set_aside")
    add("archives", "medium", "Zipped files inside Mods",
        "The game cannot read .zip/.rar/.7z files. Unzip them (Hearthkeep can send them "
        "to Arrivals) or set them aside.",
        [f["id"] for f in files if f["kind"] == "archive"], "to_inbox")
    add("tray_in_mods", "medium", "Tray files in Mods",
        "Lots, rooms and Sims (.trayitem, .blueprint, ...) belong in the Tray folder.",
        [f["id"] for f in files if f["kind"] == "tray"], "to_tray")
    add("junk", "low", "Extra files the game ignores",
        "Readmes, images and notes do no harm but clutter the folder.",
        [f["id"] for f in files if f["kind"] == "junk"], "set_aside")
    add("nested_mods", "medium", "A folder named \"Mods\" inside Mods",
        "This is a common install mistake and can stop files loading.", nested_mods, None)
    add("unmet_needs", "medium", "Mods missing a pack or another mod",
        "You noted that these need a pack you don't have or a mod that isn't installed.",
        [f["id"] for f in files if f["unmet_packs"] or f["unmet_mods"]], None)
    add("empty_dirs", "low", "Empty folders", "Safe to remove.", empty_dirs, "remove_empty")
    add("broken_files", "high", "Damaged or unreadable mod files",
        "These could not be opened. Re-download them.",
        [f["id"] for f in files if f.get("error") and f["kind"] in ("package", "script")],
        "set_aside")

    # duplicates: same size first, then hash
    by_size: dict[int, list] = {}
    for f in files:
        if f["kind"] in ("package", "script"):
            by_size.setdefault(f["size"], []).append(f)
    dupes = []
    for group in by_size.values():
        if len(group) < 2:
            continue
        by_hash: dict[str, list] = {}
        for f in group:
            try:
                by_hash.setdefault(_sha1(Path(f["path"])), []).append(f)
            except OSError:
                continue
        for same in by_hash.values():
            if len(same) > 1:
                same.sort(key=lambda x: x["mtime"])
                dupes += [x["id"] for x in same[:-1]]
    add("duplicates", "medium", "Exact duplicate files",
        "The same file is installed more than once. Tidy Up finds every kind of duplicate "
        "and sets aside the older copies.",
        dupes, "goto_tidy")

    # older versions of the same mod
    by_norm: dict[tuple, list] = {}
    for f in files:
        if f["kind"] in ("package", "script") and f["id"] not in dupes:
            by_norm.setdefault((f["kind"], f["norm"]), []).append(f)
    old = []
    for group in by_norm.values():
        names = {g["name"].lower() for g in group}
        if len(group) < 2 or len(names) < 2:
            continue
        # Only files with the same contents count; "V1" and "V2" are often two designs.
        clusters: list[list] = []
        for f in group:
            for c in clusters:
                if matching.same_mod(f["kind"], c[0]["path"], f["path"]):
                    c.append(f)
                    break
            else:
                clusters.append([f])
        for c in clusters:
            if len(c) > 1:
                c.sort(key=lambda x: x["mtime"])
                old += [x["id"] for x in c[:-1]]
    add("old_versions", "medium", "Older versions next to newer ones",
        "Two versions of the same mod often cause errors. Hearthkeep keeps the newest. "
        "Review them in Tidy Up, since some names only look alike.", old, "goto_tidy")

    if not (mods / "Resource.cfg").exists():
        add("no_resource_cfg", "low", "Resource.cfg is missing",
            "The game creates it on launch. If subfolders do not load, start the game once.",
            [], None)
    if "onedrive" in str(mods).lower():
        add("onedrive", "medium", "Mods folder is inside OneDrive",
            "OneDrive syncing is known to cause trouble with Sims 4 mods. Consider pausing "
            "sync for this folder or moving Documents out of OneDrive.", [], None)

    # ---- libraries / dependencies ----------------------------------------
    installed: dict[str, list] = {}
    needed: dict[str, list] = {}
    for f in files:
        for lib in f["provides"]:
            installed.setdefault(lib, []).append(f["id"])
        for lib in f["needs"]:
            needed.setdefault(lib, []).append(f["id"])
    libs = []
    for lib in reg["libraries"]:
        lid = lib["id"]
        inst_files = installed.get(lid, [])
        newest = max((x["mtime"] for x in files if x["id"] in inst_files), default=0)
        libs.append({
            **lib,
            "installed": bool(inst_files),
            "installed_files": inst_files,
            "installed_date": newest,
            "needed_by": needed.get(lid, []),
            "outdated_after_patch": bool(patched_at and inst_files and newest < patched_at),
            # Waiting for a download expires after a day, in case it never came.
            "waiting_since": (lambda t: t if t and time.time() - t < 86400 else None)(
                state.get("awaiting_helpers", {}).get(lid)),
            "updated_at": state.get("helper_updates", {}).get(lid),
        })
        if needed.get(lid) and not inst_files:
            issues.append({
                "id": f"missing_{lid}", "severity": "high",
                "title": f"{lib['name']} is missing",
                "detail": f"{len(needed[lid])} of your mods look like they need {lib['name']}. "
                          f"Get it from the official source.",
                "files": needed[lid], "fix": None, "link": lib["url"]})
    if not installed.get("modguard") and any(f["kind"] == "script" for f in files):
        issues.append({
            "id": "no_modguard", "severity": "low", "title": "ModGuard is not installed",
            "detail": "You use script mods. ModGuard by TwistedMexi blocks common malware "
                      "tricks in them.", "files": [], "fix": None,
            "link": next(l["url"] for l in reg["libraries"] if l["id"] == "modguard")})

    # ---- more than one Sims 4 folder on this PC ---------------------------
    try:
        from . import recovery
        cands = recovery.sims_candidates(settings)
    except Exception:  # noqa: BLE001
        cands = []
    result["sims_folders"] = cands
    cur = next((c for c in cands if c["current"]), None)
    used = [c for c in cands if not c["current"] and c["looks_used"]]
    if cur and not cur["looks_used"] and used:
        best = max(used, key=lambda c: c["last_played"])
        issues.append({
            "id": "wrong_sims_folder", "severity": "high",
            "title": "Hearthkeep may be using the wrong Sims 4 folder",
            "detail": f"The folder Hearthkeep uses has no saves, but {best['path']} has "
                      f"{best['saves']} saves, so that's likely the one the game reads. "
                      "Mods placed in the wrong folder never show up in game.",
            "files": [], "fix": "use_folder", "path": best["path"]})
    on_wrong_folder = bool(cur and not cur["looks_used"] and used)
    for c in cands:
        # While Hearthkeep is on the wrong folder, never offer to pull mods out of the
        # folder the game actually uses; switching folders comes first.
        if on_wrong_folder and c["looks_used"]:
            continue
        if not c["current"] and c["mods"]:
            issues.append({
                "id": "other_mods_folder", "severity": "medium" if not c["looks_used"] else "high",
                "title": "Mods in another Sims 4 folder",
                "detail": f"{c['mods']} mods are in {c['mods_path']}. The game only reads one "
                          "Mods folder, so these may be missing in game. Hearthkeep can bring "
                          "them over into your current Mods folder.",
                "files": [], "fix": "import_folder", "path": c["mods_path"]})

    # ---- things the player marked safe -----------------------------------
    kept = state.get("kept", {})
    kept_mods = {f["id"] for f in files if f["keep"]}
    hidden_checks = set(settings.get("kept_checks") or [])
    shown, hidden = [], []
    for i in issues:
        if i["id"] in hidden_checks:
            hidden.append({"id": i["id"], "title": i["title"]})
            continue
        if i["files"]:
            before = len(i["files"])
            i["files"] = [x for x in i["files"]
                          if x not in kept.get(i["id"], []) and x not in kept_mods]
            i["kept_count"] = before - len(i["files"])
            if not i["files"]:
                continue
        shown.append(i)
    issues = shown
    result["hidden_checks"] = hidden
    result["kept_total"] = sum(len(v) for v in kept.values()) + len(kept_mods)

    sev_rank = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: sev_rank[i["severity"]])

    result["files"] = sorted(files, key=lambda f: f["id"].lower())
    result["issues"] = issues
    result["libraries"] = libs
    result["stats"] = {
        "packages": sum(1 for f in files if f["kind"] == "package"),
        "scripts": sum(1 for f in files if f["kind"] == "script"),
        "total_size": sum(f["size"] for f in files),
        "issues": sum(1 for i in issues if i["severity"] != "low"),
        "patch_checks": sum(1 for f in files if f["patch_check"]),
        "paused": sum(1 for _ in config.paused_dir().rglob("*") if _.is_file()),
        "loose": sum(1 for f in files if f["depth"] == 0 and f["kind"] in ("package", "script")),
        "user_folders": len({f["folder"] for f in files if f["folder"]}),
    }
    return result
