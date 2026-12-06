"""Delete moves mods to Set Aside, takes a script mod's files with it, and Undo brings them back."""
import os, sys, tempfile, unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_del_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, server, sorter  # noqa: E402


class Delete(unittest.TestCase):
    def setUp(self):
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        sims = TMP / "Sims 4"
        self.mods = sims / "Mods"
        (self.mods / "CAS" / "Someone").mkdir(parents=True, exist_ok=True)
        (self.mods / "Script Mods").mkdir(parents=True, exist_ok=True)
        config.save_settings({"sims_dir": str(sims), "guard_game_running": False})
        self.s = config.load_settings()
        for rel in ("CAS/Someone/Hair.package", "CAS/Someone/Dress.package",
                    "Script Mods/coolmod.ts4script", "Script Mods/coolmod.package", "Script Mods/coolmod.cfg",
                    "Script Mods/othermod.ts4script"):
            (self.mods / rel).write_bytes(b"x")

    def test_delete_package_and_undo(self):
        r = server.api_remove({"ids": ["CAS/Someone/Hair.package"]})
        self.assertEqual(r["count"], 1)
        self.assertFalse((self.mods / "CAS/Someone/Hair.package").exists())
        self.assertTrue((self.mods / "CAS/Someone/Dress.package").exists())
        aside = list(config.set_aside_dir().rglob("Hair.package"))
        self.assertEqual(len(aside), 1, "it's in Set Aside, not gone")
        sorter.undo(r["journal"], self.s)
        self.assertTrue((self.mods / "CAS/Someone/Hair.package").exists())

    def test_script_mod_takes_its_files(self):
        r = server.api_remove({"ids": ["Script Mods/coolmod.ts4script"]})
        self.assertEqual(r["count"], 3)
        for name in ("coolmod.ts4script", "coolmod.package", "coolmod.cfg"):
            self.assertFalse((self.mods / "Script Mods" / name).exists())
        self.assertTrue((self.mods / "Script Mods/othermod.ts4script").exists(), "other mods stay")
        sorter.undo(r["journal"], self.s)

    def test_checkup_deletes_only_that_file(self):
        r = server.api_remove({"ids": ["Script Mods/coolmod.package"], "with_group": False})
        self.assertEqual(r["count"], 1)
        self.assertTrue((self.mods / "Script Mods/coolmod.ts4script").exists())
        sorter.undo(r["journal"], self.s)

    def test_refuses_paths_outside_mods(self):
        outside = TMP / "precious.txt"
        outside.write_text("keep me")
        r = server.api_remove({"ids": ["../precious.txt"], "with_group": False})
        self.assertEqual(r["count"], 0)
        self.assertTrue(outside.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
