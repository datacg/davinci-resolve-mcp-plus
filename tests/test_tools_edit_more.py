import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import edit_more  # noqa: F401  (registers the tools)
from tests.test_tools_editing import FUSCRIPT

I = {"trackType": "video", "trackIndex": 1, "itemIndex": 1}
A = {"trackType": "audio", "trackIndex": 1, "itemIndex": 1}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "export_item_frame": (False, False, [dict(I, offset=0, path="C:/o/a.png"),
                                         dict(I, offset=5, path="C:/o/a.jpg", region={"x": 0, "y": 0, "width": 0.5, "height": 0.5})],
                          [dict(I, path="C:/o/a.png"), dict(I, offset=-1, path="C:/o/a.png"),
                           dict(I, offset=0, path="C:/o/a.png", region={"x": 0})]),
    "export_thumbnails": (False, False, [{"source": "timeline", "frames": [{"frame": 86400}], "path": "C:/o/t.jpg"},
                                         {"source": "clip", "clipId": "x", "frames": [{"frame": 0, "label": "a"}], "path": "C:/o/t.png"}],
                          [{"source": "timeline", "frames": [], "path": "C:/o/t.jpg"}, {"source": "disk", "frames": [{"frame": 0}],
                                                                                         "path": "C:/o/t.jpg"},
                           {"source": "item", "frames": [{"label": "x"}], "path": "C:/o/t.jpg"}]),
    "set_item_fades": (False, False, [dict(I, fadeIn=6), dict(A, fadeIn=0, fadeOut=12)], [dict(I, fadeIn=-1), dict(fadeIn=3)]),
    "set_transition_duration": (False, False, [dict(I, duration=12)], [dict(I), dict(I, duration=0)]),
    "auto_align_clips": (False, False, [{"items": [I, A]}, {"items": [A, dict(A, trackIndex=2)], "using": "waveform", "waveformTrack": "mix"}],
                         [{"items": [I]}, {"items": [I, A], "using": "marker"}]),
    "remove_silence": (True, False, [dict(A, confirm=True), dict(A, confirm=True, threshold=-40, minimumToStrip=12, allTracks=True)],
                       [dict(A), dict(A, confirm=True, threshold=20)]),
}

PAGES = {"export_item_frame": None, "export_thumbnails": None, "set_item_fades": "edit",
         "set_transition_duration": "edit", "auto_align_clips": "edit", "remove_silence": "edit"}


class EditMoreToolsTest(unittest.TestCase):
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
                self.assertNotIn("open_page(", lua.split("local function track_spans")[1], name)

    def test_timeline_writes_note_switch(self):
        for name, page in PAGES.items():
            if page:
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
