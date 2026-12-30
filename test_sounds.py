"""Use filename fixtures only. No audio is needed for reference replacement."""

import json, os, tempfile, unittest, zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from main import QApplication, Window
from importer import Project, DROP, xml
from sounds import ROLE

SOURCE = "sound common.rockHigh.mp3"
TARGET = "sound common.rockMain.mp3"


class SoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "_ASSETS").mkdir()
        (root / "_SAVED").mkdir()
        (root / "_ASSETS/local.mp3").touch()
        (root / "_SAVED/database.json").write_text(
            json.dumps(
                dict(
                    version="2.1.0",
                    movies=[],
                    assets=[
                        dict(
                            id="local.mp3",
                            type="sound",
                            subtype="voiceover",
                            title="Test voice",
                        )
                    ],
                )
            )
        )
        self.folder = root / "store/common/sound"
        self.folder.mkdir(parents=True)
        for name in (
            "rockMain.mp3",
            "rockMain.swf",
            "rock_crash.mp3",
            "extra.mp3",
            "unrelated.png",
        ):
            (self.folder / name).touch()
        (self.folder.parent / "theme.xml").write_text("""<theme>
          <sound id="rockMain.swf" name="Rock &amp; Roll" subtype="bgmusic"/>
          <sound id="rockMain.mp3" name="Rock &amp; Roll" subtype="bgmusic"/>
          <sound id="rock_crash.mp3" name="Crash" subtype="soundeffect"/>
        </theme>""")
        with zipfile.ZipFile(root / "demo.zip", "w") as z:
            z.writestr(
                "movie.xml",
                """<film duration="5"><meta><title>Test</title></meta><scene/>
              <sound id="SOUND1" track="1" vol="0.6"><sfile>common.rockHigh.mp3</sfile><start>20</start><stop>90</stop><fadein duration="4"/></sound>
            </film>""",
            )
            z.writestr(
                "common.xml",
                """<theme><sound id="rockHigh.mp3" name="Rock &amp; Roll (High Quality)" subtype="bgmusic"/></theme>""",
            )
        self.p = Project(root / "demo.zip", root, root / "store")
        self.w = Window()
        self.addCleanup(self.w.close)
        self.w.loaded(self.p)
        self.picker = self.w.sounds

    def test_renamed_file(self):
        self.assertNotIn(TARGET, self.p.items)
        self.assertEqual(self.w.choices.currentData(), DROP)
        self.assertEqual(self.picker.list.item(0).data(ROLE)[0], TARGET)
        self.picker.search.setText("ROCKMAIN.mp3")
        self.picker.pick_first()
        self.assertEqual(self.w.choices.currentData(), TARGET)
        self.assertEqual(self.p.items[SOURCE].choice, DROP)
        self.w.apply()
        self.assertEqual(self.w.assets.count(), 0)
        plan = self.p.plan()
        self.assertFalse(any(name.startswith("_ASSETS/") for name in plan.files))
        film = xml(next(v for k, v in plan.files.items() if k.endswith(".xml")))
        sound = film.find("sound")
        self.assertEqual(sound.findtext("sfile"), "common.rockMain.mp3")
        self.assertEqual(sound.get("vol"), "0.6")
        self.assertEqual(sound.findtext("start"), "20")
        self.assertEqual(sound.findtext("stop"), "90")
        self.assertEqual(sound.find("fadein").get("duration"), "4")

    def test_type_source_and_search(self):
        def shown():
            return [
                self.picker.list.item(n).data(ROLE)[0]
                for n in range(self.picker.list.count())
                if not self.picker.list.item(n).isHidden()
            ]

        self.picker.search.setText("rock roll")
        self.picker.kind.setCurrentText("Music")
        self.assertEqual(shown(), [TARGET, "sound common.rockMain.swf"])
        self.picker.search.clear()
        self.picker.kind.setCurrentText("Sound effects")
        self.assertEqual(shown(), ["sound common.rock_crash.mp3"])
        self.picker.kind.setCurrentIndex(0)
        self.picker.origin.setCurrentText("Wrapper")
        self.assertEqual(shown(), ["Existing local.mp3"])
        self.picker.origin.setCurrentText("Theme store")
        self.assertIn("sound common.extra.mp3", shown())
        self.assertNotIn("sound common.unrelated.png", shown())

    def test_deleted_file(self):
        self.p.items[SOURCE].choice = TARGET
        (self.folder / "rockMain.mp3").unlink()
        with self.assertRaises(ValueError):
            self.p.plan()
