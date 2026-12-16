"""Sorting rules, built from the mistakes found in a real 3,400-mod folder."""
import os, struct, sys, tempfile, unittest, zlib
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_sort_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, dbpf, organizer, sorter, sorting  # noqa: E402


def utf16name(n):
    raw = n.encode("utf-16-be")
    return bytes([len(raw)]) if len(raw) < 128 else bytes([(len(raw) & 0x7F) | 0x80, len(raw) >> 7])


def pkg(resources):
    """resources: list of (type, instance, payload)"""
    h = bytearray(96); h[0:4] = b"DBPF"; struct.pack_into("<II", h, 4, 2, 1); body = bytearray(); idx = bytearray(struct.pack("<I", 0))
    for t, inst, pay in resources:
        st = zlib.compress(pay); off = 96 + len(body); body += st
        idx += struct.pack("<IIIIIIIHH", t, 0, 0, inst, off, len(st) | 0x80000000, len(pay), 0x5A42, 1)
    struct.pack_into("<I", h, 36, len(resources)); struct.pack_into("<I", h, 44, len(idx)); struct.pack_into("<Q", h, 64, 96 + len(body))
    return bytes(h) + bytes(body) + bytes(idx)


def casp(inst, name):
    raw = name.encode("utf-16-be")
    body = struct.pack("<III", 0x34, 0, 0) + bytes([len(raw)]) + raw + b"\0" * 20
    return pkg([(dbpf.T_CASP, inst, body)])


XML = b'<?xml version="1.0"?><I/>'


class Sorting(unittest.TestCase):
    def test_career_with_uniforms_is_gameplay(self):
        # Real counts from midnitetech_Career_Banking: 5 CAS parts, 132 tuning, 75 SimData
        career = dbpf.PackageInfo(type_counts={dbpf.T_CASP: 5, dbpf.T_SIMDATA: 75}, tuning_count=132)
        self.assertEqual(sorting.classify(career, "midnitetech_Career_Banking.package"), ("gameplay", ""))
        outfit = dbpf.PackageInfo(type_counts={dbpf.T_CASP: 6, dbpf.T_SIMDATA: 2}, tuning_count=1,
                                  cas_names=["Creator_yfTop_Sweater"])
        self.assertEqual(sorting.classify(outfit, "Creator_Sweater.package")[0], "cas")

    def test_classify(self):
        cases = {
            "Pralinesims_Blush_N73_Purpose.package": (casp(1, "Pralinesims_yfMakeupBlush_Pink"), ("cas", "makeup")),
            "Twistedcat_Heidi.package": (casp(2, "Twistedcat_yfHair_Heidi"), ("cas", "hair")),
            "BackTrack_Jeans(Shoetie)ACC.package": (casp(3, "BackTrack_fCharmed_Jeans(Shoetie)ACC"), ("cas", "accessories")),
            "Madlen Angelo Boots (Toddler).package": (casp(4, "Madlen_ Angelo Boots_Flower"), ("cas", "shoes")),
            "Ice-Cream_LipSlider.package": (pkg([(dbpf.T_BGEO, 5, b"b"), (dbpf.T_SMOD, 5, b"s")]), ("cas", "sliders")),
            "NSW FEMALE NOSE PRESET N34.package": (pkg([(dbpf.T_CASPRESET, 6, b"p")]), ("cas", "sliders")),
            "Pierisim_panneling.package": (pkg([(dbpf.T_WALL, 7, b"w"), (0x00B2D882, 7, b"t")]), ("buildbuy", "")),
            "PandaSama_sleeping_mat.package": (pkg([(dbpf.T_OBJDEF, 8, b"o"), (dbpf.T_COBJ, 8, b"c"), (dbpf.T_CLIP, 8, b"a"), (0x7DF2169C, 8, XML)]), ("buildbuy", "")),
            "simkatu_read_in_bed.package": (pkg([(dbpf.T_CLIP, i, b"a") for i in range(9, 14)] + [(dbpf.T_COBJ, 9, b"c")] + [(0x7DF2169C, i, XML) for i in range(20, 26)]), ("gameplay", "")),
            "pinkishwrld plumbob.package": (pkg([(0x00B2D882, 30, b"t")]), ("overrides", "")),
            "[NSW] NON DEFAULT EYE COLORS N1.package": (casp(31, "NSW_yuEyes_N1"), ("cas", "skin")),
            "[Madlen] Noelle Shoes (Default Height).package": (casp(32, "Madlen_yfShoes_Noelle"), ("cas", "shoes")),
            "HARRIE_Fridge_Default.package": (pkg([(dbpf.T_OBJDEF, 33, b"o")]), ("overrides", "")),
            "Some_Pose_Pack.package": (pkg([(dbpf.T_CLIP, i, b"a") for i in range(40, 45)] + [(0x7DF2169C, 40, XML)]), ("poses", "")),
        }
        for name, (data, want) in cases.items():
            got = sorting.classify(dbpf.inspect_package(data, []), name)
            self.assertEqual(got, want, name)

    def test_creators(self):
        known = {"madlen": "Madlen"}
        info = dbpf.inspect_package(casp(1, "Copyright_of_CarollDesign_2024"), [])
        self.assertEqual(sorting.creator("CarollDesign Tattoo 35 HQ.package", info), "CarollDesign")
        cases = {
            "(busra-tr) Mocha Outfit.package": "busra-tr",
            "simkoosAutumnalCottageJumperCU.package": "simkoos",
            "ts4h - havaianas [child].package": "ts4h",
            "Madlen Lucille Boots (Child).package": "Madlen",
            "TØMMERAAS_c_AvaDress_96.package": "TØMMERAAS",
            "[CAMUFLAJE - La Dolce Vita - Top.package": "CAMUFLAJE",
            "SonyaSims 352 Hair Countless.package": "SonyaSims",
            "ShimrodUINormalSimPicture_V2.package": "Shimrod",
            "Petit Trianon salon center.package": "",
        }
        for name, want in cases.items():
            self.assertEqual(sorting.creator(name, None, known), want, name)

    def test_rules_and_resort(self):
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        sims = TMP / "The Sims 4"; mods = sims / "Mods"
        (TMP / "dl").mkdir(parents=True, exist_ok=True)
        def w(rel, data):
            p = mods / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        w("Resource.cfg", b"x")
        w("CAS/Pralinesims/Pralinesims_Earrings_Vista_V1.package", casp(101, "Pralinesims_yfAcc_EarVista"))
        w("CAS/Twistedcat/Twistedcat_Heidi_Hair.package", casp(102, "Twistedcat_yfHair_Heidi"))
        w("Poses & Animations/Pralinesims/Pralinesims_Blush_N73_Purpose.package", casp(103, "Pralinesims_yfMakeupBlush"))
        w("Unsorted/Ice/Ice-Cream_LipSlider.package", pkg([(dbpf.T_BGEO, 104, b"b")]))
        w("Overrides & Defaults/![MB] Default feet.package", casp(105, "MB_yuSkin_Feet"))
        config.save_settings({"sims_dir": str(sims), "inbox_dirs": [str(TMP / "dl")], "guard_game_running": False,
                              "sort_rules": [{"match": "name", "text": "piercing", "folder": "CAS/Piercings"}]})
        s = config.load_settings()
        # without re-sorting, only Unsorted is looked at
        p = organizer.plan(s)
        moved = {m["src"]: m["dst"] for u in p["units"] for m in u["moves"]}
        self.assertEqual(moved, {"Unsorted/Ice/Ice-Cream_LipSlider.package": "Mods/CAS/Sliders & Presets/Ice/Ice-Cream_LipSlider.package"})
        p = organizer.plan(s, include_managed=True)
        moved = {m["src"]: m["dst"] for u in p["units"] for m in u["moves"]}
        self.assertEqual(moved["CAS/Pralinesims/Pralinesims_Earrings_Vista_V1.package"],
                         "Mods/CAS/Accessories/Pralinesims/Pralinesims_Earrings_Vista_V1.package")
        self.assertEqual(moved["Poses & Animations/Pralinesims/Pralinesims_Blush_N73_Purpose.package"],
                         "Mods/CAS/Makeup/Pralinesims/Pralinesims_Blush_N73_Purpose.package")
        self.assertNotIn("Overrides & Defaults/![MB] Default feet.package", moved, "! files keep their place")
        keys = {u["key"] for u in p["units"]}
        self.assertIn("CAS/Pralinesims", keys, "each creator folder can be ticked on its own")
        r = organizer.apply(s, [u["key"] for u in p["units"]], include_managed=True)
        self.assertTrue((mods / "CAS/Hair/Twistedcat/Twistedcat_Heidi_Hair.package").exists())
        self.assertFalse((mods / "Poses & Animations/Pralinesims").exists())
        sorter.undo(r["journal"], s)
        self.assertTrue((mods / "CAS/Twistedcat/Twistedcat_Heidi_Hair.package").exists())
        # a rule beats the automatic choice
        self.assertEqual(str(sorting.package_folder(s, "cas", "accessories", "Pralinesims", "Pralinesims_Piercing_Nose.package")),
                         str(Path("CAS/Piercings")))


    def test_zz_keep_bulk_and_move(self):
        from app import scanner, server
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        s = config.load_settings()
        mods = config.mods_dir(s)
        (mods / "readme.txt").write_text("needed by a mod")
        (mods / "notes.txt").write_text("clutter")
        r = scanner.scan(s, config.load_state())
        junk = next(i for i in r["issues"] if i["id"] == "junk")
        self.assertIn("readme.txt", junk["files"])
        server.api_keep_files({"issue": "junk", "files": ["readme.txt"]})
        r = scanner.scan(s, config.load_state())
        junk = next(i for i in r["issues"] if i["id"] == "junk")
        self.assertEqual(junk["files"], ["notes.txt"], "marked safe for this check only")
        server.api_keep_files({"issue": "junk", "files": ["notes.txt"]})
        r = scanner.scan(s, config.load_state())
        self.assertNotIn("junk", {i["id"] for i in r["issues"]}, "a check with nothing left disappears")
        server.api_unkeep({"issue": "junk", "files": ["notes.txt"]})
        server.api_hide_check({"issue": "junk"})
        r = scanner.scan(config.load_settings(), config.load_state())
        self.assertNotIn("junk", {i["id"] for i in r["issues"]})
        self.assertIn("junk", {h["id"] for h in r["hidden_checks"]})
        server.api_hide_check({"issue": "junk", "show": True})
        # bulk: mark several as updated and tag them
        ids = ["CAS/Twistedcat/Twistedcat_Heidi_Hair.package", "CAS/Pralinesims/Pralinesims_Earrings_Vista_V1.package"]
        server.api_bulk_mod({"ids": ids, "status": "updated", "add_tags": ["Favorites"], "keep": True})
        st = config.load_state()["mods"]
        self.assertTrue(all(st[i]["status"] == "updated" and "Favorites" in st[i]["tags"] and st[i]["keep"] for i in ids))
        # move to a folder and remember it; tags travel with the file
        res = server.api_move_to({"ids": [ids[1]], "folder": "CAS/Earrings", "remember": {"match": "creator", "text": "Pralinesims"}})
        self.assertEqual(res["moved"], 1)
        self.assertIn("Favorites", config.load_state()["mods"]["CAS/Earrings/Pralinesims_Earrings_Vista_V1.package"]["tags"])
        self.assertEqual(sorting.rule_for(config.load_settings(), "anything.package", "Pralinesims"), "CAS/Earrings")


if __name__ == "__main__":
    unittest.main(verbosity=2)
