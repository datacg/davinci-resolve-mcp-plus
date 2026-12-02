"""Edit-page tools: inspect and change timeline items, item markers, tracks, duplicate timelines, compound clips."""

from . import lua_tool, READ_ONLY, WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE

_TIMELINE = {"type": "string", "maxLength": 200,
             "description": "Timeline name. Omit to use the current timeline."}
_TRACK_TYPES = ["video", "audio", "subtitle"]
_CONFIRM = {"type": "boolean", "enum": [True], "description": "Must be true to confirm this irreversible action."}
_MARKER_COLORS = ["Blue", "Cyan", "Green", "Yellow", "Red", "Pink", "Purple", "Fuchsia", "Rose",
                  "Lavender", "Sky", "Mint", "Lemon", "Sand", "Cocoa", "Cream"]
_FLAG_COLORS = list(_MARKER_COLORS)
_CLIP_COLORS = ["Orange", "Apricot", "Yellow", "Lime", "Olive", "Green", "Teal", "Navy", "Blue", "Purple",
                "Violet", "Pink", "Tan", "Beige", "Brown", "Chocolate"]
_AUDIO_SUBTYPES = ["mono", "stereo", "5.1", "5.1film", "7.1", "7.1film"] + ["adaptive%d" % n for n in range(1, 25)]

# Enum-valued item properties: the value is the suffix of a resolve.* constant (prefix + value).
_ENUM_PROPS = {
    "CompositeMode": ("COMPOSITE_", ["NORMAL", "ADD", "SUBTRACT", "DIFF", "MULTIPLY", "SCREEN", "OVERLAY",
                                     "HARDLIGHT", "SOFTLIGHT", "DARKEN", "LIGHTEN", "COLOR_DODGE", "COLOR_BURN",
                                     "EXCLUSION", "HUE", "SATURATE", "COLORIZE", "LUMA_MASK", "DIVIDE",
                                     "LINEAR_DODGE", "LINEAR_BURN", "LINEAR_LIGHT", "VIVID_LIGHT", "PIN_LIGHT",
                                     "HARD_MIX", "LIGHTER_COLOR", "DARKER_COLOR", "FOREGROUND", "ALPHA",
                                     "INVERTED_ALPHA", "LUM", "INVERTED_LUM"]),
    "Scaling": ("SCALE_", ["USE_PROJECT", "CROP", "FIT", "FILL", "STRETCH"]),
    "ResizeFilter": ("RESIZE_FILTER_", ["USE_PROJECT", "SHARPER", "SMOOTHER", "BICUBIC", "BILINEAR", "BESSEL",
                                        "BOX", "CATMULL_ROM", "CUBIC", "GAUSSIAN", "LANCZOS", "MITCHELL",
                                        "NEAREST_NEIGHBOR", "QUADRATIC", "SINC", "LINEAR"]),
    "RetimeProcess": ("RETIME_", ["USE_PROJECT", "NEAREST", "FRAME_BLEND", "OPTICAL_FLOW"]),
    "MotionEstimation": ("MOTION_EST_", ["USE_PROJECT", "STANDARD_FASTER", "STANDARD_BETTER", "ENHANCED_FASTER",
                                         "ENHANCED_BETTER", "SPEED_WARP_FASTER", "SPEED_WARP_BETTER"]),
    "DynamicZoomEase": ("DYNAMIC_ZOOM_EASE_", ["LINEAR", "IN", "OUT", "IN_AND_OUT"]),
}


def _num(desc, lo=None, hi=None):
    spec = {"type": "number", "description": desc}
    if lo is not None:
        spec["minimum"] = lo
    if hi is not None:
        spec["maximum"] = hi
    return spec


def _bool(desc):
    return {"type": "boolean", "description": desc}


_ITEM_PROPS = {
    "TransformEnabled": _bool("Enable the Transform section."),
    "Pan": _num("Horizontal position in pixels (about -4x to 4x the width)."),
    "Tilt": _num("Vertical position in pixels (about -4x to 4x the height)."),
    "ZoomX": _num("Horizontal zoom, 1.0 = 100%.", 0, 100),
    "ZoomY": _num("Vertical zoom, 1.0 = 100%.", 0, 100),
    "ZoomGang": _bool("Link ZoomX and ZoomY."),
    "RotationAngle": _num("Rotation in degrees.", -360, 360),
    "AnchorPointX": _num("Anchor point X in pixels."),
    "AnchorPointY": _num("Anchor point Y in pixels."),
    "Pitch": _num("3D pitch.", -1.5, 1.5),
    "Yaw": _num("3D yaw.", -1.5, 1.5),
    "FlipX": _bool("Flip horizontally."),
    "FlipY": _bool("Flip vertically."),
    "CroppingEnabled": _bool("Enable the Cropping section."),
    "CropLeft": _num("Crop from the left in pixels.", 0),
    "CropRight": _num("Crop from the right in pixels.", 0),
    "CropTop": _num("Crop from the top in pixels.", 0),
    "CropBottom": _num("Crop from the bottom in pixels.", 0),
    "CropSoftness": _num("Crop edge softness.", -100, 100),
    "CropRetain": _bool("Retain image position when cropping."),
    "DynamicZoomEnabled": _bool("Enable the Dynamic Zoom section."),
    "CompositeEnabled": _bool("Enable the Composite section."),
    "Opacity": _num("Opacity in percent.", 0, 100),
    "LensCorrectionEnabled": _bool("Enable the Lens Correction section."),
    "Distortion": _num("Lens distortion.", -1, 1),
    "RetimeAndScalingEnabled": _bool("Enable the Retime and Scaling section."),
    "AudioVolumeEnabled": _bool("Enable the clip volume filter."),
    "AudioVolume": _num("Clip volume in dB.", -100, 30),
    "AudioPanEnabled": _bool("Enable the clip pan filter."),
    "AudioPan": _num("Clip pan, -100 (left) to 100 (right).", -100, 100),
    "AudioPitchEnabled": _bool("Enable the clip pitch filter."),
    "AudioPitchSemiTones": _num("Pitch shift in semitones.", -24, 24),
    "AudioPitchCents": _num("Pitch shift in cents.", -100, 100),
}
for _key, (_prefix, _values) in _ENUM_PROPS.items():
    _ITEM_PROPS[_key] = {"type": "string", "enum": _values,
                         "description": "One of the resolve.%s* constants, given without the prefix." % _prefix}

_ITEM_ADDRESS = {
    "trackType": {"type": "string", "enum": _TRACK_TYPES, "description": "Track type."},
    "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track number."},
    "itemIndex": {"type": "integer", "minimum": 1,
                  "description": "1-based position of the item on the track, as returned by get_timeline_items."},
    "expectedName": {"type": "string", "maxLength": 500,
                     "description": "Item name from get_timeline_items; the call is refused if the item there has another name."},
    "timeline": _TIMELINE,
}
_ITEM_REQUIRED = ["trackType", "trackIndex", "itemIndex"]

# Lua helpers shared by the chunks in this module (appended after the common PRELUDE).
_HELPERS = r'''
local function is_current(tl)
  local cur = need_project():GetCurrentTimeline()
  return cur ~= nil and cur:GetUniqueId() == tl:GetUniqueId()
end
-- Resolve 21.2 applies track edits (enable, lock, delete) only to the current timeline and reads
-- wrong track states from the others, so every edit first makes its timeline the current one.
local switched = false
local function need_active_timeline(name)
  local tl = need_timeline(name)
  if not is_current(tl) then
    if not need_project():SetCurrentTimeline(tl) then
      fail("Resolve could not switch to timeline '" .. tostring(tl:GetName()) .. "' to edit it.")
    end
    switched = true
  end
  return tl
end
local function with_switch(res)
  if switched then res.switchedToTimeline = res.timeline or true end
  return res
end
local function need_track(tl, ttype, tidx)
  local count = tl:GetTrackCount(ttype) or 0
  if tidx > count then
    fail("Track " .. ttype .. tidx .. " does not exist; the timeline has " .. count .. " " .. ttype .. " track(s).")
  end
end
local function need_item(a, active)
  local tl = active and need_active_timeline(a.timeline) or need_timeline(a.timeline)
  need_track(tl, a.trackType, a.trackIndex)
  local items = tl:GetItemListInTrack(a.trackType, a.trackIndex) or {}
  local it = items[a.itemIndex]
  if not it then
    fail("No item #" .. a.itemIndex .. " on " .. a.trackType .. a.trackIndex .. "; the track has " .. #items .. " item(s).")
  end
  if a.expectedName ~= nil and it:GetName() ~= a.expectedName then
    fail("Item #" .. a.itemIndex .. " is now '" .. tostring(it:GetName()) .. "', not '" .. tostring(a.expectedName) ..
         "'; the track changed, re-run get_timeline_items.")
  end
  return tl, it
end
local function item_props(it)
  if type(it.GetProperties) == "function" then return it:GetProperties() or {} end
  return it:GetProperty() or {}
end
-- Write tools open the page their feature belongs to and leave it open. Resolve 21.2 refuses some calls
-- on another page (ExportLUT outside the Color page), and leaving the page as it is means no page switch
-- follows a change to the timeline (see WINDOWS.md, the transport crash).
local function open_page(page)
  if resolve:GetCurrentPage() ~= page and not resolve:OpenPage(page) then
    fail("Resolve could not open the " .. page .. " page.")
  end
end
local function sorted_markers(m)
  local keys, out = {}, {}
  for k in pairs(m or {}) do if type(k) == "number" then keys[#keys + 1] = k end end
  table.sort(keys)
  for _, k in ipairs(keys) do
    local v = m[k]
    out[#out + 1] = { frame = k, color = v.color, name = v.name, note = v.note, duration = v.duration,
                      customData = v.customData }
  end
  return out
end
'''


def _schema(props, required=None):
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


_SWITCH_NOTE = "The timeline becomes the current one (Resolve edits tracks reliably only there). "
_PAGE_NOTE = "Opens the %s page and leaves it open. "


def _note(description, note, marker):
    if marker in description:
        return description
    head, sep, tail = description.rpartition("Returns {")
    if not sep:
        return description + " " + note.strip()
    return head + note + sep + tail


def _tool(name, description, schema, annotations, lua, timeout=30, page=None, helpers=""):
    if "need_active_timeline" in lua or "need_item(args, true)" in lua:
        description = _note(description, _SWITCH_NOTE, "becomes the current one")
    if page:
        description = _note(description, _PAGE_NOTE % page.capitalize(), "Opens the %s page" % page.capitalize())
        lua = "open_page(%r)\n%s" % (page, lua)
    lua_tool(name, description, schema, annotations, timeout=timeout, lua=_HELPERS + helpers + lua)


# 1. get_timeline_item
_tool(
    "get_timeline_item",
    "Describe one timeline item addressed by track and 1-based position (see get_timeline_items): type, "
    "timing, unused media before and after the edit points (handles, used by trim_timeline_item), speed, "
    "clip color, flags, enabled state, its own markers (frames in the source media, counted from its first frame) "
    "and every Inspector property Resolve exposes (transform, crop, composite, retime, audio). Titles and "
    "generators may expose no properties. Returns {timeline, track, index, name, ...}.",
    _schema(dict(_ITEM_ADDRESS), _ITEM_REQUIRED), READ_ONLY, lua=r'''
local tl, it = need_item(args)
local mp = it:GetMediaPoolItem()
local okT, itype = pcall(function() return it:GetType() end)
local linked = {}
local okL, li = pcall(function() return it:GetLinkedItems() end)
if okL and type(li) == "table" then
  for _, x in ipairs(li) do
    local okP, tp = pcall(function() return x:GetTrackTypeAndIndex() end)
    linked[#linked + 1] = { name = x:GetName(), trackType = okP and tp and tp[1] or nil,
                            trackIndex = okP and tp and tp[2] or nil }
  end
end
local color = it:GetClipColor()
return {
  timeline = tl:GetName(),
  isCurrentTimeline = is_current(tl),
  track = { type = args.trackType, index = args.trackIndex, name = tl:GetTrackName(args.trackType, args.trackIndex) },
  index = args.itemIndex,
  name = it:GetName(),
  type = okT and itype or nil,
  uniqueId = it:GetUniqueId(),
  start = it:GetStart(), ["end"] = it:GetEnd(), duration = it:GetDuration(),
  sourceStartFrame = it:GetSourceStartFrame(), sourceEndFrame = it:GetSourceEndFrame(),
  handles = { left = it:GetLeftOffset(), right = it:GetRightOffset() },
  speed = (function() local ok, sp = pcall(function() return it:GetSpeed() end) return ok and sp or nil end)(),
  mediaPoolItem = mp and mp:GetName() or nil,
  clipColor = (color ~= nil and color ~= "") and color or nil,
  flags = it:GetFlagList() or {},
  enabled = it:GetClipEnabled(),
  markers = sorted_markers(it:GetMarkers()),
  linkedItems = linked,
  properties = item_props(it),
}
''')

# 2. set_timeline_item_properties
_tool(
    "set_timeline_item_properties",
    "Set Inspector properties of one timeline item: transform (Pan, Tilt, ZoomX/ZoomY where 1.0 = 100%, "
    "RotationAngle, anchor, Pitch/Yaw, flips), crop, Opacity and CompositeMode, Scaling and ResizeFilter, "
    "retime process, lens distortion and clip audio volume/pan/pitch. Pass only the keys to change. Each "
    "key is set and read back on its own: keys Resolve did not take (for example audio keys on a clip "
    "without audio, or most keys on titles and generators) are listed in notApplied. The timeline becomes "
    "the current one. Undo with Resolve's Undo or by setting the old values from get_timeline_item. "
    "Returns {ok, timeline, item, applied, notApplied}.",
    _schema(dict(_ITEM_ADDRESS, properties={
        "type": "object", "minProperties": 1, "properties": _ITEM_PROPS, "additionalProperties": False,
        "description": "Property name -> new value. Enum properties take the constant name without its prefix, "
                       "e.g. CompositeMode \"SCREEN\", Scaling \"FIT\"."}),
            _ITEM_REQUIRED + ["properties"]),
    WRITE_IDEMPOTENT, page="edit", lua=r'''
local enumPrefix = { CompositeMode = "COMPOSITE_", Scaling = "SCALE_", ResizeFilter = "RESIZE_FILTER_",
  RetimeProcess = "RETIME_", MotionEstimation = "MOTION_EST_", DynamicZoomEase = "DYNAMIC_ZOOM_EASE_" }
local want = {}
local n = 0
for k, v in pairs(args.properties or {}) do
  if enumPrefix[k] then
    local c = resolve[enumPrefix[k] .. v]
    if c == nil then fail("This Resolve build has no constant " .. enumPrefix[k] .. tostring(v) .. ".") end
    v = c
  end
  want[k] = v
  n = n + 1
end
if n == 0 then fail("Give at least one property to set.") end
local tl, it = need_item(args, true)
-- One key per call: SetProperties rejects the whole table when any one key does not apply to the item.
local keys = {}
for k in pairs(want) do keys[#keys + 1] = k end
table.sort(keys)
for _, k in ipairs(keys) do
  local one = {}
  one[k] = want[k]
  if type(it.SetProperties) == "function" then it:SetProperties(one) else it:SetProperty(k, want[k]) end
end
local now = item_props(it)
local applied, notApplied = {}, {}
for _, k in ipairs(keys) do
  local v, got = want[k], now[k]
  local same
  if type(v) == "number" and type(got) == "number" then same = math.abs(got - v) < 1e-3
  else same = (got == v) end
  if same then applied[k] = got else notApplied[#notApplied + 1] = k end
end
return with_switch({ ok = #notApplied == 0, timeline = tl:GetName(), item = it:GetName(), applied = applied,
                     notApplied = notApplied })
''')

# 3. set_timeline_item_attributes
_tool(
    "set_timeline_item_attributes",
    "Change the editorial attributes of one timeline item: rename it, set or clear its clip color, enable or "
    "disable it, add flags and clear flags (one color or \"All\"). Clearing runs before adding. The "
    "timeline becomes the current one. "
    "Returns {ok, item, name, clipColor, enabled, flags}.",
    _schema(dict(_ITEM_ADDRESS,
                 name={"type": "string", "minLength": 1, "maxLength": 200, "description": "New item name."},
                 clipColor={"type": "string", "enum": ["None"] + _CLIP_COLORS,
                            "description": "Clip color, or \"None\" to clear it."},
                 enabled={"type": "boolean", "description": "Enable (true) or disable (false) the item."},
                 clearFlags={"type": "string", "enum": ["All"] + _FLAG_COLORS,
                             "description": "Remove flags of this color, or \"All\"."},
                 addFlags={"type": "array", "maxItems": 16, "items": {"type": "string", "enum": _FLAG_COLORS},
                           "description": "Flag colors to add."}),
            _ITEM_REQUIRED),
    WRITE, page="edit", lua=r'''
if args.name == nil and args.clipColor == nil and args.enabled == nil and args.clearFlags == nil
   and (args.addFlags == nil or #args.addFlags == 0) then
  fail("Give at least one of name, clipColor, enabled, clearFlags or addFlags.")
end
local tl, it = need_item(args, true)
if args.name ~= nil and not it:SetName(args.name) then fail("Resolve refused the name '" .. args.name .. "'.") end
if args.clipColor ~= nil then
  local ok
  if args.clipColor == "None" then ok = it:ClearClipColor() else ok = it:SetClipColor(args.clipColor) end
  if not ok then fail("Resolve could not set clip color " .. args.clipColor .. ".") end
end
if args.enabled ~= nil and not it:SetClipEnabled(args.enabled) then
  fail("Resolve could not " .. (args.enabled and "enable" or "disable") .. " the item.")
end
if args.clearFlags ~= nil then it:ClearFlags(args.clearFlags) end
for _, f in ipairs(args.addFlags or {}) do
  if not it:AddFlag(f) then fail("Resolve could not add flag " .. f .. ".") end
end
local color = it:GetClipColor()
return with_switch({ ok = true, timeline = tl:GetName(), item = args.itemIndex, name = it:GetName(),
         clipColor = (color ~= nil and color ~= "") and color or nil,
         enabled = it:GetClipEnabled(), flags = it:GetFlagList() or {} })
''')

# 4. add_item_marker
_tool(
    "add_item_marker",
    "Add a marker to one timeline item (it travels with the clip). Resolve counts item marker frames in the "
    "source media from its first frame, not from the start of the item: on an item that starts 10 frames into "
    "its media, frame 10 is the item's first frame. The frame must fall in the part of the media the item "
    "shows (sourceStartFrame to sourceEndFrame - 1 in get_timeline_item); Resolve would accept a frame outside "
    "it and leave the marker hidden, or move it to the media's last frame. Fails if a marker already exists "
    "there. Returns {ok, item, frame, timelineFrame, color, name}.",
    _schema(dict(_ITEM_ADDRESS,
                 frame={"type": "integer", "minimum": 0,
                        "description": "Source media frame for the marker, counted from the media's first frame."},
                 color={"type": "string", "enum": _MARKER_COLORS, "description": "Marker color."},
                 markerName={"type": "string", "maxLength": 200, "description": "Marker name (default empty)."},
                 note={"type": "string", "maxLength": 2000, "description": "Marker note (default empty)."},
                 duration={"type": "integer", "minimum": 1, "maximum": 100000,
                           "description": "Duration in frames (default 1)."},
                 customData={"type": "string", "maxLength": 200, "description": "Custom data string (default empty)."}),
            _ITEM_REQUIRED + ["frame", "color"]),
    WRITE, page="edit", lua=r'''
local tl, it = need_item(args, true)
local first = it:GetLeftOffset() or 0
local last = first + (it:GetDuration() or 0) - 1
if args.frame < first or args.frame > last then
  fail("Frame " .. args.frame .. " is outside the part of the media this item shows: use " .. first .. " to " .. last .. ".")
end
local name = args.markerName or ""
local ok = it:AddMarker(args.frame, args.color, name, args.note or "", args.duration or 1, args.customData or "")
if not ok then
  fail("AddMarker at frame " .. args.frame .. " of item '" .. tostring(it:GetName()) ..
       "' failed: a marker already exists there or the frame is outside the clip.")
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), frame = args.frame,
                     timelineFrame = it:GetStart() + args.frame - first, color = args.color, name = name })
''')

# 5. delete_item_markers
_tool(
    "delete_item_markers",
    "Delete markers from one timeline item by exactly one of frame (as listed by get_timeline_item) or "
    "color (\"All\" removes every marker on the item). Irreversible except via Resolve's Undo. Requires "
    "confirm:true after the user agreed. Returns {ok, deleted, remaining}.",
    _schema(dict(_ITEM_ADDRESS, confirm=_CONFIRM,
                 frame={"type": "integer", "minimum": 0, "description": "Frame of the one marker to delete."},
                 color={"type": "string", "enum": ["All"] + _MARKER_COLORS,
                        "description": "Delete all markers of this color, or \"All\"."}),
            ["confirm"] + _ITEM_REQUIRED),
    DESTRUCTIVE, page="edit", lua=r'''
if (args.frame ~= nil) == (args.color ~= nil) then fail("Give exactly one of frame or color.") end
local tl, it = need_item(args, true)
local function count() local n = 0 for _ in pairs(it:GetMarkers() or {}) do n = n + 1 end return n end
local before = count()
local ok
if args.frame ~= nil then ok = it:DeleteMarkerAtFrame(args.frame) else ok = it:DeleteMarkersByColor(args.color) end
if not ok then fail("No marker on item '" .. tostring(it:GetName()) .. "' matched.") end
local after = count()
return with_switch({ ok = true, timeline = tl:GetName(), deleted = before - after, remaining = after })
''')

# 6. list_tracks
_tool(
    "list_tracks",
    "List the tracks of a timeline (default: current), optionally of one type: 1-based index, name, enabled, "
    "locked, audio subtype and item count. Resolve reports enabled/locked correctly only for the current "
    "timeline, so they are left out for any other. Returns {timeline, isCurrentTimeline, tracks:[{type, "
    "index, name, enabled, locked, subType, itemCount}]}.",
    _schema({"trackType": {"type": "string", "enum": _TRACK_TYPES, "description": "Only this track type (default all)."},
             "timeline": _TIMELINE}),
    READ_ONLY, lua=r'''
local tl = need_timeline(args.timeline)
local current = is_current(tl)
local types = args.trackType and { args.trackType } or { "video", "audio", "subtitle" }
local out = {}
for _, ttype in ipairs(types) do
  local n = tl:GetTrackCount(ttype) or 0
  for i = 1, n do
    local row = { type = ttype, index = i, name = tl:GetTrackName(ttype, i),
                  itemCount = #(tl:GetItemListInTrack(ttype, i) or {}) }
    if current then
      row.enabled = tl:GetIsTrackEnabled(ttype, i)
      row.locked = tl:GetIsTrackLocked(ttype, i)
    end
    if ttype == "audio" then
      local ok, st = pcall(function() return tl:GetTrackSubType(ttype, i) end)
      if ok then row.subType = st end
    end
    out[#out + 1] = row
  end
end
return { timeline = tl:GetName(), isCurrentTimeline = current, count = #out, tracks = out }
''')

# 7. add_track
_tool(
    "add_track",
    "Add a track at the top of its type on a timeline (default: current); audio tracks take an optional "
    "subtype (default stereo) and any track an optional name. Returns {ok, type, index, name}.",
    _schema({"trackType": {"type": "string", "enum": _TRACK_TYPES, "description": "Track type to add."},
             "audioSubType": {"type": "string", "enum": _AUDIO_SUBTYPES,
                              "description": "Audio channel layout (audio tracks only, default stereo)."},
             "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Name for the new track."},
             "timeline": _TIMELINE}, ["trackType"]),
    WRITE, page="edit", lua=r'''
if args.audioSubType ~= nil and args.trackType ~= "audio" then fail("audioSubType applies to audio tracks only.") end
local tl = need_active_timeline(args.timeline)
local before = tl:GetTrackCount(args.trackType) or 0
local ok
if args.trackType == "audio" then ok = tl:AddTrack("audio", args.audioSubType or "stereo")
else ok = tl:AddTrack(args.trackType) end
local after = tl:GetTrackCount(args.trackType) or 0
if not ok or after <= before then fail("Resolve could not add a " .. args.trackType .. " track.") end
if args.name ~= nil and not tl:SetTrackName(args.trackType, after, args.name) then
  fail("Track " .. args.trackType .. after .. " was added but Resolve refused the name '" .. args.name .. "'.")
end
return with_switch({ ok = true, timeline = tl:GetName(), type = args.trackType, index = after, name = tl:GetTrackName(args.trackType, after) })
''')

# 8. set_track
_tool(
    "set_track",
    "Rename, enable/disable or lock/unlock one track of a timeline (default: current). Pass only what "
    "changes. Returns {ok, type, index, name, enabled, locked}.",
    _schema({"trackType": {"type": "string", "enum": _TRACK_TYPES, "description": "Track type."},
             "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track number."},
             "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New track name."},
             "enabled": {"type": "boolean", "description": "Enable (true) or disable (false) the track."},
             "locked": {"type": "boolean", "description": "Lock (true) or unlock (false) the track."},
             "timeline": _TIMELINE}, ["trackType", "trackIndex"]),
    WRITE_IDEMPOTENT, page="edit", lua=r'''
if args.name == nil and args.enabled == nil and args.locked == nil then
  fail("Give at least one of name, enabled or locked.")
end
local tl = need_active_timeline(args.timeline)
local ttype, tidx = args.trackType, args.trackIndex
need_track(tl, ttype, tidx)
if args.name ~= nil and not tl:SetTrackName(ttype, tidx, args.name) then
  fail("Resolve refused the track name '" .. args.name .. "'.")
end
if args.enabled ~= nil and not tl:SetTrackEnable(ttype, tidx, args.enabled) then
  fail("Resolve could not change whether " .. ttype .. tidx .. " is enabled.")
end
if args.locked ~= nil and not tl:SetTrackLock(ttype, tidx, args.locked) then
  fail("Resolve could not change the lock of " .. ttype .. tidx .. ".")
end
return with_switch({ ok = true, timeline = tl:GetName(), type = ttype, index = tidx, name = tl:GetTrackName(ttype, tidx),
         enabled = tl:GetIsTrackEnabled(ttype, tidx), locked = tl:GetIsTrackLocked(ttype, tidx) })
''')

# 9. delete_track
_tool(
    "delete_track",
    "Delete one track of a timeline (default: current). Pass expectedName (from list_tracks) so the delete "
    "is refused if the track changed. A track that still holds items is refused unless allowNonEmpty is "
    "true, because its clips are deleted with it. Irreversible except via Resolve's Undo. Requires "
    "confirm:true after the user agreed. Returns {ok, type, deletedIndex, remaining}.",
    _schema({"confirm": _CONFIRM,
             "trackType": {"type": "string", "enum": _TRACK_TYPES, "description": "Track type."},
             "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track number."},
             "expectedName": {"type": "string", "maxLength": 200,
                              "description": "Track name from list_tracks; refused on mismatch."},
             "allowNonEmpty": {"type": "boolean",
                               "description": "Also delete a track that still holds items (default false)."},
             "timeline": _TIMELINE}, ["confirm", "trackType", "trackIndex"]),
    DESTRUCTIVE, page="edit", lua=r'''
local tl = need_active_timeline(args.timeline)
local ttype, tidx = args.trackType, args.trackIndex
need_track(tl, ttype, tidx)
local name = tl:GetTrackName(ttype, tidx)
if args.expectedName ~= nil and name ~= args.expectedName then
  fail("Track " .. ttype .. tidx .. " is now '" .. tostring(name) .. "', not '" .. args.expectedName .. "'; re-run list_tracks.")
end
local n = #(tl:GetItemListInTrack(ttype, tidx) or {})
if n > 0 and not args.allowNonEmpty then
  fail("Track " .. ttype .. tidx .. " ('" .. tostring(name) .. "') holds " .. n ..
       " item(s); pass allowNonEmpty:true (after the user agreed) to delete it with them.")
end
if not tl:DeleteTrack(ttype, tidx) then fail("Resolve could not delete track " .. ttype .. tidx .. ".") end
return with_switch({ ok = true, timeline = tl:GetName(), type = ttype, deletedIndex = tidx, deletedName = name, remaining = tl:GetTrackCount(ttype) })
''')

# 10. duplicate_timeline
_tool(
    "duplicate_timeline",
    "Duplicate a timeline (default: current) under a new name, for example before risky edits. The current "
    "timeline stays the current one. Returns {ok, source, timeline, currentTimeline}.",
    _schema({"newName": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Name for the copy."},
             "timeline": _TIMELINE}, ["newName"]),
    WRITE, timeout=60, page="edit", lua=r'''
if find_timeline(args.newName) then fail("A timeline named '" .. args.newName .. "' already exists.") end
local src = need_timeline(args.timeline)
local p = need_project()
local cur = p:GetCurrentTimeline()
local copy = src:DuplicateTimeline(args.newName)
if not copy then fail("Resolve could not duplicate timeline '" .. tostring(src:GetName()) .. "'.") end
-- DuplicateTimeline makes the copy current; put back the timeline that was open.
local current = copy:GetName()
if cur and p:SetCurrentTimeline(cur) then current = cur:GetName() end
return { ok = true, source = src:GetName(), timeline = copy:GetName(), currentTimeline = current }
''')

# 11. create_compound_clip
_tool(
    "create_compound_clip",
    "Replace items on one track with a compound clip (also added to the media pool). Items are 1-based "
    "positions from get_timeline_items; pass expectedNames so the call is refused if the track changed. "
    "Undo with Resolve's Undo or Decompose in Place. Returns {ok, item, start, end}.",
    _schema({"trackType": {"type": "string", "enum": ["video", "audio"], "description": "Track type."},
             "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track number."},
             "itemIndexes": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "integer", "minimum": 1},
                             "description": "1-based item positions to combine."},
             "expectedNames": {"type": "array", "maxItems": 100, "items": {"type": "string", "maxLength": 500},
                               "description": "Item names in the same order as itemIndexes; refused on any mismatch."},
             "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Compound clip name."},
             "startTimecode": {"type": "string", "maxLength": 11,
                               "pattern": "^[0-9]{2}:[0-9]{2}:[0-9]{2}[:;][0-9]{2}$", "patternHint": "HH:MM:SS:FF",
                               "description": "Start timecode inside the compound clip (default Resolve's)."},
             "timeline": _TIMELINE}, ["trackType", "trackIndex", "itemIndexes"]),
    WRITE, timeout=60, page="edit", lua=r'''
local tl = need_active_timeline(args.timeline)
local ttype, tidx = args.trackType, args.trackIndex
need_track(tl, ttype, tidx)
local items = tl:GetItemListInTrack(ttype, tidx) or {}
local expected = args.expectedNames
if expected ~= nil and #expected ~= #args.itemIndexes then fail("expectedNames must list one name per entry of itemIndexes.") end
local chosen, seen = {}, {}
for n, i in ipairs(args.itemIndexes) do
  if i > #items then fail("No item #" .. i .. " on " .. ttype .. tidx .. "; the track has " .. #items .. " item(s).") end
  if expected ~= nil and items[i]:GetName() ~= expected[n] then
    fail("Item #" .. i .. " is now '" .. tostring(items[i]:GetName()) .. "', not '" .. tostring(expected[n]) ..
         "'; the track changed, re-run get_timeline_items.")
  end
  if not seen[i] then seen[i] = true; chosen[#chosen + 1] = items[i] end
end
local info = {}
if args.name then info.name = args.name end
if args.startTimecode then info.startTimecode = args.startTimecode end
local cc = tl:CreateCompoundClip(chosen, info)
if not cc then fail("Resolve could not create a compound clip from the selected items.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = cc:GetName(), start = cc:GetStart(), ["end"] = cc:GetEnd() })
''')
