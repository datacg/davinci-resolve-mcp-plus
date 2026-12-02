"""Guards added after the live checks of the "To check" list in WINDOWS.md."""
import unittest

from davinci_mcp.tools import TOOLS, validate_args
from davinci_mcp import tools

tools.load_all()


class CheckGuardsTest(unittest.TestCase):
    def test_item_marker_frame_inside_shown_media(self):
        lua = TOOLS["add_item_marker"].lua
        self.assertLess(lua.index("is outside the part of the media"), lua.index("it:AddMarker("))
        self.assertIn("timelineFrame", lua)
        self.assertIn("source media", TOOLS["add_item_marker"].description)

    def test_delete_timeline_items_switches_timeline(self):
        lua = TOOLS["delete_timeline_items"].lua
        self.assertLess(lua.index("local switched = make_current(tl)"), lua.index("tl:DeleteClips("))
        self.assertIn("switchedToTimeline", TOOLS["delete_timeline_items"].description)

    def test_media_pool_deletes_guard_timelines(self):
        for name, call in (("delete_media_pool_clips", "DeleteClips("), ("delete_media_pool_folders", "DeleteFolders(")):
            schema = TOOLS[name].input_schema
            self.assertIn("allowTimelines", schema["properties"], name)
            lua = TOOLS[name].lua
            self.assertLess(lua.index("not args.allowTimelines"), lua.index(call), name)
            self.assertIn("GetMediaPoolItem()", lua, name)
        validate_args("delete_media_pool_folders", {"confirm": True, "folders": ["Master/A"], "allowTimelines": True},
                      TOOLS["delete_media_pool_folders"].input_schema)

    def test_export_timeline_refuses_existing_folder(self):
        lua = TOOLS["export_timeline"].lua
        self.assertLess(lua.index("bmd.direxists(path)"), lua.index("tl:Export("))

    def test_trim_refuses_linked_items_with_other_edges(self):
        lua = TOOLS["trim_timeline_item"].lua
        self.assertLess(lua.index("not at this item's end"), lua.index("SetRightOffset("))
        self.assertLess(lua.index("not at this item's start"), lua.index("SetLeftOffset("))

    def test_import_timeline_notes_second_copies(self):
        self.assertIn("second copies", TOOLS["import_timeline_file"].description)


if __name__ == "__main__":
    unittest.main()
