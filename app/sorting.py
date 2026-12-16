"""Where a package belongs: its category, CAS sub-folder, creator, and the player's own rules.

Everything here works from two clues:
  * what's inside the file (resource types, and the names stored inside CAS parts such as
    "Twistedcat_yfMakeupEyeliner_LineOpen"), which is reliable
  * the file name, which helps but can mislead, so words are matched whole
    ("Purpose" is not a pose, "chair" is not hair)
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from . import dbpf

CAS_SUBS = ["hair", "clothing", "shoes", "accessories", "makeup", "skin", "sliders", "other"]
CAS_SUB_DEFAULTS = {
    "hair": "Hair", "clothing": "Clothing", "shoes": "Shoes", "accessories": "Accessories",
    "makeup": "Makeup", "skin": "Skin & Body", "sliders": "Sliders & Presets", "other": "Other",
}
CAS_SUB_LABELS = {
    "hair": "Hair", "clothing": "Clothing", "shoes": "Shoes", "accessories": "Accessories",
    "makeup": "Makeup", "skin": "Skin & body", "sliders": "Sliders & presets", "other": "CAS",
}

# EA's own part codes inside CAS names: "yfHair", "ymFacialHair", "yfAcc", "yfMakeupBlush"
EA_CODE = re.compile(r"(?:^|_)(?:[bpictyea][fmu])(Hair|FacialHair|Top|Bottom|Body|Full|Outfit|Shoes|"
                     r"Acc|Makeup|Nails|Skin|Tattoo|Eyes|Brow|Hat|Glasses|Earrings?|Necklace|"
                     r"Bracelet|Ring|Socks|Tights|Gloves)", re.I)
EA_MAP = {"hair": "hair", "facialhair": "hair", "top": "clothing", "bottom": "clothing",
          "body": "clothing", "full": "clothing", "outfit": "clothing", "shoes": "shoes",
          "acc": "accessories", "makeup": "makeup", "nails": "makeup", "skin": "skin",
          "tattoo": "skin", "eyes": "skin", "brow": "makeup", "hat": "accessories",
          "glasses": "accessories", "earring": "accessories", "earrings": "accessories",
          "necklace": "accessories", "bracelet": "accessories", "ring": "accessories",
          "socks": "accessories", "tights": "accessories", "gloves": "accessories"}

# Whole words (a word also matches its plural or longer form: "earring" matches "earrings")
CAS_WORDS = [
    ("sliders", ["slider", "preset", "presets"]),
    ("hair", ["hair", "hairstyle", "beard", "moustache", "mustache", "stubble", "ponytail",
              "braid", "braids", "bun", "afro", "locs", "curls", "bangs", "wig", "updo",
              "facialhair", "sideburns"]),
    ("makeup", ["makeup", "eyeliner", "eyeshadow", "lipstick", "lipgloss", "gloss", "blush",
                "contour", "highlighter", "mascara", "brow", "brows", "eyebrow", "eyebrows",
                "lashes", "eyelashes", "nails", "nail", "polish", "liner", "lips"]),
    ("skin", ["skin", "skintone", "overlay", "tattoo", "tattoos", "eyes", "eye", "contacts",
              "pupil", "iris", "teeth", "scar", "scars", "mole", "moles", "freckle", "freckles",
              "mask", "detail", "details", "vitiligo", "birthmark", "collarbones", "veins"]),
    ("accessories", ["acc", "accessory", "accessories", "earring", "earrings", "necklace",
                     "bracelet", "ring", "rings", "piercing", "piercings", "glasses",
                     "sunglasses", "hat", "cap", "beanie", "headband", "bag", "purse", "watch",
                     "gloves", "socks", "tights", "stockings", "choker", "chain", "belt",
                     "keychain", "scarf", "jewelry", "jewellery", "anklet", "hoops", "studs",
                     "pendant", "headscarf", "veil", "tiara", "crown", "clip", "bow"]),
    ("shoes", ["shoes", "shoe", "boots", "boot", "heels", "sneakers", "sneaker", "sandals",
               "flats", "loafers", "slippers", "pumps", "mules", "clogs", "trainers"]),
    ("clothing", ["top", "bottom", "outfit", "dress", "shirt", "tshirt", "tee", "sweater",
                  "cardigan", "hoodie", "jacket", "coat", "jeans", "pants", "trousers",
                  "shorts", "skirt", "leggings", "overalls", "jumpsuit", "romper", "bra",
                  "bralette", "underwear", "undies", "swimsuit", "bikini", "fullbody",
                  "crewneck", "jumper", "tank", "blouse", "vest", "sweatpants", "sweatshirt",
                  "kimono", "gown", "trenchcoat", "coverup", "shirtdress", "joggers", "pajamas",
                  "corset", "bodysuit", "uniform"]),
]

POSE_WORDS = ["pose", "poses", "posepack", "animation", "animations", "anim"]
OVERRIDE_WORDS = ["override", "overrides", "replacement", "replacements", "default",
                  "defaults", "dr", "loadingscreen", "mainmenu"]
NOT_OVERRIDE = [("non", "default"), ("default", "height"), ("default", "replacement", "not")]


def words(text: str) -> list[str]:
    """'Twistedcat_yfMakeupEyeliner (Purpose)' -> ['twistedcat', 'yf', 'makeup', 'eyeliner',
    'purpose']"""
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    return [w for w in re.split(r"[^A-Za-z0-9]+", text.lower()) if w]


def _has(tokens: list[str], vocab: list[str]) -> bool:
    for t in tokens:
        for v in vocab:
            if t == v or (len(v) >= 4 and t.startswith(v) and len(t) - len(v) <= 3):
                return True
    return False


def _pairs(tokens: list[str]) -> set[tuple]:
    return set(zip(tokens, tokens[1:]))


def _is_override_name(tokens: list[str]) -> bool:
    if not _has(tokens, OVERRIDE_WORDS):
        return False
    pairs = _pairs(tokens)
    if ("non", "default") in pairs or ("default", "height") in pairs:
        return False
    return True


def cas_sub(info: dbpf.PackageInfo, name: str) -> str:
    tc = info.type_counts if info.ok else {}
    if not tc.get(dbpf.T_CASP) and any(tc.get(t) for t in dbpf.SLIDER_TYPES):
        return "sliders"
    for n in info.cas_names:
        m = EA_CODE.search(n)
        if m:
            return EA_MAP.get(m.group(1).lower(), "other")
    for source in [words(" ".join(info.cas_names)), words(Path(name).stem)]:
        if "acc" in source:
            return "accessories"
        for sub, vocab in CAS_WORDS:
            if _has(source, vocab):
                return sub
    return "other"


def classify(info: dbpf.PackageInfo, name: str) -> tuple[str, str]:
    """Return (category, CAS sub-folder or '')."""
    tokens = words(Path(name).stem)
    tc = info.type_counts if info.ok else {}
    casp = tc.get(dbpf.T_CASP, 0)
    objs = tc.get(dbpf.T_OBJDEF, 0) + tc.get(dbpf.T_COBJ, 0)
    clips = tc.get(dbpf.T_CLIP, 0)
    tuning = info.tuning_count + tc.get(dbpf.T_SIMDATA, 0)
    build = sum(tc.get(t, 0) for t in dbpf.BUILD_TYPES)
    sliders = sum(tc.get(t, 0) for t in dbpf.SLIDER_TYPES)
    art_only = bool(tc) and all(t in dbpf.ART_TYPES for t in tc)

    if _has(tokens, POSE_WORDS) and not casp and not objs:
        return "poses", ""
    if _is_override_name(tokens):
        return "overrides", ""
    if casp:
        # Careers, aspirations and other gameplay mods often carry a few outfit pieces
        # (work uniforms). If tuning far outweighs the CAS parts, it's a gameplay mod.
        if tuning >= 10 and tuning > 3 * casp:
            return "gameplay", ""
        return "cas", cas_sub(info, name)
    if sliders:
        return "cas", "sliders"
    if tc.get(dbpf.T_OBJDEF):
        # Objects that are mostly tuning are gameplay mods that add an object or two.
        if tuning >= 10 and tuning > 3 * tc.get(dbpf.T_OBJDEF, 0):
            return "gameplay", ""
        return "buildbuy", ""
    if build:
        return "buildbuy", ""
    if clips and tuning <= 2 and not tc.get(dbpf.T_COBJ):
        return "poses", ""
    if tuning or tc.get(dbpf.T_COBJ) or clips:
        return "gameplay", ""
    if art_only:
        return "overrides", ""
    if not info.ok:
        for sub, vocab in CAS_WORDS:
            if _has(tokens, vocab):
                return "cas", sub
    return "other", ""


# ------------------------------------------------------------------ creators
_EA_CODE_TOKEN = re.compile(r"^[a-z]{1,2}[A-Z]")
_SKIP_CREATOR = {"copyright", "of", "by", "ts4", "s4", "sims4", "the", "cc", "mm", "new", "free",
                 "default", "override", "custom", "my", "simsdom", "tsr"}


def _clean(c: str) -> str:
    c = re.sub(r'[<>:"/\\|?*]', "", c).strip(" -_.")
    return c[:40]


def _norm(c: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", c).lower())


def creator(name: str, info: dbpf.PackageInfo | None = None, known: dict | None = None) -> str:
    """Best guess at who made this. `known` maps normalized creator names to folder names
    the player already has, so existing folders are reused."""
    stem = Path(name).stem
    known = known or {}
    # 1. Written out in the file name: [Creator], (Creator), "Creator - Item"
    for pat in (r"^\[([^\]]{2,40})\]", r"^\(([^)]{2,40})\)", r"^\[([^\]\-]{2,40}?)\s*-",
                r"^([^\s_\-\[\]()][^_\[\]()]{1,24}?)\s+-\s+"):
        m = re.match(pat, stem)
        if m and _norm(m.group(1)) not in _SKIP_CREATOR:
            return known.get(_norm(m.group(1)), _clean(m.group(1)))
    # 2. A folder the player already has, at the start of the name ("Madlen Lucille Boots")
    flat = _norm(stem)
    for key in sorted(known, key=len, reverse=True):
        if len(key) >= 3 and flat.startswith(key):
            return known[key]
    # 3. The name inside the CAS part ("Twistedcat_yfMakeup...", "Copyright_of_CarollDesign")
    for n in (info.cas_names if info else []):
        for part in n.split("_"):
            p = part.strip()
            if not p or _norm(p) in _SKIP_CREATOR or p.isdigit() or _EA_CODE_TOKEN.match(p):
                continue
            if len(p) >= 3 and re.match(r"^[^\W\d_][\w\-]*$", p):
                return known.get(_norm(p), _clean(p))
            break
    # 4. First word of the file name: "Pralinesims_Earrings", "RUSTY-251011", "TØMMERAAS_c"
    m = re.match(r"^([^\W\d_][\w]{2,29}?)[_\-]", stem)
    if m and _norm(m.group(1)) not in _SKIP_CREATOR:
        word = m.group(1)
        humps = re.findall(r"[A-Z][a-z]+", word)
        if len(word) > 14 and len(humps) >= 3:      # "ShimrodUINormalSimPicture"
            word = re.match(r"^[A-Za-z][a-z]+", word).group(0)
        return known.get(_norm(word), _clean(word))
    # 4b. A word that is clearly a creator handle: "SonyaSims 352 Hair", "... XxBlacksims"
    for w in re.split(r"[\s_\-]+", stem):
        if re.match(r"^[A-Za-z][A-Za-z0-9]{2,}(sims|simmer|simz|cc|designs?|studio)$", w, re.I) \
                and _norm(w) not in _SKIP_CREATOR:
            return known.get(_norm(w), _clean(w))
    # 5. Run-together names: "simkoosAutumnalCottage"
    m = re.match(r"^([a-z]{4,20})[A-Z]", stem)
    if m:
        return known.get(_norm(m.group(1)), m.group(1))
    return ""


def known_creators(mods: Path, settings: dict) -> dict:
    """Creator folders the player already has inside Hearthkeep's category folders."""
    out = {}
    if not mods.exists():
        return out
    cat_names = set(settings["category_folders"].values())
    sub_names = set(cas_sub_names(settings).values())
    for cat in cat_names:
        d = mods / cat
        if not d.is_dir():
            continue
        for child in d.iterdir():
            if not child.is_dir():
                continue
            if child.name in sub_names:
                for g in child.iterdir():
                    if g.is_dir():
                        out.setdefault(_norm(g.name), g.name)
            else:
                out.setdefault(_norm(child.name), child.name)
    return {k: v for k, v in out.items() if len(k) >= 3}


# ------------------------------------------------------------------ folders
def cas_sub_names(settings: dict) -> dict:
    names = dict(CAS_SUB_DEFAULTS)
    names.update(settings.get("cas_subfolder_names") or {})
    return names


def rule_for(settings: dict, name: str, who: str) -> str:
    """The player's own sorting rules win over everything else."""
    low = name.lower()
    for r in settings.get("sort_rules") or []:
        text = (r.get("text") or "").strip().lower()
        if not text or not r.get("folder"):
            continue
        if r.get("match") == "creator" and who and who.lower() == text:
            return r["folder"]
        if r.get("match", "name") == "name" and text in low:
            return r["folder"]
    return ""


def package_folder(settings: dict, cat: str, sub: str, who: str, name: str) -> Path:
    """Folder (relative to Mods) a package should go in."""
    rule = rule_for(settings, name, who)
    if rule:
        return Path(*[p for p in re.split(r"[\\/]+", rule) if p and p not in (".", "..")])
    cats = settings["category_folders"]
    folder = Path(cats.get(cat, cats["other"]))
    if cat == "cas" and settings.get("cas_subfolders", True):
        folder = folder / cas_sub_names(settings).get(sub or "other", "Other")
    if settings.get("use_creator_subfolders") and who:
        folder = folder / _clean(who)
    return folder
