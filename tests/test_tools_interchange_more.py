import os
import subprocess
import tempfile
import unittest
import zipfile

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import interchange_more
from tests.test_tools_editing import FUSCRIPT

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "list_project_presets": (False, True, [{}], [{"name": "x"}]),
    "apply_project_preset": (True, False, [{"confirm": True, "name": "P"}], [{"name": "P"}, {"confirm": True}]),
    "save_project_preset": (False, False, [{"name": "P"}, {"name": "P", "replace": True}],
                            [{}, {"name": ""}, {"name": "P", "replace": "yes"}]),
    "delete_project_preset": (True, False, [{"confirm": True, "name": "P"}], [{"name": "P"}]),
    "export_project_preset": (False, False, [{"name": "P", "path": "C:/x/p.xml"}], [{"name": "P"}, {"path": "C:/x/p.xml"}]),
    "import_project_preset": (False, False, [{"path": "C:/x/p.xml"}, {"path": "C:/x/p.xml", "name": "Q"}],
                              [{}, {"path": ""}]),
    "export_media_pool_folder": (False, False, [{"folder": "Master/B", "path": "C:/x/b.drb"}],
                                 [{"folder": "Master/B"}, {"path": "C:/x/b.drb"}]),
    "import_media_pool_folder": (False, False, [{"path": "C:/x/b.drb"}, {"path": "C:/x/b.drb", "into": "Master/A",
                                                                         "sourceClipsPath": "C:/media"}],
                                 [{}, {"path": "C:/x/b.drb", "_timelines": []}]),
    "import_drt_timeline": (False, False, [{"path": "C:/x/t.drt"}], [{}, {"path": "C:/x/t.drt", "timelineName": "T"}]),
    "get_database_info": (False, True, [{}], [{"name": "x"}]),
}

PAGES = {"import_media_pool_folder": "media", "import_drt_timeline": "edit"}


class InterchangeMoreToolsTest(unittest.TestCase):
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
        for name in EXPECTED:
            lua = TOOLS[name].lua
            page = PAGES.get(name)
            if page:
                self.assertIn("Opens the %s page and leaves it open" % page.capitalize(), TOOLS[name].description, name)
                self.assertIn("open_page('%s')" % page, lua, name)
            else:
                self.assertNotIn("open_page(", lua.split("local function folder_path")[-1], name)

    def test_drb_timeline_names(self):
        folder = ('<Sm2MpFolder DbId="a">\n <Name>B-roll</Name>\n <MediaVec>\n  <Element>\n'
                  '   <Sm2MpTimelineClip DbId="b">\n    <FieldsBlob>00</FieldsBlob>\n    <Name>Cut &amp; 1</Name>\n'
                  '    <TimelineSharedHandle><Sm2Timeline DbId="c"><Name>Cut 2</Name></Sm2Timeline>'
                  '</TimelineSharedHandle>\n   </Sm2MpTimelineClip>\n  </Element>\n  <Element>\n'
                  '   <Sm2MpVideoClip DbId="d"><Name>clip.mp4</Name></Sm2MpVideoClip>\n  </Element>\n </MediaVec>\n'
                  '</Sm2MpFolder>\n')
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b.drb")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("project.xml", "<SM_Project/>")
                z.writestr("MediaPool/Master/000_B-roll/MpFolder.xml", folder)
                z.writestr("MediaPool/Master/MpFolder.xml", "<Sm2MpFolder><Name>Master</Name></Sm2MpFolder>")
            self.assertEqual(interchange_more.drb_timeline_names(path), ["Cut & 1", "Cut 2"])
            bad = os.path.join(tmp, "bad.drb")
            with open(bad, "w") as f:
                f.write("not a zip")
            with self.assertRaises(ToolError):
                interchange_more.drb_timeline_names(bad)
        self.assertEqual(interchange_more.drb_timeline_names("C:/does/not/exist.drb"), [])

    def test_drb_import_passes_timeline_names(self):
        seen = {}

        class FakeClient:
            def run(self, code, args=None, timeout=None, max_kb=None):
                seen.update(args)
                return {"result": {"ok": True}}

        TOOLS["import_media_pool_folder"].handler(FakeClient(), {"path": "C:/does/not/exist.drb"})
        self.assertEqual(seen["_timelines"], [])
        self.assertIn("args._timelines", TOOLS["import_media_pool_folder"].lua)

    def test_folder_export_selects_folder(self):
        lua = TOOLS["export_media_pool_folder"].lua
        self.assertLess(lua.index("mp:SetCurrentFolder(f)"), lua.index("f:Export(args.path)"))

    def test_drt_checks_file_name(self):
        lua = TOOLS["import_drt_timeline"].lua
        self.assertLess(lua.index("timeline_names()[name]"), lua.index("ImportTimelineFromFile"))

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
