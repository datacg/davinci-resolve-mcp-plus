import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import fusion_audio  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT

I = {"trackType": "video", "trackIndex": 1, "itemIndex": 1}
A = {"trackType": "audio", "trackIndex": 1, "itemIndex": 1}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "get_item_fusion_comps": (False, True, [dict(I), dict(I, timeline="T", expectedName="a")], [{}, dict(I, itemIndex=0)]),
    "add_item_fusion_comp": (False, False, [dict(I)], [{"trackType": "video"}]),
    "import_item_fusion_comp": (False, False, [dict(I, path="C:/c/a.comp"), dict(I, path="C:/c/a.setting", into="Composition 1")],
                                [dict(I), dict(I, path="C:/c/a.comp", into="")]),
    "export_item_fusion_comp": (False, False, [dict(I, comp="Composition 1", path="C:/c/a.comp")],
                                [dict(I, path="C:/c/a.comp"), dict(I, comp="Composition 1")]),
    "set_item_fusion_comp": (False, False, [dict(I, comp="C", load=True), dict(I, comp="C", newName="D")],
                             [dict(I), dict(I, comp="C", load="yes")]),
    "delete_item_fusion_comp": (True, False, [dict(I, confirm=True, comp="C")], [dict(I, comp="C"), dict(I, confirm=True)]),
    "create_fusion_clip": (False, False, [{"items": [I, dict(I, itemIndex=2)]}], [{}, {"items": []}, {"items": [{"trackIndex": 1}]}]),
    "set_item_render_cache": (False, False, [dict(I, fusion="auto"), dict(I, color=True)], [dict(I, fusion="maybe"), dict(I, color=1)]),
    "analyze_audio_levels": (False, True, [{"items": [A]}, {"items": [A], "standard": "YouTube"}],
                             [{}, {"items": [A], "standard": "Sample Peak Program"}]),
    "normalize_audio": (False, False, [{"items": [A], "mode": "EBU R128"},
                                       {"items": [A], "mode": "True Peak", "targetLevel": -3, "setLevel": "independent"}],
                        [{"items": [A]}, {"items": [A], "mode": "Loud"}, {"items": [A], "mode": "True Peak", "targetLevel": 3}]),
}

PAGES = {
    "get_item_fusion_comps": None, "add_item_fusion_comp": "fusion", "import_item_fusion_comp": "fusion",
    "export_item_fusion_comp": None, "set_item_fusion_comp": "fusion", "delete_item_fusion_comp": "fusion",
    "create_fusion_clip": "edit", "set_item_render_cache": "edit", "analyze_audio_levels": None,
    "normalize_audio": "fairlight",
}


class FusionAudioToolsTest(unittest.TestCase):
    def test_registration_and_annotations(self):
        for name, (destructive, read_only, _g, _b) in EXPECTED.items():
            self.assertIn(name, TOOLS)
            ann = TOOLS[name].annotations
            self.assertEqual(ann["destructiveHint"], destructive, name)
            self.assertEqual(ann["readOnlyHint"], read_only, name)

    def test_schemas(self):
        for name in EXPECTED:
            s = TOOLS[name].input_schema
            self.assertIs(s["additionalProperties"], False)
            for prop, spec in s["properties"].items():
                self.assertTrue(spec.get("description"), "%s.%s" % (name, prop))
            for req in s["required"]:
                self.assertIn(req, s["properties"], name)

    def test_validate_args(self):
        for name, (_d, _r, goods, bads) in EXPECTED.items():
            schema = TOOLS[name].input_schema
            for good in goods:
                validate_args(name, good, schema)
            for bad in bads:
                with self.assertRaises(ToolError, msg="%s %r" % (name, bad)):
                    validate_args(name, bad, schema)

    def test_pages(self):
        self.assertEqual(set(PAGES), set(EXPECTED))
        for name, page in PAGES.items():
            lua = TOOLS[name].lua
            if page:
                self.assertIn("Opens the %s page and leaves it open" % page.capitalize(), TOOLS[name].description, name)
                self.assertIn("open_page('%s')" % page, lua, name)
            else:
                self.assertNotIn("open_page(", lua.split("local function levels")[1], name)

    def test_writes_note_timeline_switch(self):
        for name, (_d, read_only, _g, _b) in EXPECTED.items():
            if not read_only and name != "export_item_fusion_comp":
                self.assertIn("becomes the current one", TOOLS[name].description, name)

    @unittest.skipUnless(FUSCRIPT, "fuscript not installed")
    def test_lua_compiles(self):
        for name in EXPECTED:
            with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as f:
                f.write(TOOLS[name].lua)
                path = f.name
            try:
                out = subprocess.run(
                    [FUSCRIPT, "-l", "lua", "-x",
                     "assert(loadfile([[%s]])); print('compiled-ok')" % path.replace("\\", "/")],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
                self.assertIn("compiled-ok", out.stdout, "%s: %s %s" % (name, out.stdout, out.stderr))
            finally:
                os.unlink(path)


if __name__ == "__main__":
    unittest.main()
