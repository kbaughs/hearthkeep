"""Organizer and duplicate finder tests. Run with: python -m unittest discover tests"""
import io, os, sys, tempfile, time, unittest, zipfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_tidy_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, dbpf, duplicates, organizer, sorter  # noqa: E402


def script():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a.pyc", b"x")
    return b.getvalue()


def _pkg(items):
    # build a package whose CASP/OBJ instances we control
    import struct, zlib
    header = bytearray(96); header[0:4] = b"DBPF"; struct.pack_into("<II", header, 4, 2, 1)
    body = bytearray(); index = bytearray(struct.pack("<I", 0))
    for rtype, inst in items:
        payload = b"p" * 30 + inst.to_bytes(4, "little")
        stored = zlib.compress(payload); off = 96 + len(body); body += stored
        index += struct.pack("<IIIIIIIHH", rtype, 0, 0, inst, off, len(stored) | 0x80000000, len(payload), 0x5A42, 1)
    struct.pack_into("<I", header, 36, len(items)); struct.pack_into("<I", header, 44, len(index))
    struct.pack_into("<Q", header, 64, 96 + len(body))
    return bytes(header) + bytes(body) + bytes(index)


class Tidy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        cls.sims = TMP / "The Sims 4"; cls.mods = cls.sims / "Mods"
        m = cls.mods; m.mkdir(parents=True)
        (TMP / "dl").mkdir()
        config.save_settings({"sims_dir": str(cls.sims), "inbox_dirs": [str(TMP / "dl")],
                              "guard_game_running": False})
        def w(rel, data, age=0):
            p = m / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
            t = time.time() - age; os.utime(p, (t, t))
        w("Resource.cfg", b"x")
        # a messy user folder with a script mod, its tuning, and some CC
        w("My Stuff/Kuttoe_Traits.ts4script", script())
        w("My Stuff/Kuttoe_Traits.package", dbpf.build_package([(0x7DF2169C, b'<?xml version="1.0"?><I/>')]))
        w("My Stuff/kuttoe_settings.cfg", b"a=1")
        w("My Stuff/Simstrouble_Hair.package", _pkg([(dbpf.T_CASP, 11)]))
        # loose files
        w("Felix_Chair.package", _pkg([(dbpf.T_OBJDEF, 21), (dbpf.T_COBJ, 21)]))
        w("readme.txt", b"hi")
        w("Lot.trayitem", b"t")
        # load-order folder
        w("!Overrides First/zz_default_eyes.package", _pkg([(dbpf.T_CASP, 31)]))
        # duplicates
        w("CAS/Ivy/Ivy_Top.package", _pkg([(dbpf.T_CASP, 41)]), age=900)
        w("CAS/Ivy/Ivy_Top copy.package", _pkg([(dbpf.T_CASP, 41)]), age=100)      # exact copy
        w("CAS/Okru_Ring_v1.package", _pkg([(dbpf.T_CASP, 51)]) + b"1", age=800)
        w("CAS/Okru_Ring_v2.package", _pkg([(dbpf.T_CASP, 51)]) + b"2", age=50)    # real update: same item
        w("CAS/Pralinesims_Earrings_Vista_V1.package", _pkg([(dbpf.T_CASP, 81)]), age=60)  # two designs,
        w("CAS/Pralinesims_Earrings_Vista_V2.package", _pkg([(dbpf.T_CASP, 82)]), age=30)  # not versions
        w("CAS/Sonya/Sonya_Dress.package", _pkg([(dbpf.T_CASP, 61)]) + b"old", age=700)
        w("CAS/Downloads2/dress_from_tumblr.package", _pkg([(dbpf.T_CASP, 61)]) + b"new", age=10)  # same item
        w("CAS/Merged_All_CC.package", _pkg([(dbpf.T_CASP, 71), (dbpf.T_CASP, 72), (dbpf.T_CASP, 73)]))
        w("CAS/Single_72.package", _pkg([(dbpf.T_CASP, 72)]))                         # partial overlap
        cls.s = config.load_settings()

    def test_1_plan(self):
        p = organizer.plan(self.s)
        units = {u["key"]: u for u in p["units"]}
        stuff = {Path(m["src"]).name: m["dst"] for m in units["My Stuff"]["moves"]}
        self.assertEqual(stuff["Kuttoe_Traits.ts4script"], "Mods/Script Mods/Kuttoe_Traits.ts4script")
        self.assertEqual(stuff["Kuttoe_Traits.package"], "Mods/Script Mods/Kuttoe_Traits.package")
        self.assertEqual(stuff["kuttoe_settings.cfg"], "Mods/Script Mods/kuttoe_settings.cfg")
        self.assertEqual(stuff["Simstrouble_Hair.package"], "Mods/CAS/Hair/Simstrouble/Simstrouble_Hair.package")
        loose = {Path(m["src"]).name: m["dst"] for m in units[""]["moves"]}
        self.assertEqual(loose["Felix_Chair.package"], "Mods/Build Buy/Felix/Felix_Chair.package")
        self.assertTrue(loose["Lot.trayitem"].startswith("Tray/"))
        self.assertTrue(loose["readme.txt"].startswith("Set Aside/"))
        self.assertFalse(units["!Overrides First"]["selected"])
        self.assertFalse([u for u in units if u.startswith("CAS")], "Hearthkeep's own folders are left alone")

    def test_2_apply_and_undo(self):
        r = organizer.apply(self.s, ["My Stuff", ""])
        self.assertGreater(r["moved"], 5)
        self.assertTrue((self.mods / "Script Mods" / "Kuttoe_Traits.ts4script").exists())
        self.assertFalse((self.mods / "My Stuff").exists(), "emptied folder removed")
        self.assertTrue((self.mods / "!Overrides First" / "zz_default_eyes.package").exists())
        self.assertTrue((self.mods / "Resource.cfg").exists())
        sorter.undo(r["journal"], self.s)
        self.assertTrue((self.mods / "My Stuff" / "Kuttoe_Traits.ts4script").exists())
        self.assertTrue((self.mods / "readme.txt").exists())

    def test_3_duplicates(self):
        res = duplicates.find(self.s)
        by_kind = {}
        for g in res["groups"]:
            by_kind.setdefault(g["kind"], []).append(g)
        ex = by_kind["exact"][0]
        # Identical files: keep the properly named one, not the newer "copy".
        self.assertEqual(ex["keep"]["name"], "Ivy_Top.package")
        self.assertEqual(ex["remove"][0]["name"], "Ivy_Top copy.package")
        self.assertEqual(len(by_kind["version"]), 1)
        ver = by_kind["version"][0]
        self.assertEqual(ver["keep"]["name"], "Okru_Ring_v2.package")
        flagged = {r["name"] for g in res["groups"] for r in g["remove"] + [g["keep"]]}
        self.assertNotIn("Pralinesims_Earrings_Vista_V1.package", flagged, "design variants are not duplicates")
        same = by_kind["same_item"][0]
        self.assertEqual(same["keep"]["name"], "dress_from_tumblr.package")
        self.assertEqual(same["remove"][0]["name"], "Sonya_Dress.package")
        ov = by_kind["overlap"][0]
        self.assertFalse(ov["ticked"])
        self.assertEqual(ov["keep"]["name"], "Merged_All_CC.package")
        ticked = [r["id"] for g in res["groups"] if g["ticked"] for r in g["remove"]]
        out = duplicates.set_aside(self.s, ticked)
        self.assertEqual(out["count"], 3)
        self.assertFalse((self.mods / "CAS/Ivy/Ivy_Top copy.package").exists())
        self.assertTrue((self.mods / "CAS/Ivy/Ivy_Top.package").exists())
        self.assertTrue((self.mods / "CAS/Merged_All_CC.package").exists())
        info = duplicates.set_aside_info()
        self.assertGreaterEqual(info["files"], 3)
        e = duplicates.empty_set_aside()
        self.assertEqual(duplicates.set_aside_info()["files"], 0)
        self.assertEqual(e["deleted"], info["files"])


    def test_4_ranking_ties(self):
        from app.duplicates import _rank
        same = 1000.0
        r = _rank([{"name": "Mod_v1.9.package", "mtime": same}, {"name": "Mod_v1.10.package", "mtime": same}])
        self.assertEqual(r[0]["name"], "Mod_v1.10.package")
        r = _rank([{"name": "Hair - Copy.package", "mtime": same}, {"name": "Hair.package", "mtime": same}])
        self.assertEqual(r[0]["name"], "Hair.package")
        r = _rank([{"name": "Hair.package", "mtime": same}, {"name": "Hair_new.package", "mtime": same + 3600}])
        self.assertEqual(r[0]["name"], "Hair_new.package")


if __name__ == "__main__":
    unittest.main(verbosity=2)
