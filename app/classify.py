"""Decide what a file is and where it belongs."""
from __future__ import annotations

import json
import re
import urllib.request
import zipfile
from functools import lru_cache
from pathlib import Path

from . import dbpf

PACKAGE_EXT = ".package"
SCRIPT_EXT = ".ts4script"
TRAY_EXTS = {".trayitem", ".blueprint", ".bpi", ".hhi", ".sgi", ".householdbinary",
             ".room", ".rmi"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z"}
DANGER_EXTS = {".exe", ".bat", ".cmd", ".scr", ".msi", ".ps1", ".vbs", ".js", ".lnk",
               ".url", ".dll", ".jar", ".com", ".pif"}
JUNK_EXTS = {".txt", ".md", ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".html",
             ".htm", ".rtf", ".doc", ".docx", ".py", ".pyc"}
# A few well-known mods ship a .dll that must sit beside their .ts4script. Every other
# .dll stays blocked. Matched by exact file name only.
TRUSTED_DLLS = {"tyjokr_colorsliders.dll"}
# Settings and log files some script mods keep next to their .ts4script (MCCC, Core Library).
COMPANION_EXTS = {".cfg", ".ini", ".json", ".log", ".xml", ".dat"}

CATEGORY_KEYWORDS = {
    "poses": ["pose", "animation", "anim_"],
    "overrides": ["default", "override", "replacement", "_dr_", "loading screen",
                  "loadingscreen", "main menu", "mainmenu"],
    "cas": ["hair", "dress", "top", "bottom", "shoes", "makeup", "lipstick", "eyeliner",
            "blush", "skin", "nails", "earrings", "necklace", "outfit", "cas"],
    "buildbuy": ["sofa", "chair", "table", "bed", "lamp", "decor", "kitchen", "bathroom",
                 "rug", "plant", "window", "door", "wall", "floor", "clutter", "bb_"],
}

VERSION_RE = re.compile(r"(?i)(?:[ _\-\.]?v(?:er(?:sion)?)?\s*\d+(?:[\._]\d+)*[a-z]?|[ _\-]\d+(?:\.\d+){1,3}|[ _\-]\(\d+\)|[ _\-]\d{4}[\-_\.]?\d{2}[\-_\.]?\d{2})")


@lru_cache(maxsize=1)
def _bundled_registry() -> dict:
    p = Path(__file__).with_name("registry.json")
    return json.loads(p.read_text(encoding="utf-8"))


_remote_cache: dict = {}


def registry(remote_url: str = "") -> dict:
    """Bundled registry, optionally replaced by a hosted copy."""
    if remote_url:
        if remote_url in _remote_cache:
            return _remote_cache[remote_url]
        try:
            req = urllib.request.Request(remote_url, headers={"User-Agent": "Hearthkeep"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read().decode("utf-8"))
            if "libraries" in data:
                _remote_cache[remote_url] = data
                return data
        except Exception:  # noqa: BLE001
            pass
    return _bundled_registry()


def marker_words(reg: dict) -> list[bytes]:
    words = set()
    for lib in reg["libraries"]:
        for m in lib.get("markers", []):
            words.add(m.lower().encode())
    return sorted(words)


def ext_of(name: str) -> str:
    return Path(name).suffix.lower()


def file_kind(name: str) -> str:
    e = ext_of(name)
    if e == PACKAGE_EXT:
        return "package"
    if e == SCRIPT_EXT:
        return "script"
    if e in TRAY_EXTS:
        return "tray"
    if e in ARCHIVE_EXTS:
        return "archive"
    if e == ".dll" and name.lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1] in TRUSTED_DLLS:
        return "companion"
    if e in DANGER_EXTS:
        return "danger"
    if name.lower() == "resource.cfg":
        return "config"
    if e in COMPANION_EXTS:
        return "companion"
    return "junk"


def normalized_stem(name: str) -> str:
    """'LittleMsSam_Mod_v1.3.package' -> 'littlemssam_mod' so versions match."""
    stem = Path(name).stem
    stem = re.sub(r"\.ts4script$|\.package$", "", stem, flags=re.I)
    prev = None
    while prev != stem:
        prev = stem
        stem = VERSION_RE.sub("", stem)
    stem = re.sub(r"[\s\-\.]+", "_", stem).strip("_ ").lower()
    return stem or Path(name).stem.lower()


def guess_creator(name: str) -> str:
    stem = Path(name).stem
    m = re.match(r"^\[([^\]]{2,40})\]", stem)
    if m:
        return m.group(1).strip()
    m = re.match(r"^([A-Za-z0-9]{3,30})[_\-]", stem)
    if m and not m.group(1).isdigit():
        return m.group(1)
    return ""


def clean_title(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"\.ts4script$", "", stem, flags=re.I)
    stem = re.sub(r"[_]+", " ", stem)
    stem = re.sub(r"\s{2,}", " ", stem).strip(" -")
    stem = re.sub(r'[<>:"/\\|?*]', "", stem)
    return stem[:60] or "Mod"


def category_from_info(info: dbpf.PackageInfo, name: str) -> str:
    from . import sorting
    return sorting.classify(info, name)[0]


def inspect_script(path_or_bytes, reg: dict) -> dict:
    """Look inside a .ts4script (it is a zip of compiled Python)."""
    out = {"ok": True, "error": "", "provides": [], "needs": [], "suspicious": []}
    try:
        zf = zipfile.ZipFile(path_or_bytes)
    except Exception as exc:  # noqa: BLE001
        out["ok"] = False
        out["error"] = f"Not a valid script archive: {exc}"
        return out
    with zf:
        names = [n.lower() for n in zf.namelist()]
        for lib in reg["libraries"]:
            for sp in lib["presence"].get("script_paths", []):
                if any(n.startswith(sp) or ("/" + sp) in n for n in names):
                    out["provides"].append(lib["id"])
        for n in names:
            if ext_of(n) in DANGER_EXTS:
                out["suspicious"].append(n)
        words = marker_words(reg)
        found = set()
        budget = 8 * 1024 * 1024
        for info in zf.infolist():
            if budget <= 0 or info.file_size > 2 * 1024 * 1024:
                continue
            try:
                blob = zf.read(info).lower()
            except Exception:  # noqa: BLE001
                continue
            budget -= len(blob)
            if b"subprocess" in blob and b"urlopen" in blob:
                out["suspicious"].append(f"{info.filename}: downloads and runs programs")
            for w in words:
                if w in blob:
                    found.add(w.decode())
        for lib in reg["libraries"]:
            if lib["id"] in out["provides"]:
                continue
            if any(m in found for m in lib.get("markers", [])):
                out["needs"].append(lib["id"])
    return out


def libraries_from_markers(markers, reg: dict) -> list[str]:
    ids = []
    for lib in reg["libraries"]:
        if any(m in markers for m in lib.get("markers", [])):
            ids.append(lib["id"])
    return ids


def library_by_filename(name: str, reg: dict) -> str | None:
    low = name.lower().replace(" ", "").replace("-", "_")
    for lib in reg["libraries"]:
        for frag in lib["presence"].get("filename", []):
            if frag.replace("-", "_") in low:
                return lib["id"]
    return None
