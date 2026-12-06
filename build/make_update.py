"""Package the app code as a small update, and write update.json and the release notes.

    python build/make_update.py 0.4.0 dist
"""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

REPO = "kbaughs/hearthkeep"
ROOT = Path(__file__).resolve().parent.parent


def main(version: str, out: str) -> None:
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    app_version = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', cfg).group(1)
    if app_version != version:
        sys.exit(f"Tag says {version} but app/config.py says {app_version}. Make them match.")
    launcher = int(re.search(r"LAUNCHER_VERSION\s*=\s*(\d+)", (ROOT / "Hearthkeep.py").read_text()).group(1))

    name = f"hearthkeep-code-{version}.zip"
    zpath = out_dir / name
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder in ("app", "ui"):
            for p in sorted((ROOT / folder).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    zf.write(p, p.relative_to(ROOT).as_posix())
    data = zpath.read_bytes()
    manifest = {
        "version": version,
        "url": f"https://github.com/{REPO}/releases/download/v{version}/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "min_launcher": launcher,
    }
    (out_dir / "update.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(version)}\b.*?$(.*?)(?=^## |\Z)", changelog, re.S | re.M)
    notes = (m.group(1).strip() if m else "See CHANGELOG.md.")
    notes += ("\n\n---\n**New to Hearthkeep?** Download **Hearthkeep-Setup-" + version +
              ".exe** below and run it.\n**Already have it?** Hearthkeep updates itself; "
              "open it and choose Update now.")
    (out_dir / "notes.md").write_text(notes, encoding="utf-8")
    print(f"{name}: {len(data):,} bytes, launcher {launcher}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
