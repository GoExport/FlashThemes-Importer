"""Small catalog fixtures model both Wrapper character storage layouts."""

import tempfile
import unittest
from pathlib import Path
from components import Catalogue, READY, UNKNOWN, WARN

CATALOG = b"""<cc_theme id="family"><bodyshape id="adam" default_action="stand">
<component type="upper_body" id="011" path="shirt">
<state id="default" filename="default.swf"/><state id="arms" filename="fold.swf"/>
</component>
<component type="lower_body" id="002" path="002"><state id="default" filename="default.swf"/></component>
<action id="stand"/><action id="fold"><selection type="upper_body" state_id="arms"/></action>
<library type="GoUpper" id="191" path="191"/>
</bodyshape>
<component type="hair" id="49544937033969" path="hairpiece"><state id="default" filename="default.swf"/></component>
</cc_theme>"""
CHAR = b"""<cc_char><component type="bodyshape" component_id="adam" theme_id="family"/>
<component type="upper_body" component_id="011" theme_id="family"/>
<component type="lower_body" component_id="002" theme_id="family"/>
<component type="hair" component_id="49544937033969" theme_id="family"/>
</cc_char>"""


class Components(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name)
        self.folder = self.store / "cc_store/family"
        self.save("cc_theme.xml", CATALOG)
        for f in (
            "upper_body/shirt/default.swf",
            "lower_body/002/default.swf",
            "hair/hairpiece/default.swf",
        ):
            self.save(f)

    def save(self, file, data=b"fixture"):
        path = self.folder / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def check(self, data=CHAR, poses=frozenset()):
        return Catalogue(self.store).check(data, "family", poses)

    def test_long_installed_id_is_valid(self):
        self.assertEqual(self.check()[0], READY)

    def test_missing_top_and_bottom(self):
        status, reason = self.check(
            CHAR.replace(b"011", b"12345").replace(b"002", b"67890")
        )
        self.assertEqual(status, WARN)
        self.assertIn("Shirt 12345", reason)
        self.assertIn("Bottoms 67890", reason)

    def test_empty_swf(self):
        self.save("upper_body/shirt/default.swf", b"")
        self.assertEqual(self.check()[0], WARN)

    def test_missing_action_state(self):
        poses = frozenset([("action", "fold")])
        self.assertIn("fold.swf", self.check(CHAR, poses)[1])
        self.save("upper_body/shirt/fold.swf")
        self.assertEqual(self.check(CHAR, poses)[0], READY)

    def test_library_file(self):
        data = CHAR.replace(
            b"</cc_char>", b'<library type="GoUpper" component_id="191"/></cc_char>'
        )
        self.assertIn("191.swf", self.check(data)[1])
        self.save("GoUpper/191.swf")
        self.assertEqual(self.check(data)[0], READY)

    def test_absent_store_and_broken_catalogue(self):
        self.assertEqual(Catalogue(None).check(CHAR, "family")[0], UNKNOWN)
        self.save("cc_theme.xml", b"invalid")
        self.assertEqual(self.check()[0], UNKNOWN)

    def test_shape_scope(self):
        self.save(
            "cc_theme.xml",
            CATALOG.replace(b"</cc_theme>", b'<bodyshape id="eve"/></cc_theme>'),
        )
        self.assertEqual(self.check(CHAR.replace(b"adam", b"eve"))[0], WARN)
