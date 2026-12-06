"""Is this file a new version of that one, or a different mod with a similar name?

Names alone can't tell: creators often call different designs "V1", "V2", "V3"
(Vista Earrings V1 and V2 are two different earrings). So Hearthkeep looks inside:

  * Packages: a new version of CC keeps the same CAS part or object IDs. A new version
    of a tuning mod keeps most of the same tuning IDs. Different designs don't.
  * Script mods: a new version keeps the same Python module names inside the .ts4script.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from . import dbpf

TUNING_OVERLAP = 0.5   # share of resources two tuning mods must have in common


def _bytes_or_path(x):
    return x if isinstance(x, (bytes, bytearray)) else str(x)


def package_same_mod(a, b) -> bool:
    a, b = _bytes_or_path(a), _bytes_or_path(b)
    ai, bi = dbpf.read_keys(a, items_only=True), dbpf.read_keys(b, items_only=True)
    if ai or bi:
        return bool(ai & bi)
    aa, ba = dbpf.read_keys(a), dbpf.read_keys(b)
    if not aa or not ba:
        return False
    return len(aa & ba) / min(len(aa), len(ba)) >= TUNING_OVERLAP


def _modules(src) -> set[str]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
    except (zipfile.BadZipFile, OSError):
        return set()
    with zf:
        mods = set()
        for n in zf.namelist():
            top = n.split("/")[0]
            if top and not top.lower().startswith("__"):
                mods.add(Path(top).stem.lower() if "/" not in n else top.lower())
        return mods


def script_same_mod(a, b) -> bool:
    ma, mb = _modules(_bytes_or_path(a)), _modules(_bytes_or_path(b))
    return bool(ma and mb and ma & mb)


def same_mod(kind: str, a, b) -> bool:
    """a and b are file paths or file contents."""
    if kind == "package":
        return package_same_mod(a, b)
    if kind == "script":
        return script_same_mod(a, b)
    return False
