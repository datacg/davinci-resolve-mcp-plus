import json
import os
import subprocess
import tempfile
import unittest

from davinci_mcp.tools import TOOLS, ToolError, validate_args
from davinci_mcp.tools import audio_more
from tests.test_tools_editing import FUSCRIPT

ITEM = {"trackType": "audio", "trackIndex": 1, "itemIndex": 1}
CLIP = {"id": "abc"}

# name -> (destructive, readOnly, good args list, bad args list)
EXPECTED = {
    "get_clip_audio_mapping": (False, True, [{"clip": CLIP}, {"clip": {"name": "a.wav"}}], [{}, {"clip": {"path": "x"}}]),
    "get_item_audio_mapping": (False, True, [dict(ITEM), dict(ITEM, timeline="T")], [{}, {"trackIndex": 1}]),
    "set_clip_audio_mapping": (False, False,
                               [{"clip": CLIP, "tracks": [{"type": "stereo", "channels": [1, 2]}]},
                                {"clip": CLIP, "tracks": [{"type": "mono", "channels": [0], "mute": True},
                                                          {"type": "5.1", "channels": [1, 2, 3, 4, 5, 6]}]}],
                               [{"clip": CLIP}, {"clip": CLIP, "tracks": []},
                                {"clip": CLIP, "tracks": [{"type": "banana", "channels": [1]}]},
                                {"clip": CLIP, "tracks": [{"type": "mono", "channels": [-1]}]}]),
    "set_item_audio_mapping": (False, False, [dict(ITEM, type="mono", channels=[3]), dict(ITEM, type="stereo", channels=[1, 2], mute=True)],
                               [dict(ITEM), dict(ITEM, type="mono"), dict(ITEM, type="quad", channels=[])]),
    "auto_sync_audio": (False, False, [{"clips": [CLIP, {"name": "b.wav"}]},
                                       {"clips": [CLIP, CLIP], "mode": "timecode", "retainEmbeddedAudio": True}],
                        [{"clips": [CLIP]}, {"clips": [CLIP, CLIP], "mode": "marker"}, {"clips": [CLIP, CLIP], "channel": 0}]),
}

PAGES = {"set_clip_audio_mapping": "media", "auto_sync_audio": "media", "set_item_audio_mapping": "fairlight"}


class FakeClient:
    def __init__(self, result):
        self.result, self.args = result, None

    def run(self, code, args=None, timeout=None, max_kb=None):
        self.args = args
        return {"result": self.result}


class AudioMoreToolsTest(unittest.TestCase):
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
                self.assertNotIn("open_page(", lua.split("local function clip_kind")[-1], name)

    def test_track_mapping(self):
        text, highest = audio_more._track_mapping([{"type": "stereo", "channels": [1, 4], "mute": True},
                                                   {"type": "mono", "channels": [0]}])
        self.assertEqual(json.loads(text), {"track_mapping": {"1": {"channel_idx": [1, 4], "mute": True, "type": "stereo"},
                                                              "2": {"channel_idx": [0], "mute": False, "type": "mono"}}})
        self.assertEqual(highest, 4)
        with self.assertRaises(ToolError):
            audio_more._track_mapping([{"type": "5.1", "channels": [1, 2]}])

    def test_handlers_pass_mapping_and_decode(self):
        mapping = '{"embedded_audio_channels":4,"linked_audio":{},"track_mapping":{}}'
        fake = FakeClient({"ok": True, "clip": "2024", "mapping": mapping})
        out = TOOLS["set_clip_audio_mapping"].handler(fake, {"clip": CLIP, "tracks": [{"type": "mono", "channels": [3]}]})
        self.assertEqual(fake.args["_maxChannel"], 3)
        self.assertEqual(json.loads(fake.args["_mapping"])["track_mapping"]["1"]["channel_idx"], [3])
        self.assertEqual(out["mapping"]["embedded_audio_channels"], 4)
        self.assertEqual(out["clip"], "2024")
        fake = FakeClient({"ok": True, "mapping": mapping})
        TOOLS["set_item_audio_mapping"].handler(fake, dict(ITEM, type="stereo", channels=[2, 2]))
        self.assertEqual(fake.args["_maxChannel"], 2)
        with self.assertRaises(ToolError):
            TOOLS["set_item_audio_mapping"].handler(fake, dict(ITEM, type="stereo", channels=[2]))

    def test_channels_checked_before_set(self):
        for name, call in (("set_clip_audio_mapping", "SetAudioMapping"), ("set_item_audio_mapping", "SetSourceAudioChannelMapping")):
            lua = TOOLS[name].lua
            self.assertLess(lua.rindex("need_channels("), lua.rindex(call + "(args._mapping)"), name)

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
