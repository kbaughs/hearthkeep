"""The .exe launcher picks the newest working code and falls back when an update is broken."""
import os, shutil, subprocess, sys, tempfile, textwrap, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROBE = textwrap.dedent('''
    import sys, runpy
    sys.frozen = True
    sys._MEIPASS = {meipass!r}
    sys.path.append({root!r})   # hk_deps lives here; the real .exe has it built in
    sys.argv = ["Hearthkeep.py"]
    g = runpy.run_path({launcher!r}, run_name="launcher_probe")
    print("LOADED", g["config"].APP_VERSION, g["config"].__file__, file=sys.__stdout__)
''')


class Launcher(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hk_launch_"))
        self.bundle = self.tmp / "bundle"
        for folder in ("app", "ui"):
            shutil.copytree(ROOT / folder, self.bundle / "code" / folder,
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.local = self.tmp / "local"
        self.updates = self.local / "Hearthkeep" / "code"
        self.updates.mkdir(parents=True)

    def make_update(self, version, broken=False):
        d = self.updates / version
        shutil.copytree(self.bundle / "code", d)
        cfg = d / "app" / "config.py"
        text = cfg.read_text(encoding="utf-8")
        import re
        text = re.sub(r'APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"', text)
        if broken:
            text += "\nraise RuntimeError('broken update')\n"
        cfg.write_text(text, encoding="utf-8")
        (self.updates / "current.txt").write_text(version)

    def run_probe(self):
        env = dict(os.environ, LOCALAPPDATA=str(self.local), HEARTHKEEP_HOME=str(self.tmp / "data"))
        code = PROBE.format(meipass=str(self.bundle), launcher=str(ROOT / "Hearthkeep.py"), root=str(ROOT))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                             cwd=str(self.tmp), timeout=60)
        line = next((l for l in out.stdout.splitlines() if l.startswith("LOADED")), "")
        self.assertTrue(line, out.stdout + out.stderr)
        return line

    def test_uses_bundled_code_without_update(self):
        self.assertIn(str(self.bundle), self.run_probe())

    def test_uses_newer_update(self):
        self.make_update("99.0.0")
        line = self.run_probe()
        self.assertIn("99.0.0", line)
        self.assertIn(str(self.updates), line)

    def test_falls_back_when_update_is_broken(self):
        self.make_update("99.0.0", broken=True)
        line = self.run_probe()
        self.assertIn(str(self.bundle), line)
        self.assertEqual((self.updates / "bad.txt").read_text(), "99.0.0")
        self.assertIn(str(self.bundle), self.run_probe(), "doesn't retry a known-bad update")


if __name__ == "__main__":
    unittest.main(verbosity=2)
