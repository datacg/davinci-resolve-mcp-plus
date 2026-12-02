"""Contract snapshot of the tool surface and a sync check for docs/TOOLS.md.

Python 3.9 compatible, standard library only.
"""
import importlib.util
import os
import tempfile
import unittest

from davinci_mcp import tools

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")

# Contract snapshot: tool names are the API. A rename or removal must fail this test.
EXPECTED_TOOLS = [
    "add_item_effect",
    "add_item_fusion_comp",
    "add_item_marker",
    "add_marker",
    "add_render_job",
    "add_track",
    "add_transition",
    "analyze_audio_levels",
    "append_clips_to_timeline",
    "apply_arri_cdl_lut",
    "apply_grade_from_drx",
    "apply_project_preset",
    "archive_project",
    "auto_align_clips",
    "auto_sync_audio",
    "copy_grade",
    "create_compound_clip",
    "create_fusion_clip",
    "create_gallery_album",
    "create_media_pool_folder",
    "create_project",
    "create_project_folder",
    "create_timeline",
    "delete_color_group",
    "delete_color_version",
    "delete_gallery_stills",
    "delete_item_fusion_comp",
    "delete_item_markers",
    "delete_markers",
    "delete_media_pool_clips",
    "delete_media_pool_folders",
    "delete_project",
    "delete_project_folder",
    "delete_project_preset",
    "delete_render_job",
    "delete_render_preset",
    "delete_timeline_gaps",
    "delete_timeline_items",
    "delete_track",
    "duplicate_timeline",
    "export_clip_metadata",
    "export_frame",
    "export_gallery_stills",
    "export_item_frame",
    "export_item_fusion_comp",
    "export_item_lut",
    "export_media_pool_folder",
    "export_project",
    "export_project_preset",
    "export_render_preset",
    "export_thumbnails",
    "export_timeline",
    "get_clip_audio_mapping",
    "get_clip_properties",
    "get_color_group_grade",
    "get_database_info",
    "get_item_audio_mapping",
    "get_item_effects",
    "get_item_fusion_comps",
    "get_item_grade",
    "get_project_info",
    "get_project_setting",
    "get_render_status",
    "get_timeline_info",
    "get_timeline_item",
    "get_timeline_items",
    "get_timeline_markers",
    "grab_all_stills",
    "grab_still",
    "import_aaf_into_timeline",
    "import_drt_timeline",
    "import_gallery_stills",
    "import_item_fusion_comp",
    "import_media",
    "import_media_pool_folder",
    "import_project",
    "import_project_preset",
    "import_render_preset",
    "import_timeline_file",
    "insert_timeline_element",
    "link_timeline_items",
    "list_color_groups",
    "list_effects",
    "list_gallery_stills",
    "list_media_pool",
    "list_project_presets",
    "list_projects",
    "list_render_options",
    "list_timelines",
    "list_tracks",
    "move_media_pool_items",
    "move_timeline_items",
    "normalize_audio",
    "open_page",
    "open_project",
    "open_project_folder",
    "relink_clips",
    "remove_item_effect",
    "remove_silence",
    "rename_color_group",
    "reset_color_group_grade",
    "reset_item_grade",
    "resolve_status",
    "restore_project",
    "run_lua",
    "save_project",
    "save_project_preset",
    "save_render_preset",
    "scripting_api_docs",
    "set_clip_attributes",
    "set_clip_audio_mapping",
    "set_clip_metadata",
    "set_clip_proxy",
    "set_color_group_node",
    "set_color_version",
    "set_current_timeline",
    "set_gallery_album",
    "set_gallery_still_label",
    "set_item_audio_mapping",
    "set_item_color_group",
    "set_item_effect",
    "set_item_fades",
    "set_item_fusion_comp",
    "set_item_render_cache",
    "set_item_speed",
    "set_node",
    "set_node_cdl",
    "set_node_lut",
    "set_project_setting",
    "set_timecode",
    "set_timeline_item_attributes",
    "set_timeline_item_properties",
    "set_track",
    "set_transition_duration",
    "start_render",
    "stop_render",
    "trim_timeline_item",
]


def _load_generator():
    path = os.path.join(ROOT, "scripts", "gen_tools_doc.py")
    spec = importlib.util.spec_from_file_location("gen_tools_doc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ToolContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tools.load_all(strict=True)

    def test_registered_tool_names_match_snapshot(self):
        self.assertEqual(sorted(tools.TOOLS), EXPECTED_TOOLS)

    def test_snapshot_is_sorted_and_unique(self):
        self.assertEqual(EXPECTED_TOOLS, sorted(set(EXPECTED_TOOLS)))

    def test_every_tool_has_the_four_hints(self):
        for tool in tools.ordered_tools():
            for hint in HINTS:
                self.assertIn(hint, tool.annotations, "%s lacks %s" % (tool.name, hint))
                self.assertIsInstance(tool.annotations[hint], bool, "%s %s" % (tool.name, hint))

    def test_destructive_tools_require_confirm(self):
        destructive = [t for t in tools.ordered_tools() if t.annotations.get("destructiveHint")]
        self.assertTrue(destructive)
        # export_timeline is destructive only when overwriting; its confirm is required by the Lua chunk
        # in that case (documented in docs/MCP-RECORD.md), so it is exempt from the "required" check only.
        conditional = {"export_timeline"}
        for tool in destructive:
            if tool.name == "run_lua":
                continue
            schema = tool.input_schema
            if tool.name not in conditional:
                self.assertIn("confirm", schema.get("required", []), tool.name)
            self.assertEqual(schema["properties"]["confirm"].get("enum"), [True], tool.name)

    def test_run_lua_is_destructive_without_confirm(self):
        spec = tools.TOOLS["run_lua"]
        self.assertTrue(spec.annotations["destructiveHint"])
        self.assertNotIn("confirm", spec.input_schema.get("properties", {}))

    def test_read_only_tools_are_flagged_read_only(self):
        reads = [t for t in tools.ordered_tools() if t.group == "read"]
        self.assertTrue(reads)
        for tool in reads:
            self.assertIs(tool.annotations["readOnlyHint"], True, tool.name)
            self.assertIs(tool.annotations["destructiveHint"], False, tool.name)

    def test_non_read_tools_are_not_flagged_read_only(self):
        for tool in tools.ordered_tools():
            if tool.group != "read":
                self.assertIs(tool.annotations["readOnlyHint"], False, tool.name)

    def test_tools_doc_is_in_sync(self):
        generator = _load_generator()
        committed = os.path.join(ROOT, "docs", "TOOLS.md")
        self.assertTrue(os.path.isfile(committed), "docs/TOOLS.md is missing")
        with tempfile.TemporaryDirectory() as tmp:
            fresh = generator.write(os.path.join(tmp, "TOOLS.md"))
            with open(fresh, "r", encoding="utf-8") as fh:
                expected = fh.read()
        with open(committed, "r", encoding="utf-8") as fh:
            actual = fh.read()
        self.assertEqual(actual, expected, "docs/TOOLS.md is stale; run scripts/gen_tools_doc.py")


if __name__ == "__main__":
    unittest.main()
