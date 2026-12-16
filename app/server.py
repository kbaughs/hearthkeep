"""Tiny local web server that connects the window (HTML) to the Python side.

It only listens on 127.0.0.1 and every API call must carry a random token that is
created each time the app starts, so other websites in your browser cannot use it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import (backup, classify, config, duplicates, organizer, packs, recovery, scanner, sorter,
               troubleshoot, updater, updates)

# The ui folder sits next to the app folder, wherever this copy of the code lives
# (the files you unzipped, the copy inside Hearthkeep.exe, or a downloaded update).
UI_DIR = Path(__file__).resolve().parent.parent / "ui"
TOKEN = secrets.token_urlsafe(24)
_scan_lock = threading.Lock()
JOBS: dict[str, dict] = {}
LAST_PING = [time.time()]
HITS = [0]   # pages and requests served, so the launcher can tell if the window ever loaded
PICTURE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _settings():
    return config.load_settings()


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _allowed_roots(s):
    return [config.mods_dir(s), config.tray_dir(s), config.data_dir(), config.sims_dir(s),
            *config.inbox_dirs(s)]


def _reveal(path: str) -> dict:
    s = _settings()
    p = Path(path)
    if not any(_inside(p, r) for r in _allowed_roots(s)):
        return {"ok": False, "error": "That location is outside Hearthkeep's folders."}
    target = p if p.exists() else p.parent
    if sys.platform == "win32":
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(target)] if p.is_file() else ["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target if target.is_dir() else target.parent)])
    return {"ok": True}


# --------------------------------------------------------------------- jobs
def _start_job(fn, *args) -> dict:
    jid = uuid.uuid4().hex[:8]
    JOBS[jid] = {"id": jid, "status": "running", "progress": 0, "message": "Starting",
                 "result": None, "error": ""}

    def progress(pct, msg):
        JOBS[jid]["progress"] = pct
        JOBS[jid]["message"] = msg

    def run():
        try:
            JOBS[jid]["result"] = fn(*args, progress=progress)
            JOBS[jid]["status"] = "done"
        except Exception as exc:  # noqa: BLE001
            JOBS[jid]["status"] = "failed"
            JOBS[jid]["error"] = str(exc)

    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def api_job(b):
    return JOBS.get(b.get("id", ""), {"status": "missing"})


# ----------------------------------------------------------------- handlers
def api_bootstrap(_):
    s = _settings()
    mods = config.mods_dir(s)
    return {"app": config.APP_NAME, "version": config.APP_VERSION, "settings": s,
            "frozen": updater.is_frozen(), "releases": updater.RELEASES_PAGE,
            "defaults": config.DEFAULT_SETTINGS,
            "paths": {"sims": str(config.sims_dir(s)), "mods": str(mods),
                      "mods_exists": mods.exists(), "sims_exists": config.sims_dir(s).exists(),
                      "tray": str(config.tray_dir(s)),
                      "inbox": [str(d) for d in config.inbox_dirs(s)],
                      "downloads": str(Path.home() / "Downloads"),
                      "data": str(config.data_dir())},
            "packs": packs.owned(s),
            "registry": classify.registry(s.get("registry_url", ""))}


def api_scan(_):
    with _scan_lock:
        return scanner.scan(_settings(), config.load_state())


def api_inbox(_):
    res = sorter.list_inbox(_settings())
    reg = classify.registry(_settings().get("registry_url", ""))
    for item in res.get("items", []):
        names = [item.get("name", "")] + [Path(x).name for x in item.get("files", [])] + \
                [Path(p.get("dest", "")).name for p in item.get("placements", [])]
        item["helpers"] = helpers_in(names, reg)
    return res


def helpers_in(names: list[str], reg: dict) -> list[str]:
    """Which helper mods (XML Injector, MCCC...) a download contains, judged by file names."""
    low = [n.lower().replace(" ", "") for n in names if n]
    found = []
    for lib in reg["libraries"]:
        keys = [k.lower() for k in lib.get("presence", {}).get("filename", [])]
        if any(k in n for k in keys for n in low):
            found.append(lib["id"])
    return found


# helper mods: Update opens the page and waits for the download
def api_helper_wait(b):
    st = config.load_state()
    waiting = st.setdefault("awaiting_helpers", {})
    if b.get("cancel"):
        waiting.pop(b["lib"], None)
    else:
        waiting[b["lib"]] = time.time()
        if b.get("url"):
            api_open_url({"url": b["url"]})
    config.save_state(st)
    return {"ok": True, "waiting": waiting}


def api_helper_done(b):
    st = config.load_state()
    waiting = st.setdefault("awaiting_helpers", {})
    done = st.setdefault("helper_updates", {})
    for lib in b.get("libs", []):
        waiting.pop(lib, None)
        done[lib] = time.time()
    config.save_state(st)
    return {"ok": True}


def api_place(b):
    return sorter.place(b.get("ids", []), _settings(), force=bool(b.get("force")))


def api_reject(b):
    return sorter.set_aside_inbox(b.get("ids", []), _settings())


def api_fix(b):
    return sorter.apply_fix(b["fix"], b.get("files", []), _settings())


def api_pause(b):
    return sorter.pause(b.get("ids", []), _settings(), area=_area(b))


def _area(b):
    return "quarantine" if b.get("area") == "quarantine" else "paused"


def api_remove(b):
    return sorter.remove(b.get("ids", []), _settings(), with_group=b.get("with_group", True))


def api_pause_scripts(_):
    return sorter.pause_all_scripts(_settings())


def api_paused(b):
    area = _area(b or {})
    return {"items": sorter.list_paused(area), "folder": str(config.holding_dir(area))}


def api_resume(b):
    return sorter.resume(b.get("ids", []), _settings(), area=_area(b))


def api_history(_):
    return {"items": sorter.history()}


def api_undo(b):
    return sorter.undo(b["id"], _settings())


def api_set_mod(b):
    st = config.load_state()
    rec = st["mods"].setdefault(b["id"], {})
    for k in ("status", "url", "notes", "tags", "needs_packs", "needs_mods"):
        if k in b:
            rec[k] = b[k]
    if "keep" in b:
        if b["keep"]:
            rec["keep"] = True
        else:
            rec.pop("keep", None)
    if "url" in b and b["url"] != rec.get("_last_url"):
        rec.pop("fingerprint", None)
        rec.pop("update_note", None)
        rec["_last_url"] = b["url"]
    config.save_state(st)
    return {"ok": True, "mod": rec}


def api_bulk_mod(b):
    """Change many mods at once: status, tags, needs, keep."""
    st = config.load_state()
    n = 0
    for mid in b.get("ids", []):
        rec = st["mods"].setdefault(mid, {})
        if b.get("status"):
            rec["status"] = b["status"]
            if b["status"] in ("working", "updated"):
                rec.pop("update_note", None)
        if b.get("add_tags") or b.get("remove_tags"):
            tags = [t for t in rec.get("tags", []) if t not in (b.get("remove_tags") or [])]
            tags += [t for t in (b.get("add_tags") or []) if t not in tags]
            rec["tags"] = tags
        for key in ("needs_packs", "needs_mods"):
            add = b.get("add_" + key) or []
            if add:
                rec[key] = rec.get(key, []) + [x for x in add if x not in rec.get(key, [])]
        if "keep" in b:
            if b["keep"]:
                rec["keep"] = True
            else:
                rec.pop("keep", None)
        n += 1
    config.save_state(st)
    return {"ok": True, "count": n}


def api_move_to(b):
    s = _settings()
    res = sorter.move_to(b.get("ids", []), b.get("folder", ""), s)
    rule = b.get("remember")
    if rule and rule.get("text") and b.get("folder"):
        rules = [r for r in s.get("sort_rules", [])
                 if not (r.get("match") == rule.get("match")
                         and r.get("text", "").lower() == rule["text"].lower())]
        rules.insert(0, {"match": rule.get("match", "name"), "text": rule["text"],
                         "folder": b["folder"]})
        config.save_settings({"sort_rules": rules})
        res["rule_added"] = True
    return res


def api_mods_folders(_):
    return {"items": sorter.mods_folders(_settings())}


def api_keep_files(b):
    st = config.load_state()
    kept = st.setdefault("kept", {})
    lst = kept.setdefault(b["issue"], [])
    for f in b.get("files", []):
        if f not in lst:
            lst.append(f)
    config.save_state(st)
    return {"ok": True}


def api_unkeep(b):
    st = config.load_state()
    if b.get("mod"):
        st["mods"].get(b["mod"], {}).pop("keep", None)
    elif b.get("issue"):
        lst = st.get("kept", {}).get(b["issue"], [])
        for f in b.get("files", []) or list(lst):
            if f in lst:
                lst.remove(f)
        if not lst:
            st.get("kept", {}).pop(b["issue"], None)
    config.save_state(st)
    return {"ok": True}


def api_hide_check(b):
    s = _settings()
    hidden = [x for x in s.get("kept_checks", []) if x != b["issue"]]
    if not b.get("show"):
        hidden.append(b["issue"])
    config.save_settings({"kept_checks": hidden})
    return {"ok": True}


def api_kept_list(_):
    st = config.load_state()
    return {"files": st.get("kept", {}),
            "mods": sorted(k for k, v in st["mods"].items() if v.get("keep")),
            "checks": _settings().get("kept_checks", [])}


def api_save_picture(b):
    ext = Path(b.get("name", "")).suffix.lower()
    if ext not in PICTURE_EXTS:
        return {"ok": False, "error": "Pictures can be JPG, PNG, WEBP or GIF."}
    data = base64.b64decode(b["data"].split(",", 1)[-1])
    if len(data) > 10 * 1024 * 1024:
        return {"ok": False, "error": "That picture is over 10 MB. Try a smaller one."}
    st = config.load_state()
    rec = st["mods"].setdefault(b["id"], {})
    old = rec.get("picture")
    if old:
        (config.pictures_dir() / old).unlink(missing_ok=True)
    fname = hashlib.sha1((b["id"] + str(time.time())).encode()).hexdigest()[:16] + ext
    (config.pictures_dir() / fname).write_bytes(data)
    rec["picture"] = fname
    config.save_state(st)
    return {"ok": True, "picture": fname}


def api_remove_picture(b):
    st = config.load_state()
    rec = st["mods"].get(b["id"], {})
    if rec.get("picture"):
        (config.pictures_dir() / rec["picture"]).unlink(missing_ok=True)
        rec.pop("picture")
        config.save_state(st)
    return {"ok": True}


def api_check_update(b):
    s = _settings()
    st = config.load_state()
    ids = b.get("ids") or [k for k, v in st["mods"].items() if v.get("url")]
    results = {}
    for mid in ids:
        rec = st["mods"].get(mid, {})
        if not rec.get("url"):
            continue
        res = updates.check(rec["url"], rec.get("fingerprint", ""),
                            s.get("curseforge_api_key", ""))
        if res.get("ok"):
            if res.get("changed"):
                rec["update_note"] = "Page changed: " + (res.get("summary") or "new details")
                rec["status"] = "update_available"
            elif not rec.get("fingerprint"):
                rec["update_note"] = "Watching" + (f" ({res['summary']})" if res.get("summary") else "")
            if res.get("fingerprint"):
                rec["fingerprint"] = res["fingerprint"]
            rec["checked"] = res["checked"]
        results[mid] = res
        time.sleep(0.4)  # be polite to creator sites
    config.save_state(st)
    return {"results": results}


def api_ack_patch(_):
    st = config.load_state()
    st["patch_seen_at"] = 0
    config.save_state(st)
    return {"ok": True}


def api_save_settings(b):
    return {"settings": config.save_settings(b.get("settings", {}))}


def api_packs(_):
    return packs.owned(_settings())


def api_reveal(b):
    return _reveal(b["path"])


def api_open_url(b):
    url = b.get("url", "")
    if url.startswith(("https://", "http://")):
        webbrowser.open(url)
        return {"ok": True}
    return {"ok": False}


def api_pick_folder(b):
    """Show the system folder picker."""
    start = b.get("start") or str(Path.home())
    try:
        import webview
        if webview.windows:
            res = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG, directory=start)
            return {"path": res[0] if res else ""}
    except Exception:  # noqa: BLE001
        pass
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askdirectory(initialdir=start, title=b.get("title", "Choose a folder"))
        root.destroy()
        return {"path": path or ""}
    except Exception:  # noqa: BLE001
        return {"path": "", "error": "Couldn't open the folder picker. Type the folder path instead."}


def api_game_status(_):
    return {"running": sorter.game_running()}


# troubleshooting
def api_create_mods(_):
    return troubleshoot.create_mods_folder(_settings())


def api_backup(b):
    return _start_job(troubleshoot.backup, _settings(), b.get("include", ["mods", "tray", "saves"]))


def api_quick_backup_status(_):
    return backup.status(_settings())


def api_quick_backup(_):
    return _start_job(backup.run, _settings())


def api_backups(_):
    return {"items": troubleshoot.list_backups(), "folder": str(config.backups_dir())}


def api_cache_items(_):
    return {"items": troubleshoot.cache_items(_settings())}


def api_clear_cache(_):
    return troubleshoot.clear_cache(_settings())


def api_remove_all(_):
    return troubleshoot.remove_all_mods(_settings())


def api_delete_all(b):
    return troubleshoot.delete_all_mods(_settings(), b.get("word", ""))


def api_broken_scan(_):
    return _start_job(troubleshoot.broken_scan, _settings())


def api_clear_logs(_):
    return troubleshoot.set_aside_logs(_settings())


# tidy up
def _plan_job(settings, include_managed, progress=lambda p, m: None):
    progress(10, "Reading your Mods folder")
    return organizer.plan(settings, include_managed)


def api_organize_plan(b):
    return _start_job(_plan_job, _settings(), bool(b.get("include_managed")))


def _apply_job(settings, units, include_managed, progress=lambda p, m: None):
    progress(10, "Moving files")
    return organizer.apply(settings, units, include_managed)


def api_organize_apply(b):
    return _start_job(_apply_job, _settings(), b.get("units", []), bool(b.get("include_managed")))


def api_dupes_find(_):
    return _start_job(duplicates.find, _settings())


def api_dupes_set_aside(b):
    return duplicates.set_aside(_settings(), b.get("files", []))


def api_set_aside_info(_):
    return duplicates.set_aside_info()


def api_empty_set_aside(_):
    return duplicates.empty_set_aside()


# recovery
def api_aside_list(_):
    return _start_job(recovery.list_set_aside, _settings())


def api_aside_restore(b):
    return _start_job(recovery.restore, _settings(), b.get("paths", []))


def api_import_plan(b):
    return _start_job(recovery.plan_import, _settings(), b.get("folder", ""))


def api_import_apply(b):
    return _start_job(recovery.apply_import, _settings(), b.get("folder", ""),
                      bool(b.get("include_held")))


def api_sims_folders(_):
    return {"items": recovery.sims_candidates(_settings())}


def api_use_sims_folder(b):
    path = b.get("path", "")
    if not Path(path).is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    config.save_settings({"sims_dir": path})
    return {"ok": True, "settings": config.load_settings()}


# app updates
def api_app_update_check(_):
    return updater.check()


def api_app_update_install(_):
    return updater.install()


def api_app_restart(_):
    updater.restart()
    return {"ok": True}


def api_ping(_):
    LAST_PING[0] = time.time()
    return {"ok": True}


ROUTES = {name[4:]: fn for name, fn in dict(globals()).items() if name.startswith("api_")}


class Handler(BaseHTTPRequestHandler):
    server_version = "Hearthkeep"

    def log_message(self, *args):  # keep the console quiet
        pass

    def _send(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        HITS[0] += 1
        path = self.path.split("?")[0]
        if path.startswith("/pictures/"):
            f = (config.pictures_dir() / Path(path).name).resolve()
            if not _inside(f, config.pictures_dir()) or not f.is_file():
                return self._send(404, b"not found", "text/plain")
            return self._send(200, f.read_bytes(), mimetypes.guess_type(str(f))[0] or "image/png")
        if path == "/":
            path = "/index.html"
        f = (UI_DIR / path.lstrip("/")).resolve()
        if not _inside(f, UI_DIR) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        data = f.read_bytes()
        if f.name == "index.html":
            data = data.replace(b"{{TOKEN}}", TOKEN.encode())
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript"
        self._send(200, data, ctype)

    def do_POST(self):
        if self.headers.get("X-Hearthkeep-Token") != TOKEN:
            return self._send(403, b'{"error":"forbidden"}')
        name = self.path.split("?")[0].removeprefix("/api/")
        fn = ROUTES.get(name)
        if not fn:
            return self._send(404, b'{"error":"unknown"}')
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            out = fn(body)
            self._send(200, json.dumps(out, default=str).encode())
        except sorter.GameRunning as exc:
            self._send(409, json.dumps({"error": str(exc), "game_running": True}).encode())
        except Exception as exc:  # noqa: BLE001
            self._send(500, json.dumps({"error": str(exc)}).encode())


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"
