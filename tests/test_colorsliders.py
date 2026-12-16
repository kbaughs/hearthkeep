"""Color Sliders: its .dll is allowed, and all its files land together beside the script."""
import io, os, shutil, sys, tempfile, unittest, zipfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hk_cs_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import classify, config, scanner, server  # noqa: E402

NAMES = ["tyjokr_ColorSliders.ts4script", "tyjokr_ColorSliders.dll", "tyjokr_ColorSliders.package",
         "tyjokr_ColorSliders_CAS.package", "tyjokr_ColorSliders_Settings.cfg"]


def script_bytes():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("tyjokr_colorsliders/__init__.pyc", b"\x00" * 20)
    return b.getvalue()


def pkg_bytes():
    head = bytearray(96)
    head[0:4] = b"DBPF"
    head[4:8] = (2).to_bytes(4, "little")
    head[8:12] = (1).to_bytes(4, "little")
    return bytes(head)


def content(name):
    return script_bytes() if name.endswith(".ts4script") else pkg_bytes() if name.endswith(".package") \
        else b"MZ fake dll" if name.endswith(".dll") else b"cas_columns=2"


class ColorSliders(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP, ignore_errors=True)
        os.environ["HEARTHKEEP_HOME"] = str(TMP / "data")
        sims = TMP / "Sims 4"
        self.mods = sims / "Mods"
        self.mods.mkdir(parents=True)
        self.dl = TMP / "Downloads"
        self.dl.mkdir()
        config.save_settings({"sims_dir": str(sims), "inbox_dirs": [str(self.dl)],
                              "guard_game_running": False})

    def check_installed(self):
        folder = self.mods / "Script Mods"
        for n in NAMES:
            self.assertTrue((folder / n).exists(), f"{n} should be beside the script")
        scan = server.api_scan({})
        unsafe = [i for i in scan["issues"] if i["id"] == "danger"]
        self.assertFalse(unsafe, "the Color Sliders .dll is not reported as unsafe")
        lib = next(l for l in scan["libraries"] if l["id"] == "color_sliders")
        self.assertTrue(lib["installed"])

    def test_only_its_dll_is_trusted(self):
        self.assertEqual(classify.file_kind("tyjokr_ColorSliders.dll"), "companion")
        self.assertEqual(classify.file_kind("Some/Path/tyjokr_ColorSliders.dll"), "companion")
        self.assertEqual(classify.file_kind("ColorSliders_helper.dll"), "danger")
        self.assertEqual(classify.file_kind("tyjokr_ColorSliders.exe"), "danger")

    def test_loose_files_place_together(self):
        for n in NAMES:
            (self.dl / n).write_bytes(content(n))
        inbox = server.api_inbox({})
        self.assertEqual(len(inbox["items"]), 1, [i["name"] for i in inbox["items"]])
        item = inbox["items"][0]
        self.assertIn("color_sliders", item["helpers"])
        self.assertEqual(item["status"], "ready", item["warnings"])
        server.api_place({"ids": [item["id"]]})
        self.check_installed()
        self.assertEqual(list(self.dl.iterdir()), [], "nothing left behind in Downloads")

    def test_zip_places_together(self):
        with zipfile.ZipFile(self.dl / "ColorSliders_1.130.84.zip", "w") as z:
            for n in NAMES:
                z.writestr(f"Color Sliders/{n}", content(n))
        inbox = server.api_inbox({})
        item = inbox["items"][0]
        self.assertEqual(item["status"], "ready", item["warnings"])
        server.api_place({"ids": [item["id"]]})
        self.check_installed()


if __name__ == "__main__":
    unittest.main(verbosity=2)
