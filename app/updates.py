"""Watch mod download pages for changes.

There is no shared update feed for Sims 4 mods, so Hearthkeep does the next best thing:
you attach the page you downloaded a mod from, and Hearthkeep remembers what version
numbers and "updated" dates it saw there. When those change, it tells you.

  * CurseForge: works best with your own CurseForge API key (Settings). Without one,
    CurseForge usually blocks automated page reads.
  * Patreon, Mod The Sims, Tumblr, creator sites: page reading. Works for public pages.
    Patron-only posts cannot be read.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Hearthkeep/0.1 (Sims 4 mod manager)"
SIMS4_CF_GAME_ID = 78062

VERSION_RE = re.compile(r"(?<![\w.])[vV](?:ersion)?\.?\s?(\d+(?:\.\d+){0,3}[a-z]?)\b")
DATE_RE = re.compile(
    r"(?i)(?:last\s+)?updated?(?:\s+on)?[:\s]+("
    r"[A-Z][a-z]+\.? \d{1,2},? \d{4}|\d{1,2}(?:st|nd|rd|th)? [A-Z][a-z]+\.? \d{4}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})")
ISO_RE = re.compile(r'"(?:edited_at|published_at|dateModified|datePublished)"\s*:\s*"([^"]+)"')


def _fetch(url: str, headers: dict | None = None, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(3_000_000).decode("utf-8", "replace")


def _text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page))


def _title(page: str) -> str:
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    return html.unescape(m.group(1)).strip()[:120] if m else ""


def _curseforge(url: str, api_key: str) -> dict:
    m = re.search(r"curseforge\.com/sims4/[^/]+/([^/?#]+)", url)
    if not m:
        return {"ok": False, "error": "Could not find the mod name in this CurseForge link."}
    slug = m.group(1)
    q = urllib.parse.urlencode({"gameId": SIMS4_CF_GAME_ID, "slug": slug})
    data = json.loads(_fetch(f"https://api.curseforge.com/v1/mods/search?{q}",
                             {"x-api-key": api_key, "Accept": "application/json"}))
    mods = data.get("data") or []
    if not mods:
        return {"ok": False, "error": "CurseForge did not return this mod."}
    mod = mods[0]
    files = sorted(mod.get("latestFiles", []), key=lambda f: f.get("fileDate", ""),
                   reverse=True)
    latest = files[0] if files else {}
    return {"ok": True, "title": mod.get("name", slug),
            "versions": [latest.get("displayName", "")] if latest else [],
            "dates": [latest.get("fileDate", "")[:10]] if latest else [],
            "method": "CurseForge API"}


def check(url: str, previous: str = "", api_key: str = "") -> dict:
    """Return what the page says now and whether it changed since `previous`."""
    url = url.strip()
    if not re.match(r"^https?://", url):
        return {"ok": False, "error": "Links need to start with http:// or https://"}
    host = urllib.parse.urlparse(url).netloc.lower()
    try:
        if "curseforge.com" in host and api_key:
            found = _curseforge(url, api_key)
            if not found["ok"]:
                return found
        else:
            page = _fetch(url)
            text = _text(page)
            versions = sorted(set(VERSION_RE.findall(text)), key=_vkey)[-5:]
            dates = sorted(set(DATE_RE.findall(text)))[-5:]
            dates += sorted(set(d[:10] for d in ISO_RE.findall(page)))[-3:]
            found = {"ok": True, "title": _title(page), "versions": versions,
                     "dates": dates, "method": "page read"}
            if "patreon.com" in host and not (versions or dates):
                found["note"] = ("Patreon did not share details for this page. Public post "
                                 "links work better than creator home pages.")
    except urllib.error.HTTPError as exc:
        if "curseforge.com" in host and exc.code in (403, 429):
            return {"ok": False, "error": "CurseForge blocked the page read. Add a CurseForge "
                                          "API key in Settings to check CurseForge mods."}
        return {"ok": False, "error": f"The site answered with error {exc.code}."}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"Could not reach the page ({exc.__class__.__name__})."}

    signal = "|".join(found["versions"] + found["dates"])
    if not signal:
        found["note"] = found.get("note") or (
            "No version numbers or dates found on the page, so Hearthkeep cannot tell "
            "when it changes. Try the mod's own post or download page.")
    fingerprint = hashlib.sha1(signal.encode()).hexdigest()[:16] if signal else ""
    found["fingerprint"] = fingerprint
    found["changed"] = bool(previous and fingerprint and fingerprint != previous)
    found["checked"] = time.time()
    latest_v = found["versions"][-1] if found["versions"] else ""
    latest_d = found["dates"][-1] if found["dates"] else ""
    found["summary"] = " · ".join(x for x in (
        f"v{latest_v}" if latest_v and not latest_v.lower().startswith("v") else latest_v,
        f"updated {latest_d}" if latest_d else "") if x)
    return found


def _vkey(v: str):
    return [int(x) if x.isdigit() else 0 for x in re.split(r"[.]", re.sub(r"[a-z]$", "", v))]
