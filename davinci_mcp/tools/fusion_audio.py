"""Fusion and audio tools for timeline items: Fusion compositions of an item (list, add, import, export, load,
rename, delete), Fusion clips, render cache, audio loudness analysis and normalization.

Fusion writes open the Fusion page (create_fusion_clip the Edit page, which Resolve shows afterwards), audio
normalization opens the Fairlight page and the render cache tool opens the Edit page (see editing._tool). Reads do
not switch pages."""

from . import READ_ONLY, WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _CONFIRM, _ITEM_ADDRESS, _ITEM_REQUIRED, _TIMELINE, _schema, _tool
from .edit_extras import _ITEM_REF

_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}
_COMP = {"type": "string", "minLength": 1, "maxLength": 200,
         "description": "Composition name from get_item_fusion_comps."}
_ITEMS = {"type": "array", "minItems": 1, "maxItems": 50, "items": _ITEM_REF}
_LOUDNESS = ["ITU-R BS.1770-1", "ITU-R BS.1770-4", "ATSC A/85", "EBU R128", "OP-59", "TR-B32", "AGCOM 219/09/CSP",
             "Netflix", "YouTube", "Disney - 2.0", "Disney - 5.1+", "TencentVideo"]
_PEAK = ["Sample Peak Program", "True Peak"]

# Lua helpers for this module. They run after editing._HELPERS.
_EXTRA = r'''
local function comp_names(it) return it:GetFusionCompNameList() or {} end
local function comp_index(it, name)
  local found, n = nil, 0
  for i, x in ipairs(comp_names(it)) do if x == name then found = found or i; n = n + 1 end end
  if not found then fail("The item has no Fusion composition named '" .. name .. "' (see get_item_fusion_comps).") end
  if n > 1 then fail("The item has " .. n .. " compositions named '" .. name .. "'; rename one in Resolve first.") end
  return found
end
local function comp_tools(comp)
  local out = {}
  local ok, list = pcall(function() return comp:GetToolList(false) end)
  if ok and type(list) == "table" then
    for _, t in pairs(list) do
      local okA, a = pcall(function() return t:GetAttrs() end)
      out[#out + 1] = (okA and a and a.TOOLS_Name or "?") .. " (" .. (okA and a and a.TOOLS_RegID or "?") .. ")"
    end
  end
  table.sort(out)
  return out
end
local function comps_of(it, with_tools)
  local out = {}
  for i, n in ipairs(comp_names(it)) do
    local row = { index = i, name = n }
    if with_tools then
      local c = it:GetFusionCompByIndex(i)
      row.tools = c and comp_tools(c) or {}
    end
    out[#out + 1] = row
  end
  return out
end
local function item_list(args, active)
  local list, seen = {}, {}
  for _, ref in ipairs(args.items) do
    local _, it = need_item({ timeline = args.timeline, trackType = ref.trackType, trackIndex = ref.trackIndex,
                              itemIndex = ref.itemIndex, expectedName = ref.expectedName }, active)
    if not seen[it:GetUniqueId()] then seen[it:GetUniqueId()] = true; list[#list + 1] = it end
  end
  return list
end
local function levels(it, standard)
  local ok, v = pcall(function() return it:AnalyzeAudioLevels(standard) end)
  if not ok or type(v) ~= "table" then return nil end
  return { integratedLUFS = v.Integrated, truePeakDBFS = v.TruePeak }
end
'''


def _ftool(name, description, schema, annotations, lua, timeout=30, page=None):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_EXTRA)


_ONE = dict(_ITEM_ADDRESS)

# 1. get_item_fusion_comps
_ftool(
    "get_item_fusion_comps",
    "List the Fusion compositions of one timeline item, in order, with the tools in each (name and type). "
    "Resolve allows two compositions with the same name; such names are reported in duplicateNames. Returns "
    "{timeline, item, comps:[{index, name, tools}], duplicateNames}.",
    _schema(dict(_ONE), _ITEM_REQUIRED), READ_ONLY, lua=r'''
local tl, it = need_item(args)
local seen, dup = {}, {}
for _, n in ipairs(comp_names(it)) do
  if seen[n] then dup[#dup + 1] = n end
  seen[n] = true
end
return { timeline = tl:GetName(), item = it:GetName(), comps = comps_of(it, true), duplicateNames = dup }
''')

# 2. add_item_fusion_comp
_ftool(
    "add_item_fusion_comp",
    "Add an empty Fusion composition (MediaIn to MediaOut) to one timeline item; Resolve names it "
    "\"Composition N\". Returns {ok, item, added, comps}.",
    _schema(dict(_ONE), _ITEM_REQUIRED), WRITE, page="fusion", lua=r'''
local tl, it = need_item(args, true)
local before = {}
for _, n in ipairs(comp_names(it)) do before[n] = (before[n] or 0) + 1 end
if not it:AddFusionComp() then fail("Resolve could not add a Fusion composition to '" .. it:GetName() .. "'.") end
local added
for _, n in ipairs(comp_names(it)) do
  if (before[n] or 0) > 0 then before[n] = before[n] - 1 else added = n end
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), added = added, comps = comps_of(it, false) })
''')

# 3. import_item_fusion_comp
_ftool(
    "import_item_fusion_comp",
    "Load a Fusion composition file (.comp or .setting) into one timeline item. In Resolve 21.2 this replaces "
    "the content of the item's active composition, so name the composition to replace in into (it is made "
    "active first); an item without compositions gets a new \"Composition 1\". Returns {ok, item, into, "
    "comps:[{index, name, tools}]}.",
    _schema(dict(_ONE, path=dict(_ABS, description="Absolute path of the .comp or .setting file."),
                 into=dict(_COMP, description="Composition whose content is replaced; required when the item has "
                                              "compositions.")),
            _ITEM_REQUIRED + ["path"]),
    WRITE, page="fusion", lua=r'''
if not is_abs(args.path) or not bmd.fileexists(args.path) or bmd.direxists(args.path) then
  fail("File not found: " .. tostring(args.path) .. ".")
end
local e = (args.path:match("%.([^./\\]+)$") or ""):lower()
if e ~= "comp" and e ~= "setting" then fail("Use a .comp or .setting file.") end
local tl, it = need_item(args, true)
local into = nil
if #comp_names(it) > 0 then
  if not args.into then fail("The item has compositions; name the one to replace in into (see get_item_fusion_comps).") end
  comp_index(it, args.into)
  if not it:LoadFusionCompByName(args.into) then fail("Resolve could not make '" .. args.into .. "' active.") end
  into = args.into
elseif args.into then
  fail("The item has no compositions; leave into out and a new one is made.")
end
if not it:ImportFusionComp(args.path) then fail("Resolve could not import " .. args.path .. ".") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), into = into or comp_names(it)[1],
                     comps = comps_of(it, true) })
''')

# 4. export_item_fusion_comp
_ftool(
    "export_item_fusion_comp",
    "Save one Fusion composition of a timeline item to a .comp file. Resolve replaces an existing file without "
    "asking, so the tool refuses one; the folder must exist. Returns {ok, item, comp, path}.",
    _schema(dict(_ONE, comp=_COMP, path=dict(_ABS, description="Absolute output path ending in .comp.")),
            _ITEM_REQUIRED + ["comp", "path"]),
    WRITE, lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
if not args.path:lower():match("%.comp$") then fail("Use a .comp file name.") end
local parent = args.path:match("^(.*)[/\\][^/\\]+$")
if parent and parent:match("^%a:$") then parent = parent .. "/" end
if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
if bmd.fileexists(args.path) or bmd.direxists(args.path) then fail("Already exists: " .. args.path .. "; choose another name.") end
local tl, it = need_item(args)
local i = comp_index(it, args.comp)
if not it:ExportFusionComp(args.path, i) or not bmd.fileexists(args.path) then
  fail("Resolve could not export '" .. args.comp .. "' to " .. args.path .. ".")
end
return { ok = true, timeline = tl:GetName(), item = it:GetName(), comp = args.comp, path = args.path }
''')

# 5. set_item_fusion_comp
_ftool(
    "set_item_fusion_comp",
    "Make one Fusion composition of a timeline item the active one (load:true; the item then shows it) and/or "
    "rename it (newName, which must not be in use on the item: Resolve would accept a duplicate). Returns "
    "{ok, item, comp, comps}.",
    _schema(dict(_ONE, comp=_COMP,
                 load={"type": "boolean", "description": "Make the composition the active one."},
                 newName={"type": "string", "minLength": 1, "maxLength": 200, "description": "New composition name."}),
            _ITEM_REQUIRED + ["comp"]),
    WRITE, page="fusion", lua=r'''
if not args.load and not args.newName then fail("Give load:true and/or newName.") end
local tl, it = need_item(args, true)
comp_index(it, args.comp)
local name = args.comp
if args.newName and args.newName ~= name then
  for _, n in ipairs(comp_names(it)) do
    if n == args.newName then fail("The item already has a composition named '" .. n .. "'.") end
  end
  if not it:RenameFusionCompByName(name, args.newName) then fail("Resolve could not rename '" .. name .. "'.") end
  name = args.newName
end
if args.load and not it:LoadFusionCompByName(name) then fail("Resolve could not load '" .. name .. "'.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), comp = name, loaded = args.load == true,
                     comps = comps_of(it, false) })
''')

# 6. delete_item_fusion_comp
_ftool(
    "delete_item_fusion_comp",
    "Delete one Fusion composition of a timeline item. Resolve does not delete the item's active composition "
    "(the one shown, which is also the last one left); make another one active first with set_item_fusion_comp "
    "load:true. Irreversible except via Resolve's Undo. Requires confirm:true after the user agreed. Returns "
    "{ok, item, deleted, comps}.",
    _schema(dict(_ONE, confirm=_CONFIRM, comp=_COMP), _ITEM_REQUIRED + ["confirm", "comp"]),
    DESTRUCTIVE, page="fusion", lua=r'''
local tl, it = need_item(args, true)
comp_index(it, args.comp)
if #comp_names(it) < 2 then fail("'" .. args.comp .. "' is the item's only composition; Resolve does not delete the last one.") end
if not it:DeleteFusionCompByName(args.comp) then
  fail("Resolve did not delete '" .. args.comp .. "'. It refuses the active composition; make another one active with " ..
       "set_item_fusion_comp load:true, then delete this one.")
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), deleted = args.comp,
                     comps = comps_of(it, false) })
''')

# 7. create_fusion_clip
_ftool(
    "create_fusion_clip",
    "Combine video timeline items into one Fusion clip (one item whose composition holds the clips), like "
    "Edit > New Fusion Clip; Resolve shows the Edit page afterwards. Returns {ok, timeline, fusionClip:{name, "
    "track, start, end}}.",
    _schema({"items": dict(_ITEMS, description="Video items to combine."), "timeline": _TIMELINE}, ["items"]),
    WRITE, page="edit", lua=r'''
local tl = need_active_timeline(args.timeline)
local list = item_list(args, true)
for _, it in ipairs(list) do
  local okT, tp = pcall(function() return it:GetTrackTypeAndIndex() end)
  if okT and tp and tp[1] ~= "video" then fail("'" .. it:GetName() .. "' is not a video item.") end
end
local fc = tl:CreateFusionClip(list)
if not fc then fail("Resolve could not create a Fusion clip from these items.") end
local okP, tp = pcall(function() return fc:GetTrackTypeAndIndex() end)
return with_switch({ ok = true, timeline = tl:GetName(),
                     fusionClip = { name = fc:GetName(), track = okP and tp and (tp[1] .. tp[2]) or nil,
                                    start = fc:GetStart(), ["end"] = fc:GetEnd() } })
''')

# 8. set_item_render_cache
_ftool(
    "set_item_render_cache",
    "Set the render cache of one video timeline item, like the clip menu's Render Cache Fusion Output "
    "(auto, on or off) and Render Cache Color Output (on or off). Returns {ok, item, fusionOutputCache, "
    "colorOutputCache}.",
    _schema(dict(_ONE, fusion={"type": "string", "enum": ["auto", "on", "off"], "description": "Fusion output cache."},
                 color={"type": "boolean", "description": "Color output cache."}), _ITEM_REQUIRED),
    WRITE_IDEMPOTENT, page="edit", lua=r'''
if args.fusion == nil and args.color == nil then fail("Give fusion and/or color.") end
local tl, it = need_item(args, true)
local names = { [-1] = "auto", [0] = "off", [1] = "on" }
if args.fusion then
  local v = ({ auto = resolve.CACHE_AUTO_ENABLED, on = resolve.CACHE_ENABLED, off = resolve.CACHE_DISABLED })[args.fusion]
  if not it:SetFusionOutputCache(v) then fail("Resolve could not set the Fusion output cache.") end
end
if args.color ~= nil then
  -- Resolve 21.2 refuses Lua booleans here; it takes 1 and 0.
  if not it:SetColorOutputCache(args.color and 1 or 0) then fail("Resolve could not set the Color output cache.") end
end
local f = tonumber(it:GetIsFusionOutputCacheEnabled())
local c = tonumber(it:GetIsColorOutputCacheEnabled())
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), fusionOutputCache = names[f] or f,
                     colorOutputCache = c == 1 })
''')

# 9. analyze_audio_levels
_ftool(
    "analyze_audio_levels",
    "Measure the loudness of audio timeline items (integrated LUFS and true peak dBFS) by a loudness standard "
    "(default EBU R128). Returns {timeline, standard, items:[{name, track, integratedLUFS, truePeakDBFS}]}.",
    _schema({"items": dict(_ITEMS, description="Audio items to measure."),
             "standard": {"type": "string", "enum": _LOUDNESS, "description": "Loudness standard (default EBU R128)."},
             "timeline": _TIMELINE}, ["items"]),
    READ_ONLY, timeout=120, lua=r'''
local tl = need_timeline(args.timeline)
local std = args.standard or "EBU R128"
local out = {}
for _, it in ipairs(item_list(args, false)) do
  local okT, tp = pcall(function() return it:GetTrackTypeAndIndex() end)
  local row = levels(it, std)
  if not row then fail("Resolve could not measure '" .. it:GetName() .. "'.") end
  row.name = it:GetName()
  row.track = okT and tp and (tp[1] .. tp[2]) or nil
  out[#out + 1] = row
end
return { timeline = tl:GetName(), standard = std, items = out }
''')

# 10. normalize_audio
_ftool(
    "normalize_audio",
    "Normalize the level of audio timeline items, like the clip menu's Normalize Audio Levels. Peak modes "
    "(Sample Peak Program, True Peak) use targetLevel in dBFS (default -9). ITU-R BS.1770 modes use "
    "targetLoudness in LUFS; the other loudness standards (EBU R128, YouTube, Netflix...) use their own "
    "target and ignore targetLoudness. setLevel relative keeps the items' level differences, independent "
    "sets each one. Returns {ok, mode, items:[{name, before, after}]} with EBU R128 measurements.",
    _schema({"items": dict(_ITEMS, description="Audio items to normalize."),
             "mode": {"type": "string", "enum": _PEAK + _LOUDNESS, "description": "Normalization mode."},
             "targetLevel": {"type": "number", "minimum": -60, "maximum": 0, "description": "Peak target in dBFS."},
             "targetLoudness": {"type": "number", "minimum": -60, "maximum": 0,
                                "description": "Loudness target in LUFS (ITU-R BS.1770 modes)."},
             "setLevel": {"type": "string", "enum": ["relative", "independent"], "description": "Default relative."},
             "timeline": _TIMELINE}, ["items", "mode"]),
    WRITE, timeout=300, page="fairlight", lua=r'''
local tl = need_active_timeline(args.timeline)
local list = item_list(args, true)
local peak = args.mode == "Sample Peak Program" or args.mode == "True Peak"
if args.targetLevel ~= nil and not peak then fail("targetLevel is for the peak modes; use targetLoudness.") end
if args.targetLoudness ~= nil and not args.mode:match("^ITU%-R") then
  fail("Only the ITU-R BS.1770 modes take targetLoudness; " .. args.mode .. " uses its own target.")
end
local opts = { normalizationMode = args.mode }
if args.targetLevel ~= nil then opts.targetLevel = args.targetLevel end
if args.targetLoudness ~= nil then opts.targetLoudness = args.targetLoudness end
if args.setLevel == "independent" then opts.setLevelMode = resolve.NORMALIZE_AUDIO_SET_LEVEL_INDEPENDENT
else opts.setLevelMode = resolve.NORMALIZE_AUDIO_SET_LEVEL_RELATIVE end
local before = {}
for i, it in ipairs(list) do before[i] = levels(it, "EBU R128") end
if not tl:NormalizeAudioLevel(list, opts) then fail("Resolve could not normalize the items.") end
local out = {}
for i, it in ipairs(list) do out[i] = { name = it:GetName(), before = before[i], after = levels(it, "EBU R128") } end
return with_switch({ ok = true, timeline = tl:GetName(), mode = args.mode, items = out })
''')
