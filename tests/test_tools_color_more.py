import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import color_more  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "grab_all_stills": (False, False, [{}, {"frame": "middle", "timeline": "T"}], [{"frame": "last"}]),
    "import_gallery_stills": (False, False, [{"paths": ["C:/s/a.drx"]}, {"paths": ["C:/s/a.png"], "album": "A"}],
                              [{}, {"paths": []}, {"paths": [3]}]),
    "set_gallery_still_label": (False, False, [{"index": 1, "label": "x"}, {"index": 2, "label": "", "album": "A"}],
                                [{"index": 0, "label": "x"}, {"label": "x"}]),
    "delete_gallery_stills": (True, False, [{"confirm": True, "stillIndexes": [1, 2]}],
                              [{"stillIndexes": [1]}, {"confirm": True, "stillIndexes": []}]),
    "create_gallery_album": (False, False, [{"kind": "stills", "name": "A"}, {"kind": "powergrade", "name": "B"}],
                             [{"kind": "stills"}, {"kind": "lut", "name": "A"}]),
    "set_gallery_album": (False, False, [{"album": "A", "newName": "B"}, {"album": "A", "makeCurrent": True}],
                          [{}, {"album": "A", "makeCurrent": "yes"}]),
    "get_color_group_grade": (False, True, [{"group": "G"}, {"group": "G", "timeline": "T"}], [{}, {"group": ""}]),
    "set_color_group_node": (False, False, [{"group": "G", "graph": "pre", "node": 1, "label": "x"},
                                            {"group": "G", "graph": "post", "node": 1, "color": "None", "lutPath": ""}],
                             [{"group": "G", "node": 1}, {"group": "G", "graph": "both", "node": 1},
                              {"group": "G", "graph": "pre", "node": 1, "cacheMode": "on"}]),
    "reset_color_group_grade": (True, False, [{"confirm": True, "group": "G", "graph": "both"}],
                                [{"group": "G", "graph": "pre"}, {"confirm": True, "group": "G"}]),
    "rename_color_group": (False, False, [{"group": "G", "newName": "H"}], [{"group": "G"}, {"group": "G", "newName": ""}]),
    "delete_color_group": (True, False, [{"confirm": True, "group": "G"}], [{"group": "G"}]),
    "apply_arri_cdl_lut": (False, False, [{"trackType": "video", "trackIndex": 1, "itemIndex": 1}],
                           [{}, {"trackType": "video", "trackIndex": 1, "itemIndex": 1, "node": 1}]),
}

PAGES = {name: ("color" if name != "get_color_group_grade" else None) for name in EXPECTED}


class ColorMoreToolsTest(unittest.TestCase):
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
            for req in s.get("required", []):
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
        for name, page in PAGES.items():
            lua = TOOLS[name].lua
            if page:
                self.assertIn("Opens the %s page and leaves it open" % page.capitalize(), TOOLS[name].description, name)
                self.assertIn("open_page('%s')" % page, lua, name)
            else:
                self.assertNotIn("open_page(", lua.split("local function graph_nodes")[1], name)

    def test_grab_all_notes_switch(self):
        self.assertIn("becomes the current one", TOOLS["grab_all_stills"].description)

    def test_arri_needs_studio(self):
        lua = TOOLS["apply_arri_cdl_lut"].lua
        self.assertLess(lua.index("require_studio()\nlocal tl"), lua.index("ApplyArriCdlLut"))
        self.assertIn("Studio only", TOOLS["apply_arri_cdl_lut"].description)

    def test_set_node_has_cache_mode(self):
        self.assertIn("cacheMode", TOOLS["set_node"].input_schema["properties"])
        self.assertIn("GetGalleryPowerGradeAlbums", TOOLS["export_gallery_stills"].lua)

    @unittest.skipUnless(FUSCRIPT, "fuscript not installed")
    def test_lua_compiles(self):
        for name in list(EXPECTED) + ["set_node", "get_item_grade", "export_gallery_stills"]:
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
