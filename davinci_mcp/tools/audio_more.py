"""Audio mapping and sync tools: read and set the audio track mapping of a media pool clip or an audio timeline
item, and sync separate audio to video clips (AutoSyncAudio).

The clip writes open the Media page and the item write the Fairlight page (see editing._tool); reads do not
switch pages."""

import json

from . import READ_ONLY, WRITE, TOOLS, ToolError
from .editing import _ITEM_ADDRESS, _ITEM_REQUIRED, _schema, _tool

# Channels each track format holds (Resolve's README, "Audio Mapping").
_FORMATS = {"mono": 1, "stereo": 2, "lrc": 3, "lcr": 3, "lrcs": 4, "lcrs": 4, "quad": 4, "5.0": 5, "5.0_film": 5,
            "5.1": 6, "5.1_film": 6, "7.0": 7, "7.0_film": 7, "7.1": 8, "7.1_film": 8}
_FORMATS.update({"adaptive_%d" % n: n for n in range(1, 37)})

_CLIP_REF = {"type": "object", "additionalProperties": False,
             "properties": {"name": {"type": "string", "maxLength": 500, "description": "Clip name (use id when names repeat)."},
                            "id": {"type": "string", "maxLength": 100, "description": "Clip unique id from list_media_pool (preferred)."}},
             "description": "Media pool clip, by id (preferred) or name."}
_TYPE = {"type": "string", "enum": sorted(_FORMATS, key=lambda k: (_FORMATS[k], k)),
         "description": "Track format; it sets how many channels the track takes (mono 1, stereo 2, 5.1 6, 7.1 8, "
                        "adaptive_N N)."}
_CHANNELS = {"type": "array", "minItems": 1, "maxItems": 36, "items": {"type": "integer", "minimum": 0},
             "description": "Source channel for each channel of the track, 1-based across the clip's embedded "
                            "channels and then its linked audio files; 0 leaves a channel unconnected. The list "
                            "length must match the format."}
_MUTE = {"type": "boolean", "description": "Mute the track (default false)."}
_TRACK = {"type": "object", "additionalProperties": False, "required": ["type", "channels"],
          "properties": {"type": _TYPE, "channels": _CHANNELS, "mute": _MUTE}}

# Lua helpers for this module. They run after editing._HELPERS.
_EXTRA = r'''
local function need_clip_ref(ref)
  if ref == nil or ((ref.id == nil or ref.id == "") and (ref.name == nil or ref.name == "")) then
    fail("Give the clip's id or name.")
  end
  return find_clip(ref.name, ref.id)
end
-- Channels a mapping can route: the embedded ones plus those of every linked audio file.
local function source_channels(mapping)
  local n = tonumber((mapping or ""):match('"embedded_audio_channels"%s*:%s*(%d+)')) or 0
  local linked = (mapping or ""):match('"linked_audio"%s*:%s*(%b{})') or ""
  for ch in linked:gmatch('"channels"%s*:%s*(%d+)') do n = n + tonumber(ch) end
  return n
end
local function need_channels(mapping)
  local n = source_channels(mapping)
  if (args._maxChannel or 0) > n then
    fail("Channel " .. args._maxChannel .. " does not exist: the source has " .. n .. " channels. Resolve would "
         .. "accept it and leave the channel unconnected.")
  end
end
local function need_audio_item(a)
  if a.trackType ~= "audio" then fail("Use an item on an audio track (trackType \"audio\").") end
  return need_item(a, true)
end
local function clip_kind(c)
  local t = (c:GetClipProperty("Type") or ""):lower()
  local video = t:find("video") ~= nil
  local audio = t:find("audio") ~= nil or (tonumber(c:GetClipProperty("Audio Ch")) or 0) > 0
  return video, audio, t
end
'''


def _atool(name, description, schema, annotations, lua, timeout=30, page=None):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_EXTRA)


def _track_mapping(tracks):
    """JSON track_mapping for Resolve, and the highest source channel it routes."""
    out, highest = {}, 0
    for i, t in enumerate(tracks, 1):
        want = _FORMATS[t["type"]]
        if len(t["channels"]) != want:
            raise ToolError("Track %d is %s, which takes %d channel%s; %d given."
                            % (i, t["type"], want, "" if want == 1 else "s", len(t["channels"])))
        out[str(i)] = {"channel_idx": list(t["channels"]), "mute": bool(t.get("mute", False)), "type": t["type"]}
        highest = max([highest] + list(t["channels"]))
    return json.dumps({"track_mapping": out}), highest


def _decode(value):
    """Resolve returns mappings as JSON strings; give the "mapping" values back as objects."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "mapping" and isinstance(v, str):
                try:
                    v = json.loads(v)
                except ValueError:
                    pass
            out[k] = _decode(v)
        return out
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _wrap(name, prepare=None):
    spec = TOOLS[name]
    lua_handler = spec.handler

    def handler(client, args):
        args = dict(args or {})
        if prepare:
            prepare(args)
        return _decode(lua_handler(client, args))

    spec.handler = handler


# 1. get_clip_audio_mapping
_atool(
    "get_clip_audio_mapping",
    "Read the audio mapping of a media pool clip, as in Clip Attributes > Audio: the embedded channel count, "
    "linked audio files (from auto_sync_audio, with their offset in samples) and each audio track's format, "
    "source channels and mute state. Returns {clip, id, mapping:{embedded_audio_channels, linked_audio, "
    "track_mapping}}.",
    _schema({"clip": _CLIP_REF}, ["clip"]), READ_ONLY, lua=r'''
local c = need_clip_ref(args.clip)
return { clip = c:GetName(), id = c:GetUniqueId(), mapping = c:GetAudioMapping() }
''')

# 2. get_item_audio_mapping
_atool(
    "get_item_audio_mapping",
    "Read the source channel mapping of an item on an audio track: the one track the item plays, with its "
    "format, source channels and mute state, plus the source's embedded and linked channels. Returns "
    "{timeline, item, mapping}.",
    _schema(dict(_ITEM_ADDRESS), _ITEM_REQUIRED), READ_ONLY, lua=r'''
if args.trackType ~= "audio" then fail("Use an item on an audio track (trackType \"audio\").") end
local tl, it = need_item(args)
return { timeline = tl:GetName(), item = it:GetName(), mapping = it:GetSourceAudioChannelMapping() }
''')

# 3. set_clip_audio_mapping
_atool(
    "set_clip_audio_mapping",
    "Set the audio tracks of a media pool clip (Clip Attributes > Audio). tracks replaces the whole list, so it "
    "can also change how many tracks the clip has. Channel numbers count the embedded channels first, then "
    "each linked audio file's (see get_clip_audio_mapping). A channel past the source's count is refused: "
    "Resolve would accept it and leave the channel unconnected. Timeline items already cut from the clip keep "
    "their own mapping. Returns {ok, clip, mapping}.",
    _schema({"clip": _CLIP_REF,
             "tracks": {"type": "array", "minItems": 1, "maxItems": 36, "items": _TRACK,
                        "description": "Audio tracks in order: [{type, channels, mute}]."}},
            ["clip", "tracks"]),
    WRITE, page="media", lua=r'''
local c = need_clip_ref(args.clip)
need_channels(c:GetAudioMapping())
if not c:SetAudioMapping(args._mapping) then fail("Resolve refused the audio mapping for '" .. c:GetName() .. "'.") end
return { ok = true, clip = c:GetName(), mapping = c:GetAudioMapping() }
''')

# 4. set_item_audio_mapping
_atool(
    "set_item_audio_mapping",
    "Set which source channels an item on an audio track plays, and its format and mute state (one track per "
    "item; Resolve refuses more). Channel numbers count the source's embedded channels first, then its "
    "linked audio files' (see get_item_audio_mapping); a channel past that count is refused. Returns {ok, "
    "timeline, item, mapping}.",
    _schema(dict(_ITEM_ADDRESS, type=_TYPE, channels=_CHANNELS, mute=_MUTE), _ITEM_REQUIRED + ["type", "channels"]),
    WRITE, page="fairlight", lua=r'''
local tl, it = need_audio_item(args)
need_channels(it:GetSourceAudioChannelMapping())
if not it:SetSourceAudioChannelMapping(args._mapping) then fail("Resolve refused the mapping for '" .. it:GetName() .. "'.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), mapping = it:GetSourceAudioChannelMapping() })
''')

# 5. auto_sync_audio
_atool(
    "auto_sync_audio",
    "Sync separately recorded audio to video clips in the media pool (Auto Sync Audio), by waveform or by "
    "timecode. Give at least one video clip and one audio clip. The audio file is linked to the video clip as "
    "an audio track, with its offset in samples; no new clip is made, and a second sync replaces the link. "
    "Without retainEmbeddedAudio the video clip plays only the synced audio; with it, the camera's own audio "
    "stays as the first track. Returns {ok, mode, clips:[{clip, id, mapping}]} with the video "
    "clips' mappings read back.",
    _schema({"clips": {"type": "array", "minItems": 2, "maxItems": 200, "items": _CLIP_REF,
                       "description": "Video and audio clips to sync."},
             "mode": {"type": "string", "enum": ["waveform", "timecode"], "description": "Sync by (default waveform)."},
             "channel": {"type": "integer", "minimum": 1, "maximum": 64,
                         "description": "Waveform mode: the audio channel to compare (default 1)."},
             "retainEmbeddedAudio": {"type": "boolean", "description": "Keep the video clip's own audio (default false)."},
             "retainVideoMetadata": {"type": "boolean", "description": "Keep the video clip's metadata (default false)."}},
            ["clips"]),
    WRITE, timeout=300, page="media", lua=r'''
local list, seen, videos, nAudio = {}, {}, {}, 0
for _, ref in ipairs(args.clips) do
  local c = need_clip_ref(ref)
  if not seen[c:GetUniqueId()] then
    seen[c:GetUniqueId()] = true
    list[#list + 1] = c
    local v, a = clip_kind(c)
    if v then videos[#videos + 1] = c elseif a then nAudio = nAudio + 1 end
  end
end
if #videos == 0 or nAudio == 0 then fail("Give at least one video clip and one audio-only clip.") end
local mode = (args.mode == "timecode") and resolve.AUDIO_SYNC_TIMECODE or resolve.AUDIO_SYNC_WAVEFORM
local settings = { [resolve.AUDIO_SYNC_MODE] = mode }
if args.channel and args.mode ~= "timecode" then settings[resolve.AUDIO_SYNC_CHANNEL_NUMBER] = args.channel end
if args.retainEmbeddedAudio ~= nil then settings[resolve.AUDIO_SYNC_RETAIN_EMBEDDED_AUDIO] = args.retainEmbeddedAudio end
if args.retainVideoMetadata ~= nil then settings[resolve.AUDIO_SYNC_RETAIN_VIDEO_METADATA] = args.retainVideoMetadata end
if not need_project():GetMediaPool():AutoSyncAudio(list, settings) then
  fail("Resolve could not sync these clips (no match by " .. (args.mode or "waveform") .. "?).")
end
local out = {}
for _, c in ipairs(videos) do out[#out + 1] = { clip = c:GetName(), id = c:GetUniqueId(), mapping = c:GetAudioMapping() } end
return { ok = true, mode = args.mode or "waveform", clips = out }
''')


def _prepare_clip(args):
    args["_mapping"], args["_maxChannel"] = _track_mapping(args["tracks"])


def _prepare_item(args):
    args["_mapping"], args["_maxChannel"] = _track_mapping([{k: args[k] for k in ("type", "channels", "mute") if k in args}])


for _name in ("get_clip_audio_mapping", "get_item_audio_mapping", "auto_sync_audio"):
    _wrap(_name)
_wrap("set_clip_audio_mapping", _prepare_clip)
_wrap("set_item_audio_mapping", _prepare_item)
