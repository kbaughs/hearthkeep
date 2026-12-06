"""Start Hearthkeep.

    python Hearthkeep.py            open the app
    python Hearthkeep.py --browser  open in an app-style browser window instead

When built into Hearthkeep.exe, this file is the launcher. The app's code (app/ and ui/)
ships inside the .exe and can be replaced by small updates saved in
%LOCALAPPDATA%\\Hearthkeep\\code. The launcher loads the newest one that works.
"""
from __future__ import annotations

import importlib
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import webbrowser
from pathlib import Path

# Bump when the .exe itself changes in a way code updates depend on (new libraries).
LAUNCHER_VERSION = 1

if sys.version_info < (3, 10):
    print("Hearthkeep needs Python 3.10 or newer. You have "
          f"{sys.version_info.major}.{sys.version_info.minor}.")
    sys.exit(1)

if getattr(sys, "frozen", False):
    import hk_deps  # noqa: F401  (makes the build include everything the app code uses)


def _version_of(code_dir: Path) -> tuple:
    try:
        text = (code_dir / "app" / "config.py").read_text(encoding="utf-8")
        v = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text).group(1)
        return tuple(int(x) for x in re.findall(r"\d+", v)[:4])
    except (OSError, AttributeError):
        return ()


def _updates_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "Hearthkeep" / "code"


def _choose_code_dir() -> tuple[Path, Path | None]:
    """Return (code folder to use, the update folder if one was chosen)."""
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent, None
    bundled = Path(sys._MEIPASS) / "code"  # type: ignore[attr-defined]
    root = _updates_root()
    try:
        name = (root / "current.txt").read_text(encoding="utf-8").strip()
        bad = (root / "bad.txt").read_text(encoding="utf-8").strip() if (root / "bad.txt").exists() else ""
    except OSError:
        return bundled, None
    cand = root / name
    if (name and name != bad and (cand / "app" / "__init__.py").exists()
            and (cand / "ui" / "index.html").exists() and _version_of(cand) > _version_of(bundled)):
        return cand, cand
    return bundled, None


def _load_app():
    code_dir, update_dir = _choose_code_dir()
    sys.path.insert(0, str(code_dir))
    try:
        config = importlib.import_module("app.config")
        server = importlib.import_module("app.server")
        return config, server
    except Exception:  # noqa: BLE001
        if update_dir is None:
            raise
        # The update didn't load: remember that, and use the code the .exe shipped with.
        try:
            (_updates_root() / "bad.txt").write_text(update_dir.name, encoding="utf-8")
        except OSError:
            pass
        for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
            del sys.modules[mod]
        sys.path.remove(str(code_dir))
        sys.path.insert(0, str(Path(sys._MEIPASS) / "code"))  # type: ignore[attr-defined]
        config = importlib.import_module("app.config")
        server = importlib.import_module("app.server")
        return config, server


config, server = _load_app()

if getattr(sys, "frozen", False):
    # The .exe has no console, so send anything printed, and any hard crash, to a log file.
    try:
        _console = open(config.data_dir() / "hearthkeep-console.log", "a", encoding="utf-8", buffering=1)
        _console.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        sys.stdout = sys.stderr = _console
        import faulthandler
        faulthandler.enable(_console)
    except OSError:
        pass


def _log(msg: str) -> None:
    try:
        with open(config.data_dir() / "hearthkeep.log", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _app_window_browser(url: str) -> bool:
    """Open Edge or Chrome in 'app' mode (no tabs or address bar)."""
    candidates = []
    if sys.platform == "win32":
        bases = [os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("PROGRAMFILES", ""),
                 os.environ.get("LOCALAPPDATA", "")]
        for base in bases:
            if base:
                candidates += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                               os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    candidates += [shutil.which(n) or "" for n in ("msedge", "google-chrome", "chromium")]
    for exe in candidates:
        if exe and os.path.exists(exe):
            subprocess.Popen([exe, f"--app={url}", "--window-size=1320,860"])
            return True
    return False


def _wait_while_open(httpd) -> None:
    print(f"  {config.APP_NAME} is running. Close its window when you're done.")
    try:
        while time.time() - server.LAST_PING[0] < 45:
            time.sleep(3)
    except KeyboardInterrupt:
        pass
    httpd.shutdown()


def main() -> None:
    httpd, url = server.start()
    _log(f"Started {config.APP_VERSION} at {url} (launcher {LAUNCHER_VERSION}, "
         f"code from {Path(server.__file__).resolve().parent.parent})")
    if "--browser" not in sys.argv:
        try:
            import webview  # pywebview
        except ImportError:
            webview = None
            print("  The window helper (pywebview) isn't installed, so Hearthkeep is opening "
                  "in an Edge window.")
        if webview is not None:
            try:
                _log(f"Opening the window (pywebview {getattr(webview, '__version__', '?')})")
                opened = time.time()
                webview.create_window(config.APP_NAME, url, width=1320, height=860,
                                      min_size=(1000, 680), background_color="#FBF7F1")
                webview.start(private_mode=False,
                              storage_path=str(config.data_dir() / "window-data"))
                if server.HITS[0] == 0:
                    # The window closed without ever showing Hearthkeep: use Edge instead.
                    _log(f"The window closed after {time.time() - opened:.1f}s without loading; "
                         "opening in Edge instead")
                    raise RuntimeError("window never loaded")
                httpd.shutdown()
                return
            except Exception:  # noqa: BLE001
                _log("pywebview failed:\n" + traceback.format_exc())
                print("  The built-in window couldn't start, so Hearthkeep is opening in an "
                      "Edge window instead.")
                server.LAST_PING[0] = time.time()
    if not _app_window_browser(url):
        webbrowser.open(url)
    _wait_while_open(httpd)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        details = traceback.format_exc()
        _log("Crashed:\n" + details)
        print("\n  Something went wrong:\n")
        print(details)
        if getattr(sys, "frozen", False):
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0, "Hearthkeep couldn't start. Details are in Documents\\Hearthkeep\\"
                       "hearthkeep.log", "Hearthkeep", 0x10)
            except Exception:  # noqa: BLE001
                pass
        sys.exit(1)
