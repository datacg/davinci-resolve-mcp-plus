"""Page policy: write tools open their feature's page and leave it open; reads and navigation stay put."""
import unittest

from davinci_mcp.tools import TOOLS, PRELUDE
from davinci_mcp import tools
from davinci_mcp.tools.editing import _HELPERS

tools.load_all()

PAGES = {
    "edit": ("create_timeline", "add_marker", "delete_markers", "insert_timeline_element",
             "delete_timeline_items", "append_clips_to_timeline"),
    "media": ("create_media_pool_folder", "import_media"),
    "deliver": ("add_render_job", "start_render", "stop_render", "delete_render_job"),
}
NO_SWITCH = ("set_current_timeline", "set_timecode", "export_timeline", "open_page", "open_project",
             "save_project", "set_project_setting", "get_timeline_items", "list_timelines")


def body(name):
    """The tool's own Lua, without the shared prelude."""
    return TOOLS[name].lua[len(PRELUDE):]


class PagePolicyTest(unittest.TestCase):
    def test_write_tools_open_their_page(self):
        for page, names in PAGES.items():
            for name in names:
                self.assertTrue(body(name).lstrip().startswith("open_page(%r)" % page), name)
                self.assertIn("Opens the %s page and leaves it open." % page.capitalize(),
                              TOOLS[name].description, name)

    def test_page_note_comes_once_before_returns(self):
        for names in PAGES.values():
            for name in names:
                desc = TOOLS[name].description
                self.assertEqual(desc.count("Opens the "), 1, name)
                if "Returns {" in desc:
                    self.assertLess(desc.index("Opens the "), desc.rindex("Returns {"), name)

    def test_navigation_and_reads_do_not_switch(self):
        for name in NO_SWITCH:
            self.assertNotIn("open_page(", body(name), name)
            self.assertNotIn("Opens the ", TOOLS[name].description, name)

    def test_reads_do_not_change_current_timeline(self):
        for name, spec in TOOLS.items():
            if spec.lua and spec.annotations.get("readOnlyHint"):
                lua = body(name).replace(_HELPERS, "")  # need_active_timeline there runs only for writes
                self.assertNotIn("make_current(", lua, name)
                self.assertNotIn("SetCurrentTimeline(", lua, name)

    def test_marker_and_create_tools_make_timeline_current(self):
        for name in ("create_timeline", "add_marker", "delete_markers", "delete_timeline_items"):
            self.assertIn("make_current(tl)", body(name), name)
        for name in ("add_marker", "delete_markers"):
            self.assertIn("switchedToTimeline", TOOLS[name].description, name)

    def test_prelude_helpers(self):
        self.assertIn("local function open_page(page)", PRELUDE)
        self.assertIn("local function make_current(tl)", PRELUDE)


if __name__ == "__main__":
    unittest.main()
