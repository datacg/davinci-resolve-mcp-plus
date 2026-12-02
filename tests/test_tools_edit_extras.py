import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import edit_extras  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT, ITEM

REF = {"trackType": "video", "trackIndex": 1, "itemIndex": 1}
AREF = {"trackType": "audio", "trackIndex": 1, "itemIndex": 1, "expectedName": "tone.wav"}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "trim_timeline_item": (False, False, [dict(ITEM, trimStart=5), dict(ITEM, trimEnd=-3, updateLinked=False)],
                           [dict(ITEM, trimStart=1.5), dict(ITEM, trimStart="5"), {"trackType": "video", "trimEnd": 1}]),
    "move_timeline_items": (False, False,
                            [{"trackType": "video", "trackIndex": 1, "itemIndexes": [1, 2], "startFrame": 86500},
                             {"trackType": "audio", "trackIndex": 1, "itemIndexes": [1], "toTrackIndex": 2,
                              "expectedNames": ["a"], "moveLinked": False}],
                            [{"trackType": "video", "trackIndex": 1, "itemIndexes": []},
                             {"trackType": "subtitle", "trackIndex": 1, "itemIndexes": [1]},
                             {"trackType": "video", "trackIndex": 1, "itemIndexes": [1], "startFrame": -1}]),
    "set_item_speed": (False, False, [dict(ITEM, percentage=50), dict(ITEM, percentage=0, ripple=True, pitchCorrection=True)],
                       [dict(ITEM), dict(ITEM, percentage=-1), dict(ITEM, percentage=50, ripple="yes")]),
    "add_transition": (False, False, [dict(ITEM, edge="end"),
                                      dict(ITEM, edge="start", transitionType="Dip To Color Dissolve", alignment="right", duration=12)],
                       [dict(ITEM), dict(ITEM, edge="middle"), dict(ITEM, edge="end", duration=0),
                        dict(ITEM, edge="end", category="video")]),
    "list_effects": (False, True, [{}, {"mediaType": "audio", "category": "audio", "query": "eq", "limit": 10}],
                     [{"mediaType": "image"}, {"limit": 0}, {"category": "simple"}]),
    "get_item_effects": (False, True, [dict(ITEM)], [{"trackType": "video"}, dict(ITEM, category="ofx")]),
    "add_item_effect": (False, False, [dict(ITEM, category="ofx", id="Resolve FX/Resolve FX Blur/Gaussian Blur")],
                        [dict(ITEM, category="ofx"), dict(ITEM, category="plugin", id="x"), dict(ITEM, category="ofx", id="")]),
    "set_item_effect": (False, False, [dict(ITEM, category="ofx", index=1, enabled=False),
                                       dict(ITEM, category="fusion", index=2, newIndex=1, expectedId="x")],
                        [dict(ITEM, category="ofx", enabled=False), dict(ITEM, category="ofx", index=0, enabled=True)]),
    "remove_item_effect": (True, False, [dict(ITEM, confirm=True, category="ofx", index=1, expectedId="x")],
                           [dict(ITEM, category="ofx", index=1), dict(ITEM, confirm=True, category="ofx")]),
    "link_timeline_items": (False, False, [{"items": [REF, AREF], "linked": True}, {"items": [REF], "linked": False}],
                            [{"items": [REF, AREF]}, {"items": [], "linked": True},
                             {"items": [dict(REF, trackType="subtitle")], "linked": False}]),
    "delete_timeline_gaps": (True, False, [{"confirm": True}, {"confirm": True, "timeline": "T"}], [{}, {"confirm": False}]),
    "export_frame": (False, False, [{"path": "C:/f/a.png", "frame": 86400},
                                    {"path": "/tmp/a.jpg", "frame": 0, "maxDimension": 640, "quality": 80}],
                     [{"path": "C:/f/a.png"}, {"frame": 1}, {"path": "C:/f/a.png", "frame": 1, "quality": 0}]),
}

PAGE_TOOLS = [n for n, (_d, ro, _g, _b) in EXPECTED.items() if not ro]


class EditExtrasToolsTest(unittest.TestCase):
    def test_registration_and_annotations(self):
        for name, (destructive, read_only, _good, _bad) in EXPECTED.items():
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

    def test_writes_switch_timeline_note(self):
        for name, (_d, read_only, _g, _b) in EXPECTED.items():
            if "need_item(args, true)" in TOOLS[name].lua:
                self.assertIn("becomes the current one", TOOLS[name].description, name)

    def test_writes_run_on_edit_page(self):
        for name in PAGE_TOOLS:
            self.assertIn("Opens the Edit page and leaves it open", TOOLS[name].description, name)
            self.assertIn("open_page('edit')", TOOLS[name].lua, name)
        for name, (_d, read_only, _g, _b) in EXPECTED.items():
            if read_only:
                self.assertNotIn("open_page('edit')", TOOLS[name].lua, name)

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
