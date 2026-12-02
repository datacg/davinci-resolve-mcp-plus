import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import editing  # noqa: F401  (registers the tools)

FUSCRIPTS = (
    "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fuscript",
    r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fuscript.exe",
)
FUSCRIPT = next((p for p in FUSCRIPTS if os.path.exists(p)), None)

ITEM = {"trackType": "video", "trackIndex": 1, "itemIndex": 1}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "get_timeline_item": (False, True, [dict(ITEM), dict(ITEM, expectedName="A", timeline="T")],
                          [{"trackType": "video", "trackIndex": 1}, dict(ITEM, itemIndex=0),
                           dict(ITEM, trackType="film"), dict(ITEM, extra=1)]),
    "set_timeline_item_properties": (
        False, False,
        [dict(ITEM, properties={"ZoomX": 1.2, "ZoomY": 1.2}),
         dict(ITEM, properties={"CompositeMode": "SCREEN", "Opacity": 50, "FlipX": True}),
         dict(ITEM, properties={"AudioVolume": -6.5, "Scaling": "FIT"})],
        [dict(ITEM), dict(ITEM, properties={"Zoom": 1}), dict(ITEM, properties={"Opacity": 101}),
         dict(ITEM, properties={"CompositeMode": "Screen"}), dict(ITEM, properties={"FlipX": "yes"}),
         dict(ITEM, properties={"RotationAngle": 400}), dict(ITEM, properties="ZoomX=1")]),
    "set_timeline_item_attributes": (
        False, False,
        [dict(ITEM, clipColor="Orange"), dict(ITEM, clipColor="None", enabled=False),
         dict(ITEM, clearFlags="All", addFlags=["Red", "Blue"]), dict(ITEM, name="Shot 1")],
        [dict(ITEM, clipColor="Red"), dict(ITEM, addFlags=["Orange"]), dict(ITEM, enabled="no"),
         dict(ITEM, name="")]),
    "add_item_marker": (False, False, [dict(ITEM, frame=10, color="Red", markerName="n", note="x")],
                        [dict(ITEM, color="Red"), dict(ITEM, frame=-1, color="Red"),
                         dict(ITEM, frame=1, color="Orange"), dict(ITEM, frame=1, color="Red", duration=0)]),
    "delete_item_markers": (True, False, [dict(ITEM, confirm=True, color="All"), dict(ITEM, confirm=True, frame=3)],
                            [dict(ITEM, color="All"), dict(ITEM, confirm=False, color="All"),
                             dict(ITEM, confirm=True, color="Teal")]),
    "list_tracks": (False, True, [{}, {"trackType": "audio"}], [{"trackType": "film"}, {"x": 1}]),
    "add_track": (False, False, [{"trackType": "video"}, {"trackType": "audio", "audioSubType": "mono", "name": "VO"}],
                  [{}, {"trackType": "audio", "audioSubType": "quad"}, {"trackType": "video", "name": ""}]),
    "set_track": (False, False, [{"trackType": "video", "trackIndex": 2, "locked": True},
                                 {"trackType": "audio", "trackIndex": 1, "name": "Music", "enabled": False}],
                  [{"trackType": "video"}, {"trackType": "video", "trackIndex": 0, "locked": True},
                   {"trackType": "video", "trackIndex": 1, "locked": "yes"}]),
    "delete_track": (True, False, [{"confirm": True, "trackType": "video", "trackIndex": 2, "expectedName": "V2"}],
                     [{"trackType": "video", "trackIndex": 2}, {"confirm": True, "trackType": "video"},
                      {"confirm": True, "trackType": "video", "trackIndex": 2, "allowNonEmpty": "yes"}]),
    "duplicate_timeline": (False, False, [{"newName": "Copy"}, {"newName": "Copy", "timeline": "T"}],
                           [{}, {"newName": ""}, {"newName": "x" * 201}]),
    "create_compound_clip": (
        False, False,
        [{"trackType": "video", "trackIndex": 1, "itemIndexes": [1, 2], "expectedNames": ["a", "b"],
          "name": "CC", "startTimecode": "01:00:00:00"}],
        [{"trackType": "subtitle", "trackIndex": 1, "itemIndexes": [1]},
         {"trackType": "video", "trackIndex": 1, "itemIndexes": []},
         {"trackType": "video", "trackIndex": 1, "itemIndexes": [1], "startTimecode": "1:00"}]),
}


class EditingToolsTest(unittest.TestCase):
    def test_registration_and_annotations(self):
        for name, (destructive, read_only, _good, _bad) in EXPECTED.items():
            self.assertIn(name, TOOLS)
            ann = TOOLS[name].annotations
            self.assertEqual(ann["destructiveHint"], destructive, name)
            self.assertEqual(ann["readOnlyHint"], read_only, name)

    def test_schemas(self):
        for name in EXPECTED:
            s = TOOLS[name].input_schema
            self.assertEqual(s["type"], "object")
            self.assertIs(s["additionalProperties"], False)
            self.assertTrue(TOOLS[name].description)
            for prop, spec in s["properties"].items():
                self.assertTrue(spec.get("description"), "%s.%s" % (name, prop))
                for sub, subspec in (spec.get("properties") or {}).items():
                    self.assertTrue(subspec.get("description"), "%s.%s.%s" % (name, prop, sub))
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

    def test_arguments_are_not_interpolated(self):
        for name in EXPECTED:
            self.assertNotIn("%s", TOOLS[name].lua, name)

    @unittest.skipUnless(FUSCRIPT, "fuscript not installed")
    def test_lua_compiles(self):
        for name in EXPECTED:
            code = TOOLS[name].lua
            with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as f:
                f.write(code)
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
