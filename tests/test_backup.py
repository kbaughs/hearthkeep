"""Quick backups copy only what changed and keep removed mods."""
import os, sys, tempfile, time, unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_bak_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import backup, config  # noqa: E402


class QuickBackup(unittest.TestCase):
    def test_copies_only_changes(self):
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        sims = TMP / "Sims 4"
        mods = sims / "Mods"
        (mods / "CAS").mkdir(parents=True)
        (mods / "CAS" / "a.package").write_bytes(b"a" * 100)
        (mods / "CAS" / "b.package").write_bytes(b"b" * 200)
        config.save_settings({"sims_dir": str(sims), "backup_dir": str(TMP / "Backups")})
        s = config.load_settings()

        r = backup.run(s)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["copied"], 2)
        root = TMP / "Backups"
        self.assertEqual((root / "Mods/CAS/a.package").read_bytes(), b"a" * 100)

        r = backup.run(s)
        self.assertEqual(r["copied"], 0, "nothing changed, nothing copied")

        (mods / "CAS" / "c.package").write_bytes(b"c" * 50)
        (mods / "CAS" / "b.package").unlink()
        time.sleep(1.1)
        (mods / "CAS" / "a.package").write_bytes(b"A" * 101)
        r = backup.run(s)
        self.assertEqual(r["copied"], 2, "the new file and the changed one")
        self.assertEqual(r["removed"], 1)
        self.assertFalse((root / "Mods/CAS/b.package").exists(), "main copy matches Mods")
        kept = list((root / backup.REMOVED).rglob("b.package"))
        self.assertEqual(len(kept), 1, "removed mod is kept, not thrown away")
        self.assertEqual((root / "Mods/CAS/a.package").read_bytes(), b"A" * 101)
        self.assertFalse(list(root.rglob("*.hkpart")))
        self.assertEqual(config.load_state()["last_backup"]["files"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
