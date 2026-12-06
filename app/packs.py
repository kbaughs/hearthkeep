"""Which Sims 4 packs are installed.

Every pack lives in its own folder (EP01, GP05, SP12 ...) inside the game's install
folder. Hearthkeep looks for those folders. If it can't find the game, you can tick
your packs by hand in Settings.
"""
from __future__ import annotations

import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

CODE_RE = re.compile(r"^(EP|GP|SP|FP)\d{2}$")
KIND = {"EP": "Expansion Pack", "GP": "Game Pack", "SP": "Stuff Pack or Kit", "FP": "Free Pack"}


@lru_cache(maxsize=1)
def names() -> dict:
    p = Path(__file__).with_name("packs.json")
    return json.loads(p.read_text(encoding="utf-8"))["packs"]


def label(code: str) -> str:
    return names().get(code, f"{KIND.get(code[:2], 'Pack')} {code}")


def _registry_dir() -> Path | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Maxis\The Sims 4",
                                    0, winreg.KEY_READ | view) as k:
                    val, _ = winreg.QueryValueEx(k, "Install Dir")
                    if val:
                        return Path(val)
            except OSError:
                continue
    except ImportError:
        pass
    return None


def find_game_dir(settings: dict) -> Path | None:
    if settings.get("game_dir"):
        p = Path(settings["game_dir"])
        return p if p.exists() else None
    cands = []
    reg = _registry_dir()
    if reg:
        cands.append(reg)
    pf = [os.environ.get("PROGRAMFILES", r"C:\Program Files"),
          os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")]
    for base in pf:
        cands += [Path(base) / "EA Games" / "The Sims 4",
                  Path(base) / "Origin Games" / "The Sims 4",
                  Path(base) / "Steam" / "steamapps" / "common" / "The Sims 4",
                  Path(base) / "Epic Games" / "TheSims4"]
    cands.append(Path("/Applications/The Sims 4 Packs"))
    for c in cands:
        if c.exists() and (any(CODE_RE.match(x.name) for x in c.iterdir() if x.is_dir())
                           or (c / "Game").exists()):
            return c
    return None


def detect(game_dir: Path | None) -> list[str]:
    if not game_dir or not game_dir.exists():
        return []
    codes = []
    for d in game_dir.iterdir():
        if d.is_dir() and CODE_RE.match(d.name):
            try:
                if any(d.iterdir()):
                    codes.append(d.name)
            except OSError:
                continue
    return sorted(codes)


def owned(settings: dict) -> dict:
    game = find_game_dir(settings)
    found = detect(game)
    mode = settings.get("packs_mode", "auto")
    chosen = found if mode == "auto" else list(settings.get("owned_packs") or [])
    every = sorted(set(names()) | set(found) | set(chosen), key=lambda c: (c[:2], c))
    return {
        "game_dir": str(game) if game else "",
        "detected": found,
        "mode": mode,
        "owned": chosen,
        # In auto mode with no game folder found we don't know what's owned, so no warnings.
        "known": bool(found) or mode == "manual",
        "all": [{"code": c, "name": label(c), "kind": KIND.get(c[:2], "Pack"),
                 "owned": c in chosen} for c in every],
    }
