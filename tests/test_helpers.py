"""Pressing Update on a helper mod: the new download is recognised, swapped in, the old one set aside."""
import io, os, sys, tempfile, unittest, zipfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_help_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import classify, config, server, sorter  # noqa: E402


def script(version):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xml_injector/__init__.pyc", b"\x00" * 16 + version.encode())
        z.writestr("xml_injector/snippets.pyc", b"\x00" * 16 + version.encode() * 3)
    return b.getvalue()


class Helpers(unittest.TestCase):
    def setUp(self):
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        sims = TMP / "Sims 4"
        self.mods = sims / "Mods"
        (self.mods / "Script Mods").mkdir(parents=True, exist_ok=True)
        self.dl = TMP / "Downloads"
        self.dl.mkdir(exist_ok=True)
        config.save_settings({"sims_dir": str(sims), "inbox_dirs": [str(self.dl)],
                              "guard_game_running": False, "auto_sort": False})
        (self.mods / "Script Mods" / "XmlInjector_Script_v4.2.ts4script").write_bytes(script("4.2"))

    def test_names_find_helpers(self):
        reg = classify.registry("")
        self.assertEqual(server.helpers_in(["XmlInjector_Script_v4.3.ts4script"], reg), ["xml_injector"])
        self.assertIn("mccc", server.helpers_in(["MCCC_2026.12.0.zip"], reg))
        self.assertIn("better_exceptions", server.helpers_in(["Tmex-BetterExceptions.ts4script"], reg))
        self.assertEqual(server.helpers_in(["Twistedcat_Heidi_Hair.package"], reg), [])

    def test_update_flow(self):
        server.api_helper_wait({"lib": "xml_injector"})
        scan = server.api_scan({})
        lib = next(l for l in scan["libraries"] if l["id"] == "xml_injector")
        self.assertTrue(lib["waiting_since"])
        (self.dl / "XmlInjector_Script_v4.3.ts4script").write_bytes(script("4.3"))
        inbox = server.api_inbox({})
        item = next(i for i in inbox["items"] if "4.3" in i["name"])
        self.assertEqual(item["helpers"], ["xml_injector"])
        self.assertEqual(item["status"], "ready", item.get("warnings"))
        self.assertTrue(item["is_update"], "recognised as a newer XML Injector")
        server.api_place({"ids": [item["id"]]})
        server.api_helper_done({"libs": ["xml_injector"]})
        names = [p.name for p in (self.mods / "Script Mods").iterdir()]
        self.assertIn("XmlInjector_Script_v4.3.ts4script", names)
        self.assertNotIn("XmlInjector_Script_v4.2.ts4script", names, "old version set aside")
        self.assertTrue(list(config.set_aside_dir().rglob("XmlInjector_Script_v4.2.ts4script")))
        lib = next(l for l in server.api_scan({})["libraries"] if l["id"] == "xml_injector")
        self.assertFalse(lib["waiting_since"])
        self.assertTrue(lib["updated_at"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
