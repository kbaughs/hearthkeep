"""The updater installs a verified code update and refuses a tampered one."""
import hashlib, io, json, os, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, updater  # noqa: E402


def code_zip(version):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("app/__init__.py", "")
        z.writestr("app/config.py", f'APP_VERSION = "{version}"\n')
        z.writestr("ui/index.html", "<html></html>")
    return b.getvalue()


class Updater(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hk_upd_")
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp})
        self.env.start()
        sys.frozen = True
        sys.modules["__main__"].LAUNCHER_VERSION = 1

    def tearDown(self):
        self.env.stop()
        del sys.frozen

    def fake_github(self, version, data, sha=None, min_launcher=1, url=None):
        url = url or f"{updater.ALLOWED_PREFIX}v{version}/hearthkeep-code-{version}.zip"
        manifest = {"version": version, "url": url, "sha256": sha or hashlib.sha256(data).hexdigest(),
                    "size": len(data), "min_launcher": min_launcher}
        rel = {"tag_name": f"v{version}", "body": "New things", "html_url": "https://github.com/x",
               "assets": [{"name": "update.json", "browser_download_url": updater.ALLOWED_PREFIX + "update.json"},
                          {"name": f"Hearthkeep-Setup-{version}.exe", "browser_download_url": "https://github.com/setup.exe"}]}

        def get(u, limit=0):
            if u == updater.API_LATEST:
                return json.dumps(rel).encode()
            if u.endswith("update.json"):
                return json.dumps(manifest).encode()
            return data
        return mock.patch.object(updater, "_get", side_effect=get)

    def test_installs_verified_update(self):
        with self.fake_github("99.1.0", code_zip("99.1.0")):
            info = updater.check()
            self.assertTrue(info["available"])
            self.assertEqual(info["kind"], "code")
            r = updater.install()
        self.assertTrue(r["ok"], r)
        root = Path(self.tmp) / "Hearthkeep" / "code"
        self.assertEqual((root / "current.txt").read_text(), "99.1.0")
        self.assertTrue((root / "99.1.0" / "app" / "__init__.py").exists())

    def test_refuses_bad_checksum(self):
        with self.fake_github("99.2.0", code_zip("99.2.0"), sha="0" * 64):
            r = updater.install()
        self.assertFalse(r["ok"])
        self.assertIn("checksum", r["error"])

    def test_refuses_links_from_elsewhere(self):
        with self.fake_github("99.3.0", code_zip("99.3.0"), url="https://example.com/evil.zip"):
            r = updater.install()
        self.assertFalse(r["ok"])

    def test_needs_full_installer_for_new_launcher(self):
        with self.fake_github("99.4.0", code_zip("99.4.0"), min_launcher=5):
            self.assertEqual(updater.check()["kind"], "full")

    def test_no_update_when_current(self):
        with self.fake_github(config.APP_VERSION, code_zip(config.APP_VERSION)):
            self.assertFalse(updater.check()["available"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
