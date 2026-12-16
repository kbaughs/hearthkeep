"""Settings, saved state and folder locations.

Everything Hearthkeep saves lives in a normal, visible folder:
    Documents/Hearthkeep/
        settings.json          your choices
        state.json             mod notes, tags, flags, statuses, watched links
        journal.json           every move Hearthkeep made (for Undo)
        Set Aside/             files Hearthkeep took out of Mods (never deleted)
        Paused Mods/           mods you switched off
        Processed Downloads/   archives that were already unpacked
        Removed Mods/          everything from "Remove all mods"
        Backups/               zip backups
        Pictures/              pictures you added to your CC
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

APP_NAME = "Hearthkeep"
APP_VERSION = "0.5.0"

_lock = threading.Lock()


def documents_dir() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        # Windows may redirect Documents (often into OneDrive).
        try:
            import ctypes.wintypes
            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # CSIDL_PERSONAL
            if buf.value:
                return Path(buf.value)
        except Exception:  # noqa: BLE001
            pass
    for cand in (home / "Documents", home / "OneDrive" / "Documents"):
        if cand.exists():
            return cand
    return home / "Documents"


def default_sims_dir() -> Path:
    return documents_dir() / "Electronic Arts" / "The Sims 4"


def data_dir() -> Path:
    override = os.environ.get("HEARTHKEEP_HOME")
    d = Path(override) if override else documents_dir() / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


DEFAULT_SETTINGS = {
    # folders
    "sims_dir": "",              # blank = auto
    "game_dir": "",              # where the game is installed (for packs); blank = auto
    "inbox_dirs": [],            # folders to watch for downloads; empty = Downloads
    # sorting
    "auto_sort": False,
    "script_folder": "Script Mods",
    "use_creator_subfolders": True,
    "category_folders": {
        "cas": "CAS",
        "buildbuy": "Build Buy",
        "gameplay": "Gameplay",
        "poses": "Poses & Animations",
        "overrides": "Overrides & Defaults",
        "other": "Unsorted",
    },
    "max_package_depth": 5,
    "cas_subfolders": True,      # CAS/Hair, CAS/Clothing ... instead of one CAS folder
    "cas_subfolder_names": {},   # rename them (blank = defaults)
    "sort_rules": [],            # [{"match": "creator"|"name", "text": "...", "folder": "CAS/Accessories"}]
    # packs
    "packs_mode": "auto",        # auto = read the game folder, manual = owned_packs
    "owned_packs": [],
    # updates
    "check_updates_on_open": False,
    "registry_url": "",
    "curseforge_api_key": "",
    # look and feel
    "theme": "system",           # light, dark, system
    "text_size": "normal",       # normal, large
    "reduce_motion": False,
    "start_page": "home",
    "show_shelf": True,
    # safety
    "guard_game_running": True,
    "first_run_done": False,
    "kept_checks": [],           # Checkup checks the player hid
    "check_app_updates": True,
    "backup_dir": "",            # quick backups; empty = C:\\Users\\<you>\\Hearthkeep Backups
    "backup_include": [],        # also copy "saves" and/or "tray" with Mods
}


def _read(name: str, default):
    p = data_dir() / name
    if not p.exists():
        return json.loads(json.dumps(default))
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return json.loads(json.dumps(default))


def _write(name: str, value) -> None:
    p = data_dir() / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    tmp.replace(p)


def load_settings() -> dict:
    with _lock:
        s = _read("settings.json", DEFAULT_SETTINGS)
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    # carry over v0.1 settings
    if s.get("inbox_dir") and not s.get("inbox_dirs"):
        s["inbox_dirs"] = [s["inbox_dir"]]
    merged.update({k: v for k, v in s.items() if k in DEFAULT_SETTINGS and k != "category_folders"})
    if isinstance(s.get("category_folders"), dict):
        merged["category_folders"].update(s["category_folders"])
    return merged


def save_settings(s: dict) -> dict:
    current = load_settings()
    for k, v in s.items():
        if k in DEFAULT_SETTINGS:
            current[k] = v
    with _lock:
        _write("settings.json", current)
    return current


def load_state() -> dict:
    with _lock:
        st = _read("state.json", {})
    st.setdefault("mods", {})           # rel path -> {status, url, notes, tags, needs_packs, ...}
    st.setdefault("groups", {})         # install title -> [rel paths placed together]
    st.setdefault("game_version", "")
    st.setdefault("patch_seen_at", 0)
    st.setdefault("previous_version", "")
    return st


def save_state(st: dict) -> None:
    with _lock:
        _write("state.json", st)


def load_journal() -> list:
    with _lock:
        return _read("journal.json", [])


def save_journal(j: list) -> None:
    with _lock:
        _write("journal.json", j[-200:])


def sims_dir(settings: dict) -> Path:
    return Path(settings["sims_dir"]) if settings.get("sims_dir") else default_sims_dir()


def mods_dir(settings: dict) -> Path:
    return sims_dir(settings) / "Mods"


def tray_dir(settings: dict) -> Path:
    return sims_dir(settings) / "Tray"


def saves_dir(settings: dict) -> Path:
    return sims_dir(settings) / "saves"


def script_folder(settings: dict) -> Path:
    name = (settings.get("script_folder") or "Script Mods").strip() or "Script Mods"
    return mods_dir(settings) / name


def inbox_dirs(settings: dict) -> list[Path]:
    dirs = [Path(d) for d in settings.get("inbox_dirs") or [] if str(d).strip()]
    return dirs or [Path.home() / "Downloads"]


def _sub(name: str) -> Path:
    d = data_dir() / name
    d.mkdir(exist_ok=True)
    return d


def set_aside_dir() -> Path:
    return _sub("Set Aside")


def paused_dir() -> Path:
    return _sub("Paused Mods")


def quarantine_dir() -> Path:
    return _sub("Quarantine")


def holding_dir(area: str) -> Path:
    """Where mods go when they're switched off: 'paused' or 'quarantine'."""
    return quarantine_dir() if area == "quarantine" else paused_dir()


def processed_dir() -> Path:
    return _sub("Processed Downloads")


def removed_dir() -> Path:
    return _sub("Removed Mods")


def backups_dir() -> Path:
    return _sub("Backups")


def pictures_dir() -> Path:
    return _sub("Pictures")
