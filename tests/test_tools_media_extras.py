import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import media_extras  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT

A = {"id": "abc"}
B = {"name": "clipB.mp4"}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "set_clip_metadata": (False, False, [{"id": "x", "metadata": {"Scene": "12"}},
                                         {"name": "a", "properties": {"PAR": "Square"}, "metadata": {"Comments": "c"}}],
                          [{"id": "x", "metadata": "Scene=12"}, {"id": "x", "extra": 1}, {"id": 3}]),
    "set_clip_attributes": (False, False, [{"id": "x", "newName": "A"}, {"name": "a", "clipColor": "None", "addFlags": ["Red"]}],
                            [{"id": "x", "clipColor": "Red2"}, {"id": "x", "newName": ""}, {"id": "x", "addFlags": ["Nope"]}]),
    "move_media_pool_items": (False, False, [{"clips": [A, B], "to": "Master/B-roll"}, {"folders": ["Master/x"], "to": "/"}],
                              [{"clips": [A]}, {"clips": [], "to": "x"}, {"clips": [{"path": "x"}], "to": "x"}]),
    "delete_media_pool_clips": (True, False, [{"confirm": True, "clips": [A]}, {"confirm": True, "clips": [B], "allowInUse": True}],
                                [{"clips": [A]}, {"confirm": False, "clips": [A]}, {"confirm": True}]),
    "delete_media_pool_folders": (True, False, [{"confirm": True, "folders": ["Master/x"], "allowNonEmpty": True}],
                                  [{"folders": ["x"]}, {"confirm": True, "folders": []}, {"confirm": True, "folders": [3]}]),
    "relink_clips": (False, False, [{"clips": [A], "folderPath": "C:/media"}], [{"clips": [A]}, {"folderPath": "C:/m"}]),
    "set_clip_proxy": (False, False, [{"id": "x", "proxyPath": "C:/p/a.mov"}, {"name": "a", "proxyPath": ""}],
                       [{"id": "x"}, {"id": "x", "proxyPath": 3}]),
    "export_clip_metadata": (False, False, [{"path": "C:/out/meta.csv"}, {"path": "C:/out/m.csv", "clips": [A]}],
                             [{}, {"path": "C:/out/m.csv", "clips": []}]),
}

PAGE_TOOLS = [n for n, (_d, ro, _g, _b) in EXPECTED.items() if not ro and n != "export_clip_metadata"]


class MediaExtrasToolsTest(unittest.TestCase):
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

    def test_writes_run_on_media_page(self):
        for name in PAGE_TOOLS:
            self.assertIn("Opens the Media page and leaves it open", TOOLS[name].description, name)
            self.assertIn("open_page('media')", TOOLS[name].lua, name)
        self.assertNotIn("open_page(", TOOLS["export_clip_metadata"].lua.split("local function sorted_markers")[1])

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
