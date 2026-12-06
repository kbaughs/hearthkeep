"""Run with:  python -m unittest discover tests"""
import io, os, sys, tempfile, time, unittest, zipfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_"))
os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import classify, config, dbpf, packs, scanner, sorter, troubleshoot  # noqa: E402

XML = b'<?xml version="1.0"?><I c="XmlInjector_Snippet" m="xml_injector.snippet"></I>'
LOT51 = b'<?xml version="1.0"?><I c="Thing" m="lot51_core.snippets"></I>'


def pkg(kind):
    if kind == "cas":
        return dbpf.build_package([(dbpf.T_CASP, b"x" * 100)])
    if kind == "bb":
        return dbpf.build_package([(dbpf.T_OBJDEF, b"o" * 50), (dbpf.T_COBJ, b"c" * 50)])
    if kind == "xml":
        return dbpf.build_package([(0x7DF2169C, XML)])
    if kind == "lot51":
        return dbpf.build_package([(0x7DF2169C, LOT51)], compress=False)
    if kind == "pose":
        return dbpf.build_package([(dbpf.T_CLIP, b"a" * 40)])


def script(paths):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for p, data in paths.items():
            z.writestr(p, data)
    return b.getvalue()


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sims = TMP / "The Sims 4"
        cls.mods = cls.sims / "Mods"
        cls.inbox = TMP / "Downloads"
        for d in (cls.mods, cls.inbox):
            d.mkdir(parents=True)
        (cls.sims / "GameVersion.txt").write_bytes(b"\x00\x00\x001.128.100.1020")
        config.save_settings({"sims_dir": str(cls.sims), "inbox_dirs": [str(cls.inbox)]})
        m = cls.mods
        (m / "Resource.cfg").write_text("Priority 500")
        (m / "Deep" / "Deeper").mkdir(parents=True)
        (m / "Deep" / "Deeper" / "too_deep.ts4script").write_bytes(script({"a.pyc": b"lot51_core"}))
        (m / "Deep" / "Deeper" / "too_deep.package").write_bytes(pkg("xml"))
        (m / "Creator_Hair.package").write_bytes(pkg("cas"))
        (m / "Creator_Hair copy.package").write_bytes(pkg("cas"))  # same bytes -> duplicate
        (m / "readme.txt").write_text("hi")
        (m / "virus.exe").write_bytes(b"MZ")
        (m / "Empty").mkdir()
        (m / "OldMod_v1.2.package").write_bytes(pkg("bb"))
        time.sleep(0.05)
        (m / "OldMod_v1.3.package").write_bytes(pkg("bb") + b"!")
        cls.settings = config.load_settings()

    def test_01_dbpf_and_categories(self):
        reg = classify.registry()
        for kind, cat in (("cas", "cas"), ("bb", "buildbuy"), ("xml", "gameplay"), ("pose", "poses")):
            info = dbpf.inspect_package(pkg(kind), classify.marker_words(reg))
            self.assertTrue(info.ok, info.error)
            self.assertEqual(classify.category_from_info(info, "x.package"), cat)
        info = dbpf.inspect_package(pkg("lot51"), classify.marker_words(reg))
        self.assertIn("lot51_core", info.markers)

    def test_02_names(self):
        self.assertEqual(classify.normalized_stem("LittleMsSam_Mod_v1.3.package"),
                         classify.normalized_stem("LittleMsSam_Mod_v1.4.package"))
        self.assertEqual(classify.guess_creator("[Simstrouble] Hair.package"), "Simstrouble")
        self.assertEqual(classify.file_kind("a.ts4script"), "script")
        self.assertEqual(classify.file_kind("lot.trayitem"), "tray")

    def test_03_scan_issues(self):
        r = scanner.scan(self.settings, config.load_state())
        ids = {i["id"]: i for i in r["issues"]}
        self.assertIn("Deep/Deeper/too_deep.ts4script", ids["script_too_deep"]["files"])
        self.assertIn("danger", ids)
        self.assertIn("junk", ids)
        self.assertIn("empty_dirs", ids)
        self.assertIn("duplicates", ids)
        self.assertIn("OldMod_v1.2.package", ids["old_versions"]["files"])
        self.assertIn("missing_xml_injector", ids)
        self.assertIn("missing_lot51_core", ids)
        self.assertEqual(r["patch"]["version"], "1.128.100.1020")

    def test_04_fix_and_undo(self):
        r = sorter.apply_fix("lift_scripts", ["Deep/Deeper/too_deep.ts4script"], self.settings)
        self.assertTrue((self.mods / "Script Mods" / "too_deep.ts4script").exists())
        self.assertTrue((self.mods / "Script Mods" / "too_deep.package").exists())
        sorter.undo(r["journal"])
        self.assertTrue((self.mods / "Deep" / "Deeper" / "too_deep.ts4script").exists())

    def test_05_inbox_sorting(self):
        ib = self.inbox
        with zipfile.ZipFile(ib / "CoolCreator_Better Careers v2.zip", "w") as z:
            z.writestr("Better Careers/coolcreator_careers.ts4script", script({"x.pyc": b"lot51_core"}))
            z.writestr("Better Careers/coolcreator_careers.package", pkg("xml"))
            z.writestr("Better Careers/README.txt", "read me")
            z.writestr("Better Careers/coolcreator_settings.cfg", "a=1")
        (ib / "Sammy_Sofa.package").write_bytes(pkg("bb"))
        (ib / "MyHouse.trayitem").write_bytes(b"tray")
        with zipfile.ZipFile(ib / "free_hair.zip", "w") as z:
            z.writestr("hair.package", pkg("cas"))
            z.writestr("hair.ts4script", script({"evil.pyc": b"subprocess urlopen"}))
        with zipfile.ZipFile(ib / "click_me.zip", "w") as z:
            z.writestr("download_link.txt", "http://bad")
        with zipfile.ZipFile(ib / "setup.zip", "w") as z:
            z.writestr("mod.package", pkg("cas"))
            z.writestr("install.exe", b"MZ")
        (ib / "notes.pdf").write_bytes(b"%PDF")

        box = sorter.list_inbox(self.settings)
        items = {i["name"]: i for i in box["items"]}
        self.assertNotIn("notes.pdf", items)
        careers = items["CoolCreator_Better Careers v2.zip"]
        self.assertEqual(careers["status"], "ready")
        self.assertEqual(careers["kind"], "script")
        for p in careers["placements"]:
            depth = len(Path(p["dest"]).relative_to(self.mods).parts) - 1
            self.assertLessEqual(depth, 1, p["dest"])
        self.assertTrue(any(n["name"] == "XML Injector" for n in careers["needs"]))
        self.assertEqual(items["Sammy_Sofa.package"]["category"], "buildbuy")
        self.assertIn("Build Buy", items["Sammy_Sofa.package"]["placements"][0]["rel"])
        self.assertTrue(items["MyHouse.trayitem"]["placements"][0]["rel"].startswith("Tray/"))
        self.assertEqual(items["free_hair.zip"]["status"], "held")
        self.assertEqual(items["click_me.zip"]["status"], "blocked")
        self.assertEqual(items["setup.zip"]["status"], "blocked")

        res = sorter.place([i["id"] for i in items.values()], self.settings)
        placed = {Path(p["id"]).name for p in res["placed"]}
        self.assertEqual(placed, {"CoolCreator_Better Careers v2.zip", "Sammy_Sofa.package", "MyHouse.trayitem"})
        sm = self.mods / "Script Mods"
        self.assertTrue((sm / "coolcreator_careers.ts4script").exists())
        self.assertTrue((sm / "coolcreator_settings.cfg").exists(), "config file travels with script")
        self.assertTrue((self.sims / "Tray" / "MyHouse.trayitem").exists())
        self.assertTrue((config.processed_dir() / "CoolCreator_Better Careers v2.zip").exists())

    def test_06_update_replaces_old(self):
        ib = self.inbox
        with zipfile.ZipFile(ib / "CoolCreator_Better Careers v3.zip", "w") as z:
            z.writestr("coolcreator_careers.ts4script", script({"x.pyc": b"new lot51_core"}))
            z.writestr("coolcreator_careers.package", pkg("xml") + b"new")
        st = config.load_state()
        st["mods"]["Script Mods/coolcreator_careers.package"] = {"url": "https://example.com", "tags": ["Careers"]}
        config.save_state(st)
        item = {i["name"]: i for i in sorter.list_inbox(self.settings)["items"]}["CoolCreator_Better Careers v3.zip"]
        self.assertTrue(item["is_update"])
        sorter.place([item["id"]], self.settings)
        folder = self.mods / "Script Mods"
        self.assertIn(b"new", (folder / "coolcreator_careers.package").read_bytes())
        rec = config.load_state()["mods"]["Script Mods/coolcreator_careers.package"]
        self.assertEqual(rec["status"], "updated")
        self.assertEqual(rec["tags"], ["Careers"], "notes and tags survive an update")
        self.assertTrue(any(config.set_aside_dir().rglob("coolcreator_careers.package")))

    def test_06b_variants_are_not_updates(self):
        """Creators often name different designs V1, V2...; they must sit side by side."""
        def casp(inst):
            import struct, zlib
            h = bytearray(96); h[0:4] = b"DBPF"; struct.pack_into("<II", h, 4, 2, 1)
            pay = b"earring" + bytes([inst]); st = zlib.compress(pay)
            idx = struct.pack("<I", 0) + struct.pack("<IIIIIIIHH", dbpf.T_CASP, 0, 0, inst, 96, len(st) | 0x80000000, len(pay), 0x5A42, 1)
            struct.pack_into("<I", h, 36, 1); struct.pack_into("<I", h, 44, len(idx)); struct.pack_into("<Q", h, 64, 96 + len(st))
            return bytes(h) + st + idx
        for v in (2, 1, 3):
            (self.inbox / f"Pralinesims_Earrings_Vista_V{v}.package").write_bytes(casp(100 + v))
            vista = [i for i in sorter.list_inbox(self.settings)["items"] if "Vista" in i["name"]]
            ids = [i["id"] for i in vista]
            self.assertFalse(vista[0]["is_update"], f"V{v} wrongly treated as an update")
            sorter.place(ids, self.settings)
        placed = sorted(p.name for p in self.mods.rglob("Pralinesims_Earrings_Vista_V*.package"))
        self.assertEqual(placed, ["Pralinesims_Earrings_Vista_V1.package", "Pralinesims_Earrings_Vista_V2.package",
                                  "Pralinesims_Earrings_Vista_V3.package"])
        # a real update of V2 (same item ID, new contents) does replace it
        (self.inbox / "Pralinesims_Earrings_Vista_V2.package").write_bytes(casp(102) + b"fixed")
        item = [i for i in sorter.list_inbox(self.settings)["items"] if "Vista" in i["name"]][0]
        self.assertTrue(item["is_update"])

    def test_07_pause_resume(self):
        # pausing one script in Script Mods takes its packages along (install group)
        sorter.pause(["Script Mods/coolcreator_careers.ts4script"], self.settings)
        self.assertFalse((self.mods / "Script Mods" / "coolcreator_careers.package").exists())
        sorter.resume([p["id"] for p in sorter.list_paused()], self.settings)
        self.assertTrue((self.mods / "Script Mods" / "coolcreator_careers.package").exists())
        sorter.pause_all_scripts(self.settings)
        self.assertFalse(list(self.mods.rglob("*.ts4script")))
        paused = sorter.list_paused()
        sorter.resume([p["id"] for p in paused], self.settings)
        self.assertTrue(list(self.mods.rglob("*.ts4script")))

    def test_08_patch_detection(self):
        st = config.load_state()
        scanner.scan(self.settings, st)
        (self.sims / "GameVersion.txt").write_bytes(b"\x00\x001.129.50.1010")
        os.utime(self.sims / "GameVersion.txt", (time.time() + 5, time.time() + 5))
        r = scanner.scan(self.settings, config.load_state())
        self.assertEqual(r["patch"]["previous"], "1.128.100.1020")
        self.assertGreater(r["stats"]["patch_checks"], 0)


    def test_09_requirements(self):
        st = config.load_state()
        st["mods"]["Creator_Hair.package"] = {"needs_packs": ["EP05"], "needs_mods": ["Nonexistent Mod", "OldMod"]}
        config.save_state(st)
        config.save_settings({"packs_mode": "manual", "owned_packs": ["EP01"]})
        r = scanner.scan(config.load_settings(), config.load_state())
        f = next(x for x in r["files"] if x["id"] == "Creator_Hair.package")
        self.assertEqual(f["unmet_packs"], ["EP05"])
        self.assertEqual(f["unmet_mods"], ["Nonexistent Mod"])
        self.assertIn("unmet_needs", {i["id"] for i in r["issues"]})
        config.save_settings({"packs_mode": "auto"})

    def test_10_packs_detect(self):
        game = TMP / "Game Install"
        for c in ("EP01", "GP04", "SP99"):
            (game / c).mkdir(parents=True)
            (game / c / "x.package").write_bytes(b"x")
        (game / "Data").mkdir()
        self.assertEqual(packs.detect(game), ["EP01", "GP04", "SP99"])
        o = packs.owned({"game_dir": str(game), "packs_mode": "auto"})
        self.assertTrue(o["known"])
        self.assertEqual(packs.label("EP05"), "Seasons")
        self.assertIn("SP99", packs.label("SP99"))

    def test_11_troubleshoot(self):
        s = self.settings
        (self.sims / "localthumbcache.package").write_bytes(b"x" * 100)
        (self.sims / "cache").mkdir(exist_ok=True)
        (self.sims / "cache" / "a.bin").write_bytes(b"y")
        (self.sims / "saves").mkdir(exist_ok=True)
        (self.sims / "saves" / "Slot_1.save").write_bytes(b"save")
        (self.sims / "lastException_123.txt").write_text(
            "<desyncdata>Error in Mods\\Script Mods\\coolcreator_careers.ts4script\\x.py</desyncdata>")
        b = troubleshoot.backup(s, ["mods", "saves"])
        self.assertTrue(b["ok"])
        with zipfile.ZipFile(b["path"]) as z:
            names = z.namelist()
        self.assertIn("saves/Slot_1.save", names)
        self.assertTrue(any(n.startswith("Mods/") for n in names))
        rep = troubleshoot.broken_scan(s)
        self.assertTrue(rep["logs"] and rep["logs"][0]["mods"], rep["logs"])
        self.assertTrue(troubleshoot.clear_cache(s)["removed"] >= 2)
        self.assertFalse((self.sims / "localthumbcache.package").exists())
        before = len(list(self.mods.iterdir()))
        r = troubleshoot.remove_all_mods(s)
        self.assertEqual([c.name for c in self.mods.iterdir()], ["Resource.cfg"])
        sorter.undo(r["journal"], s)
        self.assertEqual(len(list(self.mods.iterdir())), before)
        self.assertFalse(troubleshoot.delete_all_mods(s, "delete please")["ok"])

    def test_12_create_mods_folder(self):
        s = dict(self.settings, sims_dir=str(TMP / "Fresh" / "The Sims 4"))
        r = troubleshoot.create_mods_folder(s)
        self.assertTrue((TMP / "Fresh" / "The Sims 4" / "Mods" / "Resource.cfg").exists())
        self.assertTrue((TMP / "Fresh" / "The Sims 4" / "Mods" / "Script Mods").is_dir())
        self.assertTrue(troubleshoot.delete_all_mods(s, "DELETE")["ok"])
        self.assertEqual([c.name for c in (TMP / "Fresh" / "The Sims 4" / "Mods").iterdir()], ["Resource.cfg"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
