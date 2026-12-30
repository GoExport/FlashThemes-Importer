"""Synthetic fixtures only. No real user or theme files required."""

import io, json, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from importer import Project, DROP, PENDING, KEEP, xml


def package(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in entries.items():
            z.writestr(k, v)
    return buf.getvalue()


FILM = b"""<film duration="62.1"><meta><title>Example</title></meta><scene>
<char id="A"><action>ugc.abc.stand.xml</action><head><file>ugc.abc.head.happy.xml</file></head></char>
<prop id="P"><file>sticklybiz.cursor.swf</file></prop>
</scene><linkage>A,P</linkage></film>"""
CHAR = b'<cc_char><component type="bodyshape" theme_id="family"/></cc_char>'


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "_SAVED").mkdir()
        (self.root / "_ASSETS").mkdir()
        self.db = self.root / "_SAVED/database.json"
        self.db.write_text(
            json.dumps(
                dict(
                    version="2.1.0",
                    movies=[],
                    assets=[dict(type="char", themeId="family", id="old")],
                    custom=True,
                )
            )
        )
        (self.root / "_ASSETS/old.xml").write_bytes(CHAR)
        self.src = self.root / "backup.zip"
        self.movie = package({"movie.xml": FILM, "ugc.char.abc.xml": CHAR})
        self.src.write_bytes(
            package(
                {"videos/[a] demo.zip": self.movie, "Starters/[b] test.zip": self.movie}
            )
        )
        self.p = Project(self.src, self.root)

    def test_default_and_backup(self):
        plan = self.p.plan()
        self.assertEqual(plan.counts, dict(movies=1, starters=1, char=1))
        self.assertEqual(plan.report().count(": removed "), 2)
        old = self.db.read_bytes()
        backup = plan.commit()
        self.assertEqual((backup / "database.json").read_bytes(), old)
        self.assertTrue(json.loads(self.db.read_bytes())["custom"])
        for path in (self.root / "_SAVED").glob("*.xml"):
            self.assertNotIn(b"sticklybiz", path.read_bytes())
            self.assertIsNone(xml(path.read_bytes()).find("linkage"))

    def test_overrides(self):
        item = self.p.items["char abc"]
        item.choice = "Existing old"
        item.uses[1] = DROP
        plan = self.p.plan()
        self.assertEqual(plan.counts["char"], 0)
        films = [v for k, v in plan.files.items() if k.endswith(".xml")]
        self.assertIn(b"ugc.old.head.happy.xml", films[0])
        self.assertIn(b"ugc.old.stand.xml", films[0])
        self.assertNotIn(b"<char", films[1])

    def test_hold(self):
        self.p.items["prop sticklybiz.cursor.swf"].choice = PENDING
        plan = self.p.plan(False)
        self.assertEqual(len(plan.pending), 2)
        self.assertFalse(plan.files)

    def test_missing_character(self):
        self.src.write_bytes(package({"movie.xml": FILM}))
        p = Project(self.src, self.root)
        self.assertEqual(p.items["char abc"].choice, DROP)
        self.assertIn("removed ugc.abc", p.plan().report())

    def test_clean_original(self):
        self.src.write_bytes(
            package(
                {
                    "Characters/c-1/original.xml": b'0<?xml version="1.0"?>' + CHAR,
                    "Characters/c-1/ugc.char.c-1.xml": b"bad",
                }
            )
        )
        p = Project(self.src, self.root)
        self.assertEqual(xml(p.items["char c-1"].original).tag, "cc_char")
        self.assertEqual(p.plan().counts["char"], 1)

    def test_stale_database(self):
        plan = self.p.plan()
        self.db.write_bytes(b"{}")
        with self.assertRaises(RuntimeError):
            plan.commit()
        self.assertEqual(self.db.read_bytes(), b"{}")

    def test_rollback(self):
        plan = self.p.plan()
        old = self.db.read_bytes()
        with patch("importer.os.replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                plan.commit()
        self.assertEqual(self.db.read_bytes(), old)
        self.assertFalse(any((self.root / name).exists() for name in plan.files))
        self.assertEqual((self.root / "_ASSETS/old.xml").read_bytes(), CHAR)

    def test_collision(self):
        plan = self.p.plan()
        path = self.root / list(plan.files)[-1]
        path.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            plan.commit()
        self.assertEqual(path.read_bytes(), b"preserve")

    def test_store(self):
        store = self.root / "store"
        (store / "common/prop").mkdir(parents=True)
        (store / "common/theme.xml").touch()
        cursor = store / "common/prop/cursor.swf"
        cursor.touch()
        p = Project(self.src, self.root, store)
        key = p.stock("prop", cursor)
        self.assertEqual(p.items[key].choice, KEEP)
        p.items["prop sticklybiz.cursor.swf"].choice = key
        self.assertIn(b"common.cursor.swf", b"".join(p.plan().files.values()))


if __name__ == "__main__":
    unittest.main()
