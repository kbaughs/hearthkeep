"""Recovery: Hearthkeep pointed at a second Sims 4 folder the game doesn't use,
and design variants (V1, V2) were set aside as if they were old versions."""
import io, os, struct, sys, tempfile, unittest, zipfile, zlib
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_rec_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, dbpf, recovery, scanner, sorter  # noqa: E402


def casp(inst, extra=b""):
    h = bytearray(96); h[0:4] = b"DBPF"; struct.pack_into("<II", h, 4, 2, 1)
    pay = b"cc" + inst.to_bytes(4, "little") + extra; st = zlib.compress(pay)
    idx = struct.pack("<I", 0) + struct.pack("<IIIIIIIHH", dbpf.T_CASP, 0, 0, inst, 96, len(st) | 0x80000000, len(pay), 0x5A42, 1)
    struct.pack_into("<I", h, 36, 1); struct.pack_into("<I", h, 44, len(idx)); struct.pack_into("<Q", h, 64, 96 + len(st))
    return bytes(h) + st + idx


def tuning(insts):
    h = bytearray(96); h[0:4] = b"DBPF"; struct.pack_into("<II", h, 4, 2, 1); body = bytearray(); idx = bytearray(struct.pack("<I", 0))
    for i in insts:
        pay = b'<?xml version="1.0"?><I/>' + bytes([i]); st = zlib.compress(pay); off = 96 + len(body); body += st
        idx += struct.pack("<IIIIIIIHH", 0x7DF2169C, 0, 0, i, off, len(st) | 0x80000000, len(pay), 0x5A42, 1)
    struct.pack_into("<I", h, 36, len(insts)); struct.pack_into("<I", h, 44, len(idx)); struct.pack_into("<Q", h, 64, 96 + len(body))
    return bytes(h) + bytes(body) + bytes(idx)


def script():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("kuttoe_spa/__init__.pyc", b"x")
    return b.getvalue()


def w(p, data):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Windows finds the home folder through USERPROFILE, everything else through HOME
        cls.old_env = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(TMP / "home")
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "home" / "OneDrive" / "Documents" / "Hearthkeep")
        home = TMP / "home"
        cls.wrong = home / "Documents" / "Electronic Arts" / "The Sims 4"
        cls.right = home / "OneDrive" / "Documents" / "Electronic Arts" / "The Sims 4"
        # the real game folder: saves, an existing Mods
        w(cls.right / "saves" / "Slot_00000001.save", b"save")
        w(cls.right / "GameVersion.txt", b"1.129")
        w(cls.right / "Mods" / "Resource.cfg", b"x")
        w(cls.right / "Mods" / "CAS" / "Ivy" / "Ivy_Top.package", casp(500))
        # the wrong folder Hearthkeep used: no saves, CC placed there
        m = cls.wrong / "Mods"
        w(m / "CAS" / "Twistedcat" / "Twistedcat_Heidi_Hair.package", casp(601))
        w(m / "CAS" / "Pralinesims" / "Pralinesims_Earrings_Vista_V1.package", casp(701))
        w(m / "CAS" / "Ivy" / "Ivy_Top.package", casp(500))                     # identical copy
        w(m / "Script Mods" / "kuttoe_spa.ts4script", script())
        w(m / "Script Mods" / "kuttoe_spa.package", tuning([1, 2, 3]))
        w(m / "Script Mods" / "kuttoe_spa.cfg", b"a=1")
        (TMP / "home" / "Downloads").mkdir(parents=True)
        config.save_settings({"sims_dir": str(cls.wrong), "guard_game_running": False,
                              "inbox_dirs": [str(TMP / "home" / "Downloads")]})
        # Set Aside: a design variant set aside by the bug, and a genuine old version
        aside = config.set_aside_dir()
        w(aside / "Replaced 2026-11-28 19.43.56" / "Pralinesims_Earrings_Vista_V2.package", casp(702))
        w(aside / "Replaced 2026-11-28 19.44.00" / "Ivy_Top.package", casp(500, b"old"))
        w(aside / "Rejected downloads 2026-11-26" / "Skin.package", casp(900))

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_1_wrong_folder_is_flagged(self):
        r = scanner.scan(config.load_settings(), config.load_state())
        ids = {i["id"]: i for i in r["issues"]}
        self.assertIn("wrong_sims_folder", ids)
        self.assertEqual(Path(ids["wrong_sims_folder"]["path"]), self.right)
        self.assertFalse([i for i in r["issues"] if i["id"] == "other_mods_folder"],
                         "never offer to pull mods out of the folder the game uses")

    def test_2_switch_and_bring_over(self):
        config.save_settings({"sims_dir": str(self.right)})
        s = config.load_settings()
        r = scanner.scan(s, config.load_state())
        other = [i for i in r["issues"] if i["id"] == "other_mods_folder"]
        self.assertTrue(other and Path(other[0]["path"]) == self.wrong / "Mods")
        plan = recovery.plan_import(s, str(self.wrong / "Mods"))
        self.assertEqual(plan["counts"].get("installed"), 1, "identical Ivy_Top is left")
        res = recovery.apply_import(s, str(self.wrong / "Mods"))
        rm = self.right / "Mods"
        self.assertTrue((rm / "CAS" / "Hair" / "Twistedcat" / "Twistedcat_Heidi_Hair.package").exists())
        self.assertTrue((rm / "CAS" / "Accessories" / "Pralinesims" / "Pralinesims_Earrings_Vista_V1.package").exists())
        for f in ("kuttoe_spa.ts4script", "kuttoe_spa.package", "kuttoe_spa.cfg"):
            self.assertTrue((rm / "Script Mods" / f).exists(), f)
        self.assertTrue((self.wrong / "Mods" / "CAS" / "Ivy" / "Ivy_Top.package").exists())
        self.assertFalse((self.wrong / "Mods" / "Script Mods").exists(), "emptied folders removed")
        self.__class__.import_journal = res["journal"]

    def test_3_set_aside_suggestions(self):
        s = config.load_settings()
        lst = recovery.list_set_aside(s)
        files = {f["name"]: f for b in lst["batches"] for f in b["files"]}
        self.assertTrue(files["Pralinesims_Earrings_Vista_V2.package"]["ticked"], "variant set aside by mistake")
        self.assertFalse(files["Ivy_Top.package"]["ticked"], "genuine older version stays")
        self.assertFalse(files["Skin.package"]["ticked"], "the player's own choice stays")

    def test_4_restore(self):
        s = config.load_settings()
        lst = recovery.list_set_aside(s)
        ticked = [f["path"] for b in lst["batches"] for f in b["files"] if f["ticked"]]
        r = recovery.restore(s, ticked)
        self.assertEqual(r["restored"], 1)
        rm = self.right / "Mods"
        acc = rm / "CAS" / "Accessories" / "Pralinesims"
        self.assertTrue((acc / "Pralinesims_Earrings_Vista_V1.package").exists())
        self.assertTrue((acc / "Pralinesims_Earrings_Vista_V2.package").exists())
        sorter.undo(r["journal"], s)
        self.assertFalse((acc / "Pralinesims_Earrings_Vista_V2.package").exists())
        self.assertTrue(any(config.set_aside_dir().rglob("Pralinesims_Earrings_Vista_V2.package")))

    def test_5_undo_bring_over(self):
        s = config.load_settings()
        sorter.undo(self.import_journal, s)
        self.assertTrue((self.wrong / "Mods" / "Script Mods" / "kuttoe_spa.ts4script").exists())
        self.assertFalse((self.right / "Mods" / "Script Mods" / "kuttoe_spa.ts4script").exists())

    def test_6_refuses_current_mods(self):
        s = config.load_settings()
        with self.assertRaises(ValueError):
            recovery.plan_import(s, str(self.right / "Mods"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
