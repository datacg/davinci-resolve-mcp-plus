"""More Edit-page tools: trim, move, speed, transitions, effects, link/unlink, close gaps, export a frame.
Items are addressed as in editing.py. Every write tool runs on the Edit page."""

from . import READ_ONLY, WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _ITEM_ADDRESS, _ITEM_REQUIRED, _TIMELINE, _CONFIRM, _schema, _tool

_EFFECT_CATEGORIES = ["fusion", "ofx", "audio"]
_ITEM_REF = {"type": "object", "additionalProperties": False, "required": ["trackType", "trackIndex", "itemIndex"],
             "properties": {
                 "trackType": {"type": "string", "enum": ["video", "audio"], "description": "Track type."},
                 "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track number."},
                 "itemIndex": {"type": "integer", "minimum": 1, "description": "1-based item position."},
                 "expectedName": {"type": "string", "maxLength": 500, "description": "Item name; refused on mismatch."}}}
_EFFECT_REF = {
    "category": {"type": "string", "enum": _EFFECT_CATEGORIES, "description": "Effect category."},
    "index": {"type": "integer", "minimum": 1,
              "description": "1-based position of the effect within its category, as get_item_effects lists it."},
    "expectedId": {"type": "string", "maxLength": 500,
                   "description": "Effect id from get_item_effects; the call is refused if the effect there has another id."},
}

# Lua helpers for this module. They run after editing._HELPERS.
_EXTRA = r'''
local function timing(it)
  return { start = it:GetStart(), ["end"] = it:GetEnd(), duration = it:GetDuration(),
           handles = { left = it:GetLeftOffset(), right = it:GetRightOffset() } }
end
local function not_transition(it)
  local ok, t = pcall(function() return it:GetType() end)
  if ok and t == "transition" then
    fail("Item '" .. tostring(it:GetName()) .. "' is a transition; use delete_timeline_items to remove it.")
  end
end
local function track_of(it)
  local tp = it:GetTrackTypeAndIndex() or {}
  return tp[1], tp[2]
end
-- Items on a track that overlap [s, e), ignoring transitions and the items whose unique ids are in skip.
-- Resolve 21.2 overwrites any clip in the way when an item is moved or extended onto it, so the tools
-- check first and refuse.
local function overlaps(tl, ttype, tidx, s, e, skip)
  local hits = {}
  if tidx > (tl:GetTrackCount(ttype) or 0) then return hits end
  for _, x in ipairs(tl:GetItemListInTrack(ttype, tidx) or {}) do
    local okT, xt = pcall(function() return x:GetType() end)
    if not (okT and xt == "transition") and not skip[x:GetUniqueId()] then
      if x:GetStart() < e and x:GetEnd() > s then hits[#hits + 1] = x:GetName() .. " (" .. ttype .. tidx .. ")" end
    end
  end
  return hits
end
local function refuse_overlaps(hits, what)
  if #hits > 0 then
    fail(what .. " would overwrite " .. table.concat(hits, ", ") ..
         ". Resolve replaces whatever is in the way, so the tool refuses; make room first.")
  end
end
local function linked_of(it)
  local ok, li = pcall(function() return it:GetLinkedItems() end)
  return (ok and type(li) == "table") and li or {}
end
local function need_effect(it, a)
  local list = it:GetEffects(a.category) or {}
  local fx = list[a.index]
  if not fx then fail("No " .. a.category .. " effect #" .. a.index .. "; the item has " .. #list .. ".") end
  local info = fx:GetInfo() or {}
  if a.expectedId ~= nil and info.id ~= a.expectedId then
    fail("Effect #" .. a.index .. " is now '" .. tostring(info.id) .. "', not '" .. a.expectedId .. "'; re-run get_item_effects.")
  end
  return fx, info
end
local function effect_rows(it)
  local rows = {}
  for _, cat in ipairs({ "fusion", "ofx", "audio" }) do
    local ok, list = pcall(function() return it:GetEffects(cat) end)
    for i, fx in ipairs(ok and list or {}) do
      local info = fx:GetInfo() or {}
      rows[#rows + 1] = { category = cat, index = i, id = info.id, name = info.name, enabled = fx:GetIsEnabled() }
    end
  end
  return rows
end
-- Resolve's DeleteGaps closes only the spans where no video or audio track has anything, so measure those.
local function all_gaps(tl)
  local list = {}
  for _, ttype in ipairs({ "video", "audio" }) do
    for i = 1, (tl:GetTrackCount(ttype) or 0) do
      for _, x in ipairs(tl:GetItemListInTrack(ttype, i) or {}) do
        local okT, xt = pcall(function() return x:GetType() end)
        if not (okT and xt == "transition") then list[#list + 1] = { s = x:GetStart(), e = x:GetEnd() } end
      end
    end
  end
  table.sort(list, function(a, b) return a.s < b.s end)
  local gaps, cursor = {}, tl:GetStartFrame()
  for _, r in ipairs(list) do
    if r.s > cursor then gaps[#gaps + 1] = { start = cursor, ["end"] = r.s, frames = r.s - cursor } end
    if r.e > cursor then cursor = r.e end
  end
  return gaps
end
'''


def _etool(name, description, schema, annotations, lua, timeout=30, page="edit"):
    _tool(name, description, schema, annotations, lua=lua, timeout=timeout, page=page, helpers=_EXTRA)


def _item_schema(extra=None, required=None):
    props = dict(_ITEM_ADDRESS)
    props.update(extra or {})
    return _schema(props, _ITEM_REQUIRED + (required or []))


# 1. trim_timeline_item
_etool(
    "trim_timeline_item",
    "Trim the start and/or end of one timeline item. trimStart and trimEnd are frames: positive shortens the "
    "item at that edge, negative extends it into unused media (see handles in get_timeline_item). The other "
    "clips do not move, so shortening leaves a gap; extending onto another clip is refused because Resolve "
    "would overwrite it. Linked items (for example the clip's audio) are trimmed too unless updateLinked is "
    "false. Resolve gives a linked item the same offset into its media as the item, not the same change, so "
    "a linked item whose edge differs from the item's would jump to the item's new edge; that trim is "
    "refused (trim the linked item on its own, or pass updateLinked:false). Returns {ok, item, before, after}.",
    _item_schema({"trimStart": {"type": "integer", "minimum": -100000, "maximum": 100000,
                                "description": "Frames to remove (+) or add (-) at the start."},
                  "trimEnd": {"type": "integer", "minimum": -100000, "maximum": 100000,
                              "description": "Frames to remove (+) or add (-) at the end."},
                  "updateLinked": {"type": "boolean", "description": "Trim linked items too (default true)."}}),
    WRITE, lua=r'''
local ds, de = args.trimStart or 0, args.trimEnd or 0
if ds == 0 and de == 0 then fail("Give a non-zero trimStart or trimEnd.") end
local tl, it = need_item(args, true)
not_transition(it)
local before = timing(it)
local s, e = before.start, before["end"]
if before.handles.left + ds < 0 then
  fail("The start can extend by at most " .. before.handles.left .. " frame(s); the media has no more before it.")
end
if before.handles.right + de < 0 then
  fail("The end can extend by at most " .. before.handles.right .. " frame(s); the media has no more after it.")
end
if (e - de) - (s + ds) < 1 then fail("The trim would leave less than one frame.") end
local linked = (args.updateLinked == false) and {} or linked_of(it)
local skip = { [it:GetUniqueId()] = true }
for _, x in ipairs(linked) do skip[x:GetUniqueId()] = true end
-- Resolve sets the linked items' offset to the item's new offset, so their edges must match the item's first.
for _, x in ipairs(linked) do
  local tt, ti = track_of(x)
  local where = "'" .. tostring(x:GetName()) .. "' on " .. tostring(tt) .. " " .. tostring(ti)
  if ds ~= 0 and (x:GetStart() ~= s or (x:GetLeftOffset() or 0) ~= before.handles.left) then
    fail("Linked item " .. where .. " starts at " .. x:GetStart() .. ", not at this item's start " .. s .. "; Resolve would move its "
         .. "start to this item's new start, not by " .. ds .. " frame(s). Trim it on its own, or pass updateLinked:false.")
  end
  if de ~= 0 and (x:GetEnd() ~= e or (x:GetRightOffset() or 0) ~= before.handles.right) then
    fail("Linked item " .. where .. " ends at " .. x:GetEnd() .. ", not at this item's end " .. e .. "; Resolve would move its "
         .. "end to this item's new end, not by " .. de .. " frame(s). Trim it on its own, or pass updateLinked:false.")
  end
end
local function check(x)
  local tt, ti = track_of(x)
  if ds < 0 then refuse_overlaps(overlaps(tl, tt, ti, x:GetStart() + ds, x:GetStart(), skip), "Extending the start") end
  if de < 0 then refuse_overlaps(overlaps(tl, tt, ti, x:GetEnd(), x:GetEnd() - de, skip), "Extending the end") end
end
check(it)
for _, x in ipairs(linked) do check(x) end
local upd = args.updateLinked ~= false
if ds ~= 0 and not it:SetLeftOffset(before.handles.left + ds, false, upd) then fail("Resolve refused to trim the start.") end
if de ~= 0 and not it:SetRightOffset(before.handles.right + de, false, upd) then fail("Resolve refused to trim the end.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), before = before, after = timing(it) })
''')

# 2. move_timeline_items
_etool(
    "move_timeline_items",
    "Move items of one track to a new start frame and/or another track of the same type. The leftmost item "
    "goes to startFrame (timeline frame numbering, see get_timeline_info) and the others keep their distance "
    "to it. Linked items move with them unless moveLinked is false, by the same frames and track offset; "
    "destination tracks must exist (add_track). A move onto "
    "another clip is refused because Resolve would overwrite it. Pass expectedNames so the move is refused if "
    "the track changed. Returns {ok, moved:[{name, track, start, end}]}.",
    _schema({"trackType": {"type": "string", "enum": ["video", "audio"], "description": "Track type."},
             "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based track the items are on."},
             "itemIndexes": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "integer", "minimum": 1},
                             "description": "1-based item positions to move."},
             "expectedNames": {"type": "array", "maxItems": 100, "items": {"type": "string", "maxLength": 500},
                               "description": "Item names in the same order as itemIndexes; refused on any mismatch."},
             "startFrame": {"type": "integer", "minimum": 0, "description": "New start frame of the leftmost item."},
             "toTrackIndex": {"type": "integer", "minimum": 1,
                              "description": "Destination track of the same type; it must exist (see add_track)."},
             "moveLinked": {"type": "boolean", "description": "Move linked items too (default true)."},
             "timeline": _TIMELINE}, ["trackType", "trackIndex", "itemIndexes"]),
    WRITE, lua=r'''
if args.startFrame == nil and args.toTrackIndex == nil then fail("Give startFrame and/or toTrackIndex.") end
local tl = need_active_timeline(args.timeline)
local ttype, tidx = args.trackType, args.trackIndex
need_track(tl, ttype, tidx)
local items = tl:GetItemListInTrack(ttype, tidx) or {}
local expected = args.expectedNames
if expected ~= nil and #expected ~= #args.itemIndexes then fail("expectedNames must list one name per entry of itemIndexes.") end
local chosen, skip = {}, {}
for n, i in ipairs(args.itemIndexes) do
  local it = items[i]
  if not it then fail("No item #" .. i .. " on " .. ttype .. tidx .. "; the track has " .. #items .. " item(s).") end
  if expected ~= nil and it:GetName() ~= expected[n] then
    fail("Item #" .. i .. " is now '" .. tostring(it:GetName()) .. "', not '" .. tostring(expected[n]) ..
         "'; the track changed, re-run get_timeline_items.")
  end
  not_transition(it)
  if not skip[it:GetUniqueId()] then skip[it:GetUniqueId()] = true; chosen[#chosen + 1] = it end
end
local leftmost = chosen[1]:GetStart()
for _, it in ipairs(chosen) do if it:GetStart() < leftmost then leftmost = it:GetStart() end end
local df = (args.startFrame ~= nil) and (args.startFrame - leftmost) or 0
local dt = (args.toTrackIndex ~= nil) and (args.toTrackIndex - tidx) or 0
if args.toTrackIndex ~= nil and args.toTrackIndex > (tl:GetTrackCount(ttype) or 0) then
  fail("Track " .. ttype .. args.toTrackIndex .. " does not exist; add it with add_track first.")
end
if df == 0 and dt == 0 then fail("The items are already there.") end
local moving = {}
for _, it in ipairs(chosen) do moving[#moving + 1] = it end
if args.moveLinked ~= false then
  for _, it in ipairs(chosen) do
    for _, x in ipairs(linked_of(it)) do
      if not skip[x:GetUniqueId()] then skip[x:GetUniqueId()] = true; moving[#moving + 1] = x end
    end
  end
end
for _, x in ipairs(moving) do
  local tt, ti = track_of(x)
  if ti + dt < 1 then fail("The move would put " .. x:GetName() .. " below track 1.") end
  if x:GetStart() + df < tl:GetStartFrame() then
    fail("The move would put " .. x:GetName() .. " at frame " .. (x:GetStart() + df) .. ", before the timeline starts (" ..
         tl:GetStartFrame() .. ").")
  end
  if ti + dt > (tl:GetTrackCount(tt) or 0) then
    fail("Linked item " .. x:GetName() .. " would go to " .. tt .. (ti + dt) .. ", which does not exist; add it " ..
         "with add_track or pass moveLinked:false.")
  end
  refuse_overlaps(overlaps(tl, tt, ti + dt, x:GetStart() + df, x:GetEnd() + df, skip), "The move")
end
local pos = {}
if args.startFrame ~= nil then pos.startFrame = args.startFrame end
if args.toTrackIndex ~= nil then pos.trackIndex = args.toTrackIndex end
if not tl:MoveItems(chosen, pos, args.moveLinked ~= false) then fail("Resolve refused the move.") end
local out = {}
for _, x in ipairs(moving) do
  local tt, ti = track_of(x)
  out[#out + 1] = { name = x:GetName(), track = tostring(tt) .. tostring(ti), start = x:GetStart(), ["end"] = x:GetEnd() }
end
return with_switch({ ok = true, timeline = tl:GetName(), moved = out })
''')

# 3. set_item_speed
_etool(
    "set_item_speed",
    "Change the speed of one timeline item in percent (100 = normal, 50 = half speed, 0 = freeze frame). "
    "Without ripple the item keeps its length on the timeline and shows more or less of its media; with "
    "ripple:true it keeps its media range and its length changes, moving the clips after it. Returns {ok, "
    "item, before, after, speed}.",
    _item_schema({"percentage": {"type": "number", "minimum": 0, "maximum": 10000, "description": "Speed in percent."},
                  "pitchCorrection": {"type": "boolean", "description": "Pitch correction of linked audio (default: unchanged)."},
                  "stretchKeyframes": {"type": "boolean", "description": "Stretch keyframes to fit (default false)."},
                  "ripple": {"type": "boolean", "description": "Ripple the timeline (default false)."}},
                 ["percentage"]),
    WRITE_IDEMPOTENT, lua=r'''
local tl, it = need_item(args, true)
not_transition(it)
local before = timing(it)
before.speed = it:GetSpeed()
local opts = { Percentage = args.percentage, StretchKeyframesToFit = args.stretchKeyframes or false,
               RippleTimeline = args.ripple or false }
if args.pitchCorrection ~= nil then opts.PitchCorrection = args.pitchCorrection end
if not it:SetSpeed(opts) then fail("Resolve refused speed " .. args.percentage .. "% for this item.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), before = before, after = timing(it),
                     speed = it:GetSpeed() })
''')

# 4. add_transition
_etool(
    "add_transition",
    "Add a transition at the start or end edge of one timeline item, e.g. a Cross Dissolve. The transition "
    "becomes an item on the track itself, so get_timeline_items lists it and the positions after it shift "
    "by one; remove it with delete_timeline_items. alignment places it on the edit point (center), before "
    "it (left) or after it (right); the media around the edit must cover its duration. Audio items take "
    "category audio and an audio transition name such as Cross Fade +3 dB. Returns {ok, item, transition:{name, "
    "index, start, end, duration, alignment}}.",
    _item_schema({"edge": {"type": "string", "enum": ["start", "end"], "description": "Edge of the item."},
                  "transitionType": {"type": "string", "minLength": 1, "maxLength": 200,
                                     "description": "Transition name as in Resolve's Effects library (default Cross Dissolve)."},
                  "category": {"type": "string", "enum": ["simple", "fusion", "ofx", "audio"],
                               "description": "Transition category (default simple, or audio on audio tracks)."},
                  "alignment": {"type": "string", "enum": ["left", "center", "right"],
                                "description": "Placement on the edit point (default center)."},
                  "duration": {"type": "integer", "minimum": 1, "maximum": 10000,
                               "description": "Duration in frames (default: Resolve's)."}},
                 ["edge"]),
    WRITE, lua=r'''
local tl, it = need_item(args, true)
not_transition(it)
local audio = args.trackType == "audio"
local opts = { type = args.transitionType or (audio and "Cross Fade +3 dB" or "Cross Dissolve"),
               category = args.category or (audio and "audio" or "simple"),
               position = args.edge, alignment = args.alignment or "center" }
if args.duration ~= nil then opts.duration = args.duration end
local tr = it:AddTransition(opts)
if not tr then
  fail("Resolve could not add " .. opts.type .. " (" .. opts.category .. ") at the " .. args.edge ..
       " of '" .. tostring(it:GetName()) .. "': check the name and that there is enough media around the edit.")
end
local index
for i, x in ipairs(tl:GetItemListInTrack(args.trackType, args.trackIndex) or {}) do
  if x:GetUniqueId() == tr:GetUniqueId() then index = i end
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(),
  transition = { name = tr:GetName(), index = index, start = tr:GetStart(), ["end"] = tr:GetEnd(),
                 duration = tr:GetProperty("TransitionDuration"), alignment = tr:GetProperty("TransitionAlignment") } })
''')

# 5. list_effects
_etool(
    "list_effects",
    "List the effects Resolve can apply to timeline items (Fusion effects, OpenFX such as Resolve FX, and "
    "audio effects), with the category and id that add_item_effect takes. Filter by media type, category or a "
    "case-insensitive text in the name or id. Some Resolve FX need DaVinci Resolve Studio. Returns {total, "
    "offset, truncated, effects:[{category, id, name}]}.",
    _schema({"mediaType": {"type": "string", "enum": ["video", "photo", "audio"],
                           "description": "Effects for this media type (default video)."},
             "category": {"type": "string", "enum": _EFFECT_CATEGORIES, "description": "Only this category."},
             "query": {"type": "string", "maxLength": 100, "description": "Text to look for in the name or id."},
             "offset": {"type": "integer", "minimum": 0, "description": "Effects to skip (default 0)."},
             "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Max effects (default 50)."}}),
    READ_ONLY, page=None, lua=r'''
local q = args.query and args.query:lower() or nil
local list = {}
for _, e in ipairs(resolve:GetEffectsList(args.mediaType or "video") or {}) do
  local hit = (args.category == nil or e.category == args.category)
  if hit and q then
    hit = (tostring(e.name):lower():find(q, 1, true) ~= nil) or (tostring(e.id):lower():find(q, 1, true) ~= nil)
  end
  if hit then list[#list + 1] = { category = e.category, id = e.id, name = e.name } end
end
local slice, total, truncated = page_slice(list, args.offset, args.limit, 200)
return { total = total, offset = args.offset or 0, truncated = truncated, effects = slice }
''')

# 6. get_item_effects
_etool(
    "get_item_effects",
    "List the effects applied to one timeline item, per category, with the 1-based index, id, name and "
    "enabled state that set_item_effect and remove_item_effect take. Returns {timeline, item, effects}.",
    _item_schema(), READ_ONLY, page=None, lua=r'''
local tl, it = need_item(args)
return { timeline = tl:GetName(), item = it:GetName(), effects = effect_rows(it) }
''')

# 7. add_item_effect
_etool(
    "add_item_effect",
    "Apply an effect to one timeline item; category and id come from list_effects (for example ofx and "
    "\"Resolve FX/Resolve FX Blur/Gaussian Blur\"). Effects that need DaVinci Resolve Studio may render with "
    "a watermark on the free edition. Returns {ok, item, effect:{category, index, id, name}, effects}.",
    _item_schema({"category": {"type": "string", "enum": _EFFECT_CATEGORIES, "description": "Effect category."},
                  "id": {"type": "string", "minLength": 1, "maxLength": 500, "description": "Effect id from list_effects."}},
                 ["category", "id"]),
    WRITE, lua=r'''
local tl, it = need_item(args, true)
not_transition(it)
local fx = it:AddEffect(args.category, args.id)
if not fx then
  fail("Resolve could not apply " .. args.category .. " effect '" .. args.id .. "' (check the id with list_effects " ..
       "and that it suits this item's media).")
end
local info = fx:GetInfo() or {}
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(),
                     effect = { category = args.category, index = fx:GetIndex(), id = info.id, name = info.name },
                     effects = effect_rows(it) })
''')

# 8. set_item_effect
_etool(
    "set_item_effect",
    "Enable or disable one effect of a timeline item, or move it to another position among the effects of "
    "its category (the order they are applied in). Returns {ok, item, effects}.",
    _item_schema(dict(_EFFECT_REF,
                      enabled={"type": "boolean", "description": "Enable (true) or disable (false) the effect."},
                      newIndex={"type": "integer", "minimum": 1, "description": "New 1-based position."}),
                 ["category", "index"]),
    WRITE_IDEMPOTENT, lua=r'''
if args.enabled == nil and args.newIndex == nil then fail("Give enabled and/or newIndex.") end
local tl, it = need_item(args, true)
local fx = need_effect(it, args)
if args.enabled ~= nil and not fx:SetIsEnabled(args.enabled) then fail("Resolve could not change whether the effect is enabled.") end
if args.newIndex ~= nil then
  local n = #(it:GetEffects(args.category) or {})
  if args.newIndex > n then fail("newIndex must be at most " .. n .. ".") end
  if not fx:SetIndex(args.newIndex) then fail("Resolve could not move the effect to position " .. args.newIndex .. ".") end
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), effects = effect_rows(it) })
''')

# 9. remove_item_effect
_etool(
    "remove_item_effect",
    "Remove one effect from a timeline item, with its settings. Pass expectedId from get_item_effects so the "
    "call is refused if the effects changed. Irreversible except via Resolve's Undo. Requires confirm:true "
    "after the user agreed. Returns {ok, item, removed, effects}.",
    _item_schema(dict(_EFFECT_REF, confirm=_CONFIRM), ["confirm", "category", "index"]),
    DESTRUCTIVE, lua=r'''
local tl, it = need_item(args, true)
local fx, info = need_effect(it, args)
if not it:DeleteEffects({ fx }) then fail("Resolve could not remove the effect.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), removed = info.id, effects = effect_rows(it) })
''')

# 10. link_timeline_items
_etool(
    "link_timeline_items",
    "Link timeline items (for example a video clip and separately recorded audio) so they select, move and "
    "trim together, or unlink them (linked:false; each item is taken out of its linked group, and the "
    "items it was linked to are unlinked from each other as well). Items can be on different tracks. Returns {ok, linked, "
    "items:[{name, track, linkedTo}]}.",
    _schema({"items": {"type": "array", "minItems": 1, "maxItems": 50, "items": _ITEM_REF,
                       "description": "Items to link or unlink (at least two to link)."},
             "linked": {"type": "boolean", "description": "Link (true) or unlink (false)."},
             "timeline": _TIMELINE}, ["items", "linked"]),
    WRITE_IDEMPOTENT, lua=r'''
if args.linked and #args.items < 2 then fail("Give at least two items to link.") end
local tl = need_active_timeline(args.timeline)
local list, seen = {}, {}
for _, ref in ipairs(args.items) do
  local _, it = need_item({ timeline = args.timeline, trackType = ref.trackType, trackIndex = ref.trackIndex,
                            itemIndex = ref.itemIndex, expectedName = ref.expectedName })
  not_transition(it)
  if not seen[it:GetUniqueId()] then seen[it:GetUniqueId()] = true; list[#list + 1] = it end
end
if args.linked and #list < 2 then fail("Give at least two different items to link.") end
local call = list
if not args.linked then
  -- Resolve 21.2 reports success but keeps the link when it gets only part of a linked group, so the
  -- items' linked partners are passed too.
  call = {}
  for _, it in ipairs(list) do call[#call + 1] = it end
  for _, it in ipairs(list) do
    for _, x in ipairs(linked_of(it)) do
      if not seen[x:GetUniqueId()] then seen[x:GetUniqueId()] = true; call[#call + 1] = x end
    end
  end
end
if not tl:SetClipsLinked(call, args.linked) then fail("Resolve could not " .. (args.linked and "link" or "unlink") .. " the items.") end
for _, it in ipairs(list) do
  local n = #linked_of(it)
  if (args.linked and n == 0) or (not args.linked and n > 0) then
    fail("Resolve reported success but '" .. tostring(it:GetName()) .. "' is " .. (args.linked and "not linked" or "still linked") .. ".")
  end
end
local out = {}
for _, it in ipairs(list) do
  local tt, ti = track_of(it)
  local names = {}
  for _, x in ipairs(linked_of(it)) do names[#names + 1] = x:GetName() end
  out[#out + 1] = { name = it:GetName(), track = tostring(tt) .. tostring(ti), linkedTo = names }
end
return with_switch({ ok = true, timeline = tl:GetName(), linked = args.linked, items = out })
''')

# 11. delete_timeline_gaps
_etool(
    "delete_timeline_gaps",
    "Close the gaps of a timeline (default: current): the spans, including any before the first clip, where "
    "no video or audio track has anything. Resolve ripples everything after each gap to the left, so tracks "
    "stay in sync; space on one track that another track fills is not a gap here. Undo with Resolve's Undo. "
    "Requires confirm:true after the user agreed. Returns {ok, before:[{start, end, frames}], after}.",
    _schema({"confirm": _CONFIRM, "timeline": _TIMELINE}, ["confirm"]),
    DESTRUCTIVE, lua=r'''
local tl = need_active_timeline(args.timeline)
local before = all_gaps(tl)
if #before == 0 then return with_switch({ ok = true, timeline = tl:GetName(), before = before, after = before }) end
if not tl:DeleteGaps() then fail("Resolve could not delete the gaps.") end
return with_switch({ ok = true, timeline = tl:GetName(), before = before, after = all_gaps(tl) })
''')

# 12. export_frame
_etool(
    "export_frame",
    "Save one frame of a timeline (default: current) as a still image, as Resolve renders it with effects "
    "and grades. frame is in the timeline's own numbering (see get_timeline_info for startFrame). The format "
    "follows the extension (.png, .jpg, .tif). The folder must exist and the file must not. Returns {ok, path, "
    "frame, width, height}.",
    _schema({"path": {"type": "string", "minLength": 1, "maxLength": 1000,
                      "description": "Absolute output path, e.g. C:/frames/shot.png."},
             "frame": {"type": "integer", "minimum": 0, "description": "Timeline frame to export."},
             "maxDimension": {"type": "integer", "minimum": 16, "maximum": 16384,
                              "description": "Longest edge in pixels (default: timeline resolution)."},
             "quality": {"type": "integer", "minimum": 1, "maximum": 100, "description": "JPEG quality (default 100)."},
             "timeline": _TIMELINE}, ["path", "frame"]),
    WRITE, timeout=60, lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
local ext = (args.path:match("%.([%w]+)$") or ""):lower()
local okExt = { png = true, jpg = true, jpeg = true, tif = true, tiff = true }
if not okExt[ext] then fail("Use a .png, .jpg or .tif file name.") end
local parent = args.path:match("^(.*)[/\\][^/\\]+$")
if parent and parent:match("^%a:$") then parent = parent .. "/" end
if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
if bmd.fileexists(args.path) then fail("File exists: " .. args.path .. "; choose another name.") end
local tl = need_timeline(args.timeline)
local first, last = tl:GetStartFrame(), tl:GetEndFrame()
if args.frame < first or args.frame >= last then
  fail("Frame " .. args.frame .. " is outside the timeline (" .. first .. " to " .. (last - 1) .. ").")
end
local opts = { outputType = "file", filePath = args.path }
if args.maxDimension then opts.maxDimension = args.maxDimension end
if args.quality then opts.quality = args.quality end
local res = tl:ExportFrame(args.frame - first, opts) or {}
if not res.success then fail("Resolve could not export the frame: " .. tostring(res.error or "no reason given") .. ".") end
return { ok = true, timeline = tl:GetName(), path = args.path, frame = args.frame, width = res.width, height = res.height }
''')
