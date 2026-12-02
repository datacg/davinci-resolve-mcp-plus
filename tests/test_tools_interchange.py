import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import interchange  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT

P = "C:/media/x"

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "import_timeline_file": (False, False, [{"path": P + ".edl", "timelineName": "A"},
                                            {"path": P + ".aaf", "timelineName": "A", "importSourceClips": False,
                                             "sourceClipsFolders": ["Master/x"]}],
                             [{"path": P + ".edl"}, {"timelineName": "A"}, {"path": P, "timelineName": ""}]),
    "import_aaf_into_timeline": (False, False, [{"path": P + ".aaf"},
                                                {"path": P + ".aaf", "timeline": "T", "useSizingInfo": True}],
                                 [{}, {"path": P + ".aaf", "useSizingInfo": "yes"}]),
    "create_project": (False, False, [{"name": "A"}, {"name": "A", "mediaLocationPath": "D:/m"}], [{}, {"name": ""}]),
    "delete_project": (True, False, [{"confirm": True, "name": "A"}], [{"name": "A"}, {"confirm": False, "name": "A"}]),
    "export_project": (False, False, [{"path": P + ".drp"}, {"path": P + ".drp", "name": "A", "withStillsAndLUTs": False}],
                       [{}, {"path": P + ".drp", "extra": 1}]),
    "import_project": (False, False, [{"path": P + ".drp"}, {"path": P + ".drp", "name": "B"}],
                       [{}, {"path": P + ".drp", "name": ""}]),
    "archive_project": (False, False, [{"path": P + ".dra"}, {"path": P + ".dra", "name": "A", "renderCache": True}],
                        [{}, {"path": P + ".dra", "proxyMedia": 1}]),
    "restore_project": (False, False, [{"path": P + ".dra"}, {"path": P + ".dra", "name": "B"}], [{}]),
    "open_project_folder": (False, False, [{"folder": ".."}, {"folder": "/"}, {"folder": "Work"}], [{}, {"folder": ""}]),
    "create_project_folder": (False, False, [{"name": "Work"}], [{}, {"name": ""}]),
    "delete_project_folder": (True, False, [{"confirm": True, "name": "Work"}], [{"name": "Work"}]),
    "save_render_preset": (False, False, [{"name": "Mine"}, {"name": "Mine", "replace": True}],
                           [{}, {"name": "Mine", "replace": "y"}]),
    "delete_render_preset": (True, False, [{"confirm": True, "name": "Mine"}], [{"name": "Mine"}]),
    "export_render_preset": (False, False, [{"name": "Mine", "folder": "C:/out"}], [{"name": "Mine"}, {"folder": "C:/out"}]),
    "import_render_preset": (False, False, [{"path": "C:/out/Mine.xml"}], [{}]),
}

PAGES = {
    "import_timeline_file": "edit", "import_aaf_into_timeline": "edit",
    "save_render_preset": "deliver", "delete_render_preset": "deliver", "import_render_preset": "deliver",
    "create_project": None, "delete_project": None, "export_project": None, "import_project": None,
    "archive_project": None, "restore_project": None, "open_project_folder": None, "create_project_folder": None,
    "delete_project_folder": None, "export_render_preset": None,
}


class InterchangeToolsTest(unittest.TestCase):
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
                self.assertNotIn("open_page(", lua.split("local function timeline_row")[1], name)

    def test_aaf_into_timeline_notes_switch(self):
        self.assertIn("becomes the current one", TOOLS["import_aaf_into_timeline"].description)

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
