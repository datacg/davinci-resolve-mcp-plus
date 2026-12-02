"""More Edit-page tools: a frame or a thumbnail grid of an item, a timeline or a media pool clip; clip fades;
transition duration; auto-align clips; remove silence. Writes to the timeline open the Edit page (see editing._tool);
the image exports only write files and do not switch pages."""

from . import WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _CONFIRM, _ITEM_ADDRESS, _ITEM_REQUIRED, _TIMELINE, _schema, _tool
from .edit_extras import _EXTRA as _EDIT_EXTRA, _ITEM_REF

_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}
_IMAGE_PATH = dict(_ABS, description="Absolute output path ending in .png, .jpg or .tif; the folder must exist and the "
                                     "file must not.")
_MAXDIM = {"type": "integer", "minimum": 16, "maximum": 16384, "description": "Longest edge in pixels (default: full size)."}
_QUALITY = {"type": "integer", "minimum": 1, "maximum": 100, "description": "JPEG quality (default 100)."}

_MORE = r'''
local function need_image_path(path, exts)
  if not is_abs(path) then fail("Path must be absolute.") end
  local e = (path:match("%.([%w]+)$") or ""):lower()
  if not exts[e] then fail("Use a file name ending in one of: " .. table.concat((function()
    local t = {} for k in pairs(exts) do t[#t + 1] = "." .. k end table.sort(t) return t end)(), ", ") .. ".") end
  local parent = path:match("^(.*)[/\\][^/\\]+$")
  if parent and parent:match("^%a:$") then parent = parent .. "/" end
  if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
  if bmd.fileexists(path) or bmd.direxists(path) then fail("File exists: " .. path .. "; choose another name.") end
end
local IMAGE = { png = true, jpg = true, jpeg = true, tif = true, tiff = true }
local function image_opts(args)
  local o = { outputType = "file", filePath = args.path }
  if args.maxDimension then o.maxDimension = args.maxDimension end
  if args.quality then o.quality = args.quality end
  return o
end
local function span(it) return { name = it:GetName(), start = it:GetStart(), ["end"] = it:GetEnd() } end
local function track_spans(tl, ttype, tidx)
  local out = {}
  for _, x in ipairs(tl:GetItemListInTrack(ttype, tidx) or {}) do out[#out + 1] = span(x) end
  return out
end
'''


def _mtool(name, description, schema, annotations, lua, timeout=30, page="edit"):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_EDIT_EXTRA + _MORE)


# 1. export_item_frame
_mtool(
    "export_item_frame",
    "Save one frame of a timeline item as a still image, as Resolve renders it with the item's effects and "
    "grade. offset counts frames from the item's first frame (0-based). region crops to part of the frame "
    "(fractions 0 to 1; .png and .jpg only). Returns {ok, path, item, offset, width, height}.",
    _schema(dict(_ITEM_ADDRESS,
                 offset={"type": "integer", "minimum": 0, "description": "0-based frame offset from the item's start."},
                 path=_IMAGE_PATH, maxDimension=_MAXDIM, quality=_QUALITY,
                 region={"type": "object", "additionalProperties": False, "required": ["x", "y", "width", "height"],
                         "description": "Part of the frame to save, as fractions of its width and height.",
                         "properties": {"x": {"type": "number", "minimum": 0, "maximum": 1, "description": "Left edge."},
                                        "y": {"type": "number", "minimum": 0, "maximum": 1, "description": "Top edge."},
                                        "width": {"type": "number", "minimum": 0.001, "maximum": 1, "description": "Width."},
                                        "height": {"type": "number", "minimum": 0.001, "maximum": 1, "description": "Height."}}}),
            _ITEM_REQUIRED + ["offset", "path"]),
    WRITE, timeout=60, page=None, lua=r'''
need_image_path(args.path, args.region and { png = true, jpg = true, jpeg = true } or IMAGE)
local tl, it = need_item(args)
not_transition(it)
if args.offset >= it:GetDuration() then
  fail("offset " .. args.offset .. " is past the item's end; it is " .. it:GetDuration() .. " frames long.")
end
local o = image_opts(args)
if args.region then
  if args.region.x + args.region.width > 1 or args.region.y + args.region.height > 1 then fail("region goes past the frame.") end
  o.roiX, o.roiY, o.roiWidth, o.roiHeight = args.region.x, args.region.y, args.region.width, args.region.height
end
local res = it:ExportFrame(args.offset, o) or {}
if not res.success then fail("Resolve could not export the frame: " .. tostring(res.error or "no reason given") .. ".") end
return { ok = true, timeline = tl:GetName(), item = it:GetName(), offset = args.offset, path = args.path,
         width = res.width, height = res.height }
''')

# 2. export_thumbnails
_mtool(
    "export_thumbnails",
    "Save a grid of frames as one image, to look at a timeline, an item or a media pool clip at a glance. "
    "source is \"timeline\" (frame in the timeline's own numbering), \"item\" (frame = offset from the item's "
    "start; give the item address) or \"clip\" (frame = offset into the clip; give clipName or clipId). "
    "Each cell shows its label (default: the frame number). Cells fill left to right, top to bottom, and "
    "maxDimension caps the whole grid. Returns {ok, path, columns, rows, width, height, cellWidth, "
    "cellHeight}.",
    _schema({"source": {"type": "string", "enum": ["timeline", "item", "clip"], "description": "What to take frames from."},
             "frames": {"type": "array", "minItems": 1, "maxItems": 100, "description": "Frames for the cells, in order.",
                        "items": {"type": "object", "additionalProperties": False, "required": ["frame"],
                                  "properties": {"frame": {"type": "integer", "minimum": 0, "description": "Frame (see source)."},
                                                 "label": {"type": "string", "maxLength": 100, "description": "Cell label."}}}},
             "path": _IMAGE_PATH, "maxDimension": _MAXDIM, "quality": _QUALITY,
             "trackType": _ITEM_ADDRESS["trackType"], "trackIndex": _ITEM_ADDRESS["trackIndex"],
             "itemIndex": _ITEM_ADDRESS["itemIndex"], "expectedName": _ITEM_ADDRESS["expectedName"],
             "clipName": {"type": "string", "maxLength": 500, "description": "Media pool clip name (source clip)."},
             "clipId": {"type": "string", "maxLength": 100, "description": "Media pool clip unique id (source clip)."},
             "timeline": _TIMELINE}, ["source", "frames", "path"]),
    WRITE, timeout=120, page=None, lua=r'''
need_image_path(args.path, IMAGE)
local obj, base, limit, label
if args.source == "timeline" then
  local tl = need_timeline(args.timeline)
  obj, base, limit, label = tl, tl:GetStartFrame(), tl:GetEndFrame(), "timeline '" .. tl:GetName() .. "'"
  for _, f in ipairs(args.frames) do
    if f.frame < base or f.frame >= limit then
      fail("Frame " .. f.frame .. " is outside the timeline (" .. base .. " to " .. (limit - 1) .. ").")
    end
  end
elseif args.source == "item" then
  if not (args.trackType and args.trackIndex and args.itemIndex) then fail("source item needs trackType, trackIndex and itemIndex.") end
  local _, it = need_item(args)
  not_transition(it)
  obj, base, limit, label = it, 0, it:GetDuration(), "item '" .. it:GetName() .. "'"
else
  if not args.clipName and not args.clipId then fail("source clip needs clipName or clipId.") end
  local c = find_clip(args.clipName, args.clipId)
  local frames = tonumber(c:GetClipProperty("Frames")) or 0
  obj, base, limit, label = c, 0, frames > 0 and frames or nil, "clip '" .. c:GetName() .. "'"
end
local list = {}
for _, f in ipairs(args.frames) do
  local off = f.frame - base
  if limit and args.source ~= "timeline" and off >= limit then
    fail("Frame " .. f.frame .. " is past the end of the " .. label .. " (" .. limit .. " frames).")
  end
  list[#list + 1] = { frameOffset = off, label = f.label or tostring(f.frame) }
end
local res = obj:ExportThumbnails(list, image_opts(args)) or {}
if not res.success then fail("Resolve could not export the thumbnails: " .. tostring(res.error or "no reason given") .. ".") end
return { ok = true, path = args.path, source = label, columns = res.columns, rows = res.rows, width = res.width,
         height = res.height, cellWidth = res.cellWidth, cellHeight = res.cellHeight }
''')

# 3. set_item_fades
_mtool(
    "set_item_fades",
    "Set the fade-in and/or fade-out length, in frames, of a timeline item's video or audio fader (0 removes "
    "it). Returns {ok, item, fadeIn, fadeOut}.",
    _schema(dict(_ITEM_ADDRESS,
                 fadeIn={"type": "integer", "minimum": 0, "description": "Fade-in length in frames."},
                 fadeOut={"type": "integer", "minimum": 0, "description": "Fade-out length in frames."}), _ITEM_REQUIRED),
    WRITE_IDEMPOTENT, lua=r'''
if args.fadeIn == nil and args.fadeOut == nil then fail("Give fadeIn and/or fadeOut.") end
local tl, it = need_item(args, true)
not_transition(it)
local d = it:GetDuration()
if (args.fadeIn or 0) + (args.fadeOut or 0) > d then fail("The fades are longer than the item (" .. d .. " frames).") end
local f = {}
if args.fadeIn ~= nil then f.FadeIn = args.fadeIn end
if args.fadeOut ~= nil then f.FadeOut = args.fadeOut end
if not it:SetFades(f) then fail("Resolve could not set the fades.") end
local now = it:GetFades() or {}
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), fadeIn = now.FadeIn, fadeOut = now.FadeOut })
''')

# 4. set_transition_duration
_mtool(
    "set_transition_duration",
    "Change the length, in frames, of a transition on a track (address it like an item; get_timeline_items "
    "lists transitions). Resolve shortens it to the media available around the edit, so the result reports "
    "the length it took. The alignment cannot be changed through the API; set it when adding the "
    "transition. Returns {ok, transition, duration, alignment, start, end}.",
    _schema(dict(_ITEM_ADDRESS, duration={"type": "integer", "minimum": 1, "maximum": 10000,
                                          "description": "New length in frames."}), _ITEM_REQUIRED + ["duration"]),
    WRITE_IDEMPOTENT, lua=r'''
local tl, tr = need_item(args, true)
local ok, t = pcall(function() return tr:GetType() end)
if not ok or t ~= "transition" then fail("Item '" .. tostring(tr:GetName()) .. "' is not a transition.") end
if not tr:SetProperty("TransitionDuration", args.duration) then fail("Resolve refused the duration " .. args.duration .. ".") end
local got = tr:GetProperty("TransitionDuration")
return with_switch({ ok = true, timeline = tl:GetName(), transition = tr:GetName(), duration = got,
                     shortened = got ~= args.duration, alignment = tr:GetProperty("TransitionAlignment"),
                     start = tr:GetStart(), ["end"] = tr:GetEnd() })
''')

# 5. auto_align_clips
_mtool(
    "auto_align_clips",
    "Line up clips on different tracks by timecode or by audio waveform, like the clip menu's Auto Align "
    "Clips. With waveform, waveformTrack picks the audio channel to compare (a number, \"mix\" or "
    "\"automatic\"; default 1). Returns {ok, using, items:[{name, track, before, after}]}.",
    _schema({"items": {"type": "array", "minItems": 2, "maxItems": 50, "items": _ITEM_REF,
                       "description": "Items to align (on different tracks)."},
             "using": {"type": "string", "enum": ["timecode", "waveform"], "description": "Default timecode."},
             "waveformTrack": {"type": "string", "maxLength": 10,
                               "description": "Channel number, \"mix\" or \"automatic\" (waveform only)."},
             "timeline": _TIMELINE}, ["items"]),
    WRITE, timeout=120, lua=r'''
local tl = need_active_timeline(args.timeline)
local list, seen = {}, {}
for _, ref in ipairs(args.items) do
  local _, it = need_item({ timeline = args.timeline, trackType = ref.trackType, trackIndex = ref.trackIndex,
                            itemIndex = ref.itemIndex, expectedName = ref.expectedName }, true)
  not_transition(it)
  if not seen[it:GetUniqueId()] then seen[it:GetUniqueId()] = true; list[#list + 1] = it end
end
if #list < 2 then fail("Give at least two different items.") end
local using = args.using or "timecode"
local o = { SyncUsing = using == "waveform" and resolve.AUTO_ALIGN_CLIPS_USING_WAVEFORM or resolve.AUTO_ALIGN_CLIPS_USING_TIMECODE }
if args.waveformTrack then
  if using ~= "waveform" then fail("waveformTrack is for using:waveform.") end
  local w = args.waveformTrack:lower()
  if w == "mix" then o.UseTrack = resolve.AUTO_ALIGN_CLIPS_WAVEFORM_TRACK_MIX
  elseif w == "automatic" then o.UseTrack = resolve.AUTO_ALIGN_CLIPS_WAVEFORM_TRACK_AUTOMATIC
  elseif tonumber(w) and tonumber(w) >= 1 then o.UseTrack = math.floor(tonumber(w))
  else fail("waveformTrack must be a channel number, \"mix\" or \"automatic\".") end
end
local before = {}
for i, it in ipairs(list) do before[i] = it:GetStart() end
if not tl:AutoAlignClips(list, o) then fail("Resolve could not align the clips.") end
local out = {}
for i, it in ipairs(list) do
  local tt, ti = track_of(it)
  out[i] = { name = it:GetName(), track = tostring(tt) .. tostring(ti), before = before[i], after = it:GetStart() }
end
return with_switch({ ok = true, timeline = tl:GetName(), using = using, items = out })
''')

# 6. remove_silence
_mtool(
    "remove_silence",
    "Cut the silent parts out of one audio item and close the gaps (ripple). Resolve ripples every unlocked "
    "track, so by default the tool locks the other tracks for the call and only this track changes; "
    "allTracks:true lets the cut run through every track (video included). Irreversible except via "
    "Resolve's Undo. Requires confirm:true after the user agreed. Returns {ok, item, before, after} with "
    "the track's items.",
    _schema(dict(_ITEM_ADDRESS, confirm=_CONFIRM,
                 threshold={"type": "number", "minimum": -100, "maximum": 10, "description": "Silence level in dB (default -25)."},
                 minimumToStrip={"type": "integer", "minimum": 1,
                                 "description": "Shortest silence to cut, in frames (default: one second)."},
                 preHead={"type": "integer", "minimum": 0, "description": "Frames kept before each sound (default 0)."},
                 postTail={"type": "integer", "minimum": 0, "description": "Frames kept after each sound (default 0)."},
                 crossFade={"type": "boolean", "description": "Add cross-fades at the cuts (default false)."},
                 allTracks={"type": "boolean", "description": "Let the ripple cut every unlocked track (default false)."}),
            _ITEM_REQUIRED + ["confirm"]),
    DESTRUCTIVE, timeout=300, lua=r'''
if args.trackType ~= "audio" then fail("Silence is removed from audio items; give trackType audio.") end
local tl, it = need_item(args, true)
not_transition(it)
local o = {}
for _, k in ipairs({ "threshold", "minimumToStrip", "preHead", "postTail" }) do if args[k] ~= nil then o[k] = args[k] end end
if args.crossFade ~= nil then o.crossFadeAudio = args.crossFade end
local locked = {}
if not args.allTracks then
  for _, kind in ipairs({ "video", "audio", "subtitle" }) do
    for i = 1, tl:GetTrackCount(kind) or 0 do
      if not (kind == "audio" and i == args.trackIndex) and not tl:GetIsTrackLocked(kind, i) then
        if not tl:SetTrackLock(kind, i, true) then
          for _, l in ipairs(locked) do tl:SetTrackLock(l[1], l[2], false) end
          fail("Resolve could not lock " .. kind .. i .. " to keep it out of the cut.")
        end
        locked[#locked + 1] = { kind, i }
      end
    end
  end
end
local before = track_spans(tl, "audio", args.trackIndex)
local ok, res = pcall(function() return it:RippleDeleteSilence(o) end)
for _, l in ipairs(locked) do tl:SetTrackLock(l[1], l[2], false) end
if not ok then fail("Resolve failed: " .. tostring(res)) end
if not res then fail("Resolve could not remove the silence.") end
return with_switch({ ok = true, timeline = tl:GetName(), track = "audio" .. args.trackIndex, allTracks = args.allTracks == true,
                     before = before, after = track_spans(tl, "audio", args.trackIndex) })
''')
