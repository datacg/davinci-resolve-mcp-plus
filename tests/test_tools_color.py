import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import color  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT, ITEM

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "get_item_grade": (False, True, [dict(ITEM)], [dict(ITEM, node=1), {"trackType": "video"}]),
    "set_node_lut": (False, False, [dict(ITEM, node=1, lutPath="C:/LUTs/a.cube"), dict(ITEM, node=2, lutPath="")],
                     [dict(ITEM, node=0, lutPath="x"), dict(ITEM, lutPath="x"), dict(ITEM, node=1)]),
    "set_node_cdl": (False, False, [dict(ITEM, node=1, slope=[1.1, 1, 0.9]), dict(ITEM, node=1, saturation=0.8),
                                    dict(ITEM, node=1, offset=[0, 0, 0.02], power=[1, 1, 1])],
                     [dict(ITEM, node=1, slope=[1, 1]), dict(ITEM, node=1, slope=["1", 1, 1]),
                      dict(ITEM, node=1, saturation=5), dict(ITEM, slope=[1, 1, 1])]),
    "set_node": (False, False, [dict(ITEM, node=1, label="Base"), dict(ITEM, node=2, color="None", enabled=False)],
                 [dict(ITEM, node=1, color="Red"), dict(ITEM, node=1, enabled="no"), dict(ITEM, label="x")]),
    "apply_grade_from_drx": (True, False, [dict(ITEM, confirm=True, path="C:/g/a.drx", gradeMode="start_frames")],
                             [dict(ITEM, path="C:/g/a.drx"), dict(ITEM, confirm=True, path="C:/g/a.drx", gradeMode="x"),
                              dict(ITEM, confirm=True)]),
    "copy_grade": (True, False, [dict(ITEM, confirm=True, targets=[{"trackIndex": 1, "itemIndex": 2, "expectedName": "b"}])],
                   [dict(ITEM, confirm=True, targets=[]), dict(ITEM, confirm=True, targets=[{"trackIndex": 1}]),
                    dict(ITEM, confirm=True, targets=[{"trackIndex": 1, "itemIndex": 0}]),
                    dict(ITEM, targets=[{"trackIndex": 1, "itemIndex": 2}])]),
    "reset_item_grade": (True, False, [dict(ITEM, confirm=True)], [dict(ITEM), dict(ITEM, confirm=False)]),
    "set_color_version": (False, False, [dict(ITEM, action="add", name="Look B"),
                                         dict(ITEM, action="rename", name="A", newName="B", versionType="remote")],
                          [dict(ITEM, action="copy", name="A"), dict(ITEM, action="add"),
                           dict(ITEM, action="add", name="A", versionType="cloud")]),
    "delete_color_version": (True, False, [dict(ITEM, confirm=True, name="Look B")],
                             [dict(ITEM, name="Look B"), dict(ITEM, confirm=True)]),
    "export_item_lut": (False, False, [dict(ITEM, path="C:/LUTs/a.cube"), dict(ITEM, path="/tmp/a.cube", size="65PTCUBE")],
                        [dict(ITEM), dict(ITEM, path="C:/a.cube", size="99PT")]),
    "list_gallery_stills": (False, True, [{}, {"limit": 10}], [{"limit": 0}, {"x": 1}]),
    "grab_still": (False, False, [{}, {"label": "Ref"}], [{"label": 3}]),
    "export_gallery_stills": (False, False,
                              [{"folder": "C:/out", "filePrefix": "shot_1", "format": "drx"},
                               {"folder": "C:/out", "filePrefix": "s", "format": "png", "album": "Stills 1", "stillIndexes": [1, 2]}],
                              [{"folder": "C:/out", "filePrefix": "s"}, {"folder": "C:/out", "filePrefix": "a/b", "format": "png"},
                               {"folder": "C:/out", "filePrefix": "s", "format": "gif"},
                               {"folder": "C:/out", "filePrefix": "s", "format": "png", "stillIndexes": []}]),
    "list_color_groups": (False, True, [{}], [{"x": 1}]),
    "set_item_color_group": (False, False, [dict(ITEM, group="Interview", create=True), dict(ITEM, group="None")],
                             [dict(ITEM), dict(ITEM, group=""), dict(ITEM, group="A", create="yes")]),
}


class ColorToolsTest(unittest.TestCase):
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
