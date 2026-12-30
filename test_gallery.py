"""Offscreen UI regression tests using synthetic, unnamed characters."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import io, json, tempfile, unittest, zipfile
from pathlib import Path
from PIL import Image
from PyQt6.QtCore import QTimer
from main import QApplication, Window, Project
from gallery import Gallery


class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "_ASSETS").mkdir()
        (root / "_SAVED").mkdir()
        (root / "_SAVED/database.json").write_text(
            json.dumps(dict(version="2.1.0", movies=[], assets=[]))
        )
        with zipfile.ZipFile(root / "demo.zip", "w") as z:
            for ident, part, color in [
                ("a", "001", "red"),
                ("b", "002", "blue"),
                ("c", "003", None),
                ("d", "002", None),
            ]:
                folder = "Characters/" + ident + "/"
                z.writestr(
                    folder + "original.xml",
                    f'<cc_char><component type="bodyshape" component_id="adam" theme_id="family"/><component type="hair" component_id="{part}" theme_id="family"/></cc_char>',
                )
                if color:
                    buf = io.BytesIO()
                    Image.new("RGB", (60, 80), color).save(buf, "PNG")
                    z.writestr(folder + "thumbnail.png", buf.getvalue())
        self.p = Project(root / "demo.zip", root)
        for item in self.p.items.values():
            item.title = "Untitled"
        self.w = Window()
        self.addCleanup(self.w.close)
        self.w.loaded(self.p)
        self.w.filter.setCurrentText("char")
        self.assertEqual(self.w.current().key, "char a")

    def test_exact_match_and_filters(self):
        pics = self.w.portraits
        self.assertTrue(pics.get("char c").isNull())
        self.assertEqual(pics.get("char d").cacheKey(), pics.get("char b").cacheKey())
        g = Gallery(self.w, pics, self.w.current(), None, None)
        g.pictures.setChecked(True)
        g.search.setText("char c")
        self.assertIsNone(g.selected_key())
        self.assertFalse(g.choose.isEnabled())
        g.search.setText("char d")
        self.assertEqual(g.selected_key(), "char d")
        g.reject()

    def test_cancel_then_apply_by_id(self):
        old = self.w.choices.currentData()

        def act(accept):
            g = self.app.activeModalWidget()
            g.search.setText("char d")
            if accept:
                g.accept()
            else:
                g.reject()

        for accept in (False, True):
            QTimer.singleShot(0, lambda: act(accept))
            self.w.browse_characters()
            self.assertEqual(self.w.choices.currentData(), "char d" if accept else old)
            self.assertEqual(self.p.items["char a"].choice, old)
        self.w.apply()
        self.assertEqual(self.p.items["char a"].choice, "char d")
