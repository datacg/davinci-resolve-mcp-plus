"""Color-page tools: node graph (LUT, CDL, node label/color/enable), DRX grades, copy and reset grades, color
versions, LUT export, gallery stills and color groups. Items are addressed as in editing.py."""

from . import READ_ONLY, WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _HELPERS as _EDIT_HELPERS, _ITEM_ADDRESS, _ITEM_REQUIRED, _CONFIRM, _CLIP_COLORS, _schema, _tool

_NODE_COLORS = list(_CLIP_COLORS)
_NODE = {"type": "integer", "minimum": 1, "description": "1-based node number (see get_item_grade)."}
_VERSION_TYPE = {"type": "string", "enum": ["local", "remote"], "description": "Version type (default local)."}
_RGB = {"type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "number", "minimum": -100, "maximum": 100}}
_STILL_FORMATS = ["dpx", "cin", "tif", "jpg", "png", "ppm", "bmp", "xpm", "drx"]
_ABS_PATH = {"type": "string", "minLength": 1, "maxLength": 1000}

# Shared Lua: the editing helpers plus graph access.
_HELPERS = _EDIT_HELPERS + r'''
local function need_graph(it)
  local ok, g = pcall(function() return it:GetNodeGraph() end)
  if not ok or not g then fail("Resolve returned no node graph for item '" .. tostring(it:GetName()) .. "'.") end
  return g
end
local function need_node(g, n)
  local count = g:GetNumNodes() or 0
  if n > count then fail("Node " .. n .. " does not exist; the item has " .. count .. " node(s).") end
end
local function vtype(name) if name == "remote" then return 1 end return 0 end
local function has_version(it, name, vt)
  for _, n in ipairs(it:GetVersionNameList(vt) or {}) do if n == name then return true end end
  return false
end
local function parent_dir(path)
  local parent = tostring(path):match("^(.*)[/\\][^/\\]+$")
  if parent and parent:match("^%a:$") then parent = parent .. "/" end
  return parent
end
'''


def _ctool(name, description, schema, annotations, lua, timeout=30, page=None):
    # _tool prepends editing._HELPERS; add the graph helpers that follow it here. The helpers stay outside
    # the tool's own code, after the open_page call that _tool adds for page tools.
    _tool(name, description, schema, annotations, lua=lua, timeout=timeout, page=page,
          helpers=_HELPERS[len(_EDIT_HELPERS):])


def _item_schema(extra=None, required=None):
    props = dict(_ITEM_ADDRESS)
    props.update(extra or {})
    return _schema(props, _ITEM_REQUIRED + (required or []))


# 1. get_item_grade
_ctool(
    "get_item_grade",
    "Describe the color grade of one timeline item: its nodes (label, color, enabled, LUT, tools used, the "
    "ASC CDL equivalent of the primaries and the node cache mode), the current color version, the local and remote version names "
    "and the color group. Returns {timeline, item, nodeCount, nodes, version, versions, colorGroup}.",
    _item_schema(), READ_ONLY, lua=r'''
local tl, it = need_item(args)
local g = need_graph(it)
local nodes = {}
for i = 1, (g:GetNumNodes() or 0) do
  local okC, cdl = pcall(function() return it:GetCDL(i) end)
  local color = g:GetNodeColor(i)
  nodes[#nodes + 1] = { index = i, label = g:GetNodeLabel(i), color = (color ~= "" and color) or nil,
                        enabled = g:GetNodeEnabled(i), lut = (g:GetLUT(i) ~= "" and g:GetLUT(i)) or nil,
                        tools = g:GetToolsInNode(i) or {}, cdl = okC and cdl or nil,
                        cacheMode = ({ [-1] = "auto", [0] = "off", [1] = "on" })[tonumber(g:GetNodeCacheMode(i))] }
end
local v = it:GetCurrentVersion() or {}
local cg = it:GetColorGroup()
return { timeline = tl:GetName(), isCurrentTimeline = is_current(tl), item = it:GetName(),
         nodeCount = #nodes, nodes = nodes,
         version = { name = v.versionName, type = (v.versionType == 1) and "remote" or "local" },
         versions = { ["local"] = it:GetVersionNameList(0) or {}, remote = it:GetVersionNameList(1) or {} },
         colorGroup = cg and cg:GetName() or nil }
''')

# 2. set_node_lut
_ctool(
    "set_node_lut",
    "Apply a LUT to one node of a timeline item. lutPath is an absolute path or a path relative to Resolve's "
    "LUT folders (as get_item_grade reports it); an empty string removes the LUT. Resolve only accepts LUTs it "
    "has discovered, so the LUT list is refreshed once if the first attempt fails. Returns {ok, item, node, lut}.",
    _item_schema({"node": _NODE,
                  "lutPath": {"type": "string", "maxLength": 1000,
                              "description": "LUT file path (absolute or relative to the LUT folders); \"\" removes it."}},
                 ["node", "lutPath"]),
    WRITE_IDEMPOTENT, page="color", lua=r'''
local tl, it = need_item(args, true)
local g = need_graph(it)
need_node(g, args.node)
local ok = g:SetLUT(args.node, args.lutPath)
if not ok and args.lutPath ~= "" then
  need_project():RefreshLUTList()
  g = need_graph(it)
  ok = g:SetLUT(args.node, args.lutPath)
end
if not ok then fail("Resolve refused LUT '" .. args.lutPath .. "' on node " .. args.node .. " (check the path and the LUT format).") end
local lut = g:GetLUT(args.node)
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), node = args.node,
                     lut = (lut ~= "" and lut) or nil })
''')

# 3. set_node_cdl
_ctool(
    "set_node_cdl",
    "Set ASC CDL values (slope, offset, power as [R, G, B], and saturation) on one node of a timeline item. "
    "Omitted parts keep their current values. Returns {ok, item, node, cdl} with the values read back.",
    _item_schema({"node": _NODE,
                  "slope": dict(_RGB, description="Slope as [R, G, B] (1.0 = unchanged)."),
                  "offset": dict(_RGB, description="Offset as [R, G, B] (0.0 = unchanged)."),
                  "power": dict(_RGB, description="Power as [R, G, B] (1.0 = unchanged)."),
                  "saturation": {"type": "number", "minimum": 0, "maximum": 4,
                                 "description": "Saturation (1.0 = unchanged)."}},
                 ["node"]),
    WRITE_IDEMPOTENT, page="color", lua=r'''
if not (args.slope or args.offset or args.power or args.saturation) then
  fail("Give at least one of slope, offset, power or saturation.")
end
local tl, it = need_item(args, true)
local g = need_graph(it)
need_node(g, args.node)
local cur = it:GetCDL(args.node) or {}
local function rgb(t, fallback)
  if t == nil then return fallback end
  return string.format("%.6g %.6g %.6g", t[1], t[2], t[3])
end
local cdl = { NodeIndex = args.node,
              Slope = rgb(args.slope, cur.Slope or "1 1 1"),
              Offset = rgb(args.offset, cur.Offset or "0 0 0"),
              Power = rgb(args.power, cur.Power or "1 1 1"),
              Saturation = args.saturation or tonumber(cur.Saturation) or 1 }
if not it:SetCDL(cdl) then fail("Resolve refused the CDL values for node " .. args.node .. ".") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), node = args.node,
                     cdl = it:GetCDL(args.node) })
''')

# 4. set_node
_ctool(
    "set_node",
    "Change one node of a timeline item: its label, its color (\"None\" clears it), whether it is enabled and "
    "its render cache mode. Returns {ok, item, node, label, color, enabled, cacheMode}.",
    _item_schema({"node": _NODE,
                  "label": {"type": "string", "maxLength": 200, "description": "Node label (\"\" clears it)."},
                  "color": {"type": "string", "enum": ["None"] + _NODE_COLORS,
                            "description": "Node color, or \"None\" to clear it."},
                  "enabled": {"type": "boolean", "description": "Enable (true) or bypass (false) the node."},
                  "cacheMode": {"type": "string", "enum": ["auto", "on", "off"], "description": "Node render cache mode."}},
                 ["node"]),
    WRITE_IDEMPOTENT, page="color", lua=r'''
if args.label == nil and args.color == nil and args.enabled == nil and args.cacheMode == nil then
  fail("Give at least one of label, color, enabled or cacheMode.")
end
local tl, it = need_item(args, true)
local g = need_graph(it)
need_node(g, args.node)
local n = args.node
if args.label ~= nil and not g:SetNodeLabel(n, args.label) then fail("Resolve refused the label for node " .. n .. ".") end
if args.color ~= nil and not g:SetNodeColor(n, (args.color == "None") and "" or args.color) then
  fail("Resolve refused color " .. args.color .. " for node " .. n .. ".")
end
if args.enabled ~= nil and not g:SetNodeEnabled(n, args.enabled) then
  fail("Resolve could not " .. (args.enabled and "enable" or "bypass") .. " node " .. n .. ".")
end
if args.cacheMode ~= nil then
  local v = ({ auto = resolve.CACHE_AUTO_ENABLED, on = resolve.CACHE_ENABLED, off = resolve.CACHE_DISABLED })[args.cacheMode]
  if not g:SetNodeCacheMode(n, v) then fail("Resolve refused cache mode " .. args.cacheMode .. " for node " .. n .. ".") end
end
local color = g:GetNodeColor(n)
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), node = n, label = g:GetNodeLabel(n),
                     color = (color ~= "" and color) or nil, enabled = g:GetNodeEnabled(n),
                     cacheMode = ({ [-1] = "auto", [0] = "off", [1] = "on" })[tonumber(g:GetNodeCacheMode(n))] })
''')

# 5. apply_grade_from_drx
_ctool(
    "apply_grade_from_drx",
    "Replace the grade of one timeline item with the grade in a .drx file (a still exported from the gallery). "
    "gradeMode: no_keyframes, source_timecode (keyframes aligned by source timecode) or start_frames (aligned "
    "by start frame). The current grade is lost except through Resolve's Undo or a color version, so add a "
    "version first if it should be kept. Requires confirm:true after the user agreed. Returns {ok, item, nodeCount}.",
    _item_schema({"confirm": _CONFIRM,
                  "path": dict(_ABS_PATH, description="Absolute path of the .drx file."),
                  "gradeMode": {"type": "string", "enum": ["no_keyframes", "source_timecode", "start_frames"],
                                "description": "How keyframes are aligned (default no_keyframes)."},
                  "allLayers": {"type": "boolean", "description": "Apply to every node-stack layer (default: active layer only)."}},
                 ["confirm", "path"]),
    DESTRUCTIVE, page="color", lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
if not args.path:lower():match("%.drx$") then fail("The file must be a .drx grade.") end
if not bmd.fileexists(args.path) then fail("File not found: " .. args.path .. ".") end
local tl, it = need_item(args, true)
local modes = { no_keyframes = 0, source_timecode = 1, start_frames = 2 }
local g = need_graph(it)
local ok = g:ApplyGradeFromDRX(args.path, modes[args.gradeMode or "no_keyframes"], args.allLayers or false)
if not ok then fail("Resolve could not apply the grade from " .. args.path .. ".") end
-- The old Graph object is invalid after ApplyGradeFromDRX; fetch it again.
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), nodeCount = need_graph(it):GetNumNodes() })
''')

# 6. copy_grade
_ctool(
    "copy_grade",
    "Copy the current grade of one timeline item to other items on the same timeline, replacing their "
    "grades. Targets are {trackIndex, itemIndex, expectedName} on video tracks. Requires confirm:true after "
    "the user agreed. Returns {ok, source, targets}.",
    _item_schema({"confirm": _CONFIRM,
                  "targets": {"type": "array", "minItems": 1, "maxItems": 100,
                              "description": "Items that receive the grade.",
                              "items": {"type": "object", "additionalProperties": False,
                                        "required": ["trackIndex", "itemIndex"],
                                        "properties": {
                                            "trackIndex": {"type": "integer", "minimum": 1, "description": "1-based video track."},
                                            "itemIndex": {"type": "integer", "minimum": 1, "description": "1-based item position."},
                                            "expectedName": {"type": "string", "maxLength": 500,
                                                             "description": "Item name; refused on mismatch."}}}}},
                 ["confirm", "targets"]),
    DESTRUCTIVE, page="color", lua=r'''
local tl, it = need_item(args, true)
local list, names = {}, {}
for _, t in ipairs(args.targets) do
  local _, target = need_item({ timeline = args.timeline, trackType = "video", trackIndex = t.trackIndex,
                                itemIndex = t.itemIndex, expectedName = t.expectedName })
  if target:GetUniqueId() == it:GetUniqueId() then fail("The source item cannot also be a target.") end
  list[#list + 1] = target
  names[#names + 1] = target:GetName()
end
if not it:CopyGrades(list) then fail("Resolve could not copy the grade.") end
return with_switch({ ok = true, timeline = tl:GetName(), source = it:GetName(), targets = names })
''')

# 7. reset_item_grade
_ctool(
    "reset_item_grade",
    "Reset every node of one timeline item's current grade (Resolve's Reset All Grades and Nodes). The "
    "grade is lost except through Resolve's Undo or a color version. Requires confirm:true after the user "
    "agreed. Returns {ok, item, nodeCount}.",
    _item_schema({"confirm": _CONFIRM}, ["confirm"]), DESTRUCTIVE, page="color", lua=r'''
local tl, it = need_item(args, true)
if not need_graph(it):ResetAllGrades() then fail("Resolve could not reset the grade.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), nodeCount = need_graph(it):GetNumNodes() })
''')

# 8. set_color_version
_ctool(
    "set_color_version",
    "Work with the color versions of one timeline item: add a new version (it becomes the current one), "
    "load an existing version, or rename one. Returns {ok, item, action, current, versions}.",
    _item_schema({"action": {"type": "string", "enum": ["add", "load", "rename"], "description": "What to do."},
                  "name": {"type": "string", "minLength": 1, "maxLength": 200,
                           "description": "Version to add or load, or the current name when renaming."},
                  "newName": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New name (rename only)."},
                  "versionType": _VERSION_TYPE},
                 ["action", "name"]),
    WRITE, page="color", lua=r'''
if (args.action == "rename") ~= (args.newName ~= nil) then fail("newName is required for rename and only for rename.") end
local tl, it = need_item(args, true)
local vt = vtype(args.versionType)
-- Resolve accepts duplicate version names, which makes load/rename/delete by name ambiguous.
local taken = (args.action == "rename") and args.newName or ((args.action == "add") and args.name or nil)
if taken and has_version(it, taken, vt) then fail("A version named '" .. taken .. "' already exists.") end
local ok
if args.action == "add" then ok = it:AddVersion(args.name, vt)
elseif args.action == "load" then ok = it:LoadVersionByName(args.name, vt)
else ok = it:RenameVersionByName(args.name, args.newName, vt) end
if not ok then
  fail("Resolve could not " .. args.action .. " version '" .. args.name .. "' (a version with that name may " ..
       (args.action == "add" and "already exist" or "not exist") .. ").")
end
local v = it:GetCurrentVersion() or {}
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), action = args.action,
                     current = v.versionName, versions = it:GetVersionNameList(vt) or {} })
''')

# 9. delete_color_version
_ctool(
    "delete_color_version",
    "Delete one color version of a timeline item. The version in use is refused; load another first. "
    "Requires confirm:true after the user agreed. Returns {ok, item, deleted, versions}.",
    _item_schema({"confirm": _CONFIRM,
                  "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Version to delete."},
                  "versionType": _VERSION_TYPE},
                 ["confirm", "name"]),
    DESTRUCTIVE, page="color", lua=r'''
local tl, it = need_item(args, true)
local vt = vtype(args.versionType)
local cur = it:GetCurrentVersion() or {}
if cur.versionName == args.name and (cur.versionType or 0) == vt then
  fail("Version '" .. args.name .. "' is the one in use; load another version first.")
end
if not it:DeleteVersionByName(args.name, vt) then fail("No version named '" .. args.name .. "' to delete.") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), deleted = args.name,
                     versions = it:GetVersionNameList(vt) or {} })
''')

# 10. export_item_lut
_ctool(
    "export_item_lut",
    "Export the grade of one timeline item as a LUT file (17, 33 or 65 point .cube, or Panasonic VLUT). The "
    "folder must exist and the file must not. Resolve exports LUTs only from the Color page. "
    "Returns {ok, item, path, size}.",
    _item_schema({"path": dict(_ABS_PATH, description="Absolute output path, e.g. C:/LUTs/shot1.cube."),
                  "size": {"type": "string", "enum": ["17PTCUBE", "33PTCUBE", "65PTCUBE", "PANASONICVLUT"],
                           "description": "LUT size and type (default 33PTCUBE)."}},
                 ["path"]),
    WRITE, timeout=60, page="color", lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
local parent = parent_dir(args.path)
if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
if bmd.fileexists(args.path) then fail("File exists: " .. args.path .. "; choose another name.") end
local size = args.size or "33PTCUBE"
local kind = resolve["EXPORT_LUT_" .. size]
if kind == nil then fail("This Resolve build has no LUT export type " .. size .. ".") end
local tl, it = need_item(args, true)
-- Resolve 21.2: ExportLUT fails outside the Color page, and after a failed ExportLUT the next CopyGrades
-- crashes Resolve. This tool opens the Color page first (open_page).
local ok = it:ExportLUT(kind, args.path)
if not ok or not bmd.fileexists(args.path) then fail("Resolve could not export the LUT to " .. args.path .. ".") end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), path = args.path, size = size })
''')

# 11. list_gallery_stills
_ctool(
    "list_gallery_stills",
    "List the gallery still albums (and PowerGrade albums) of the current project with each album's stills "
    "by 1-based index and label, and which album is current. Returns {current, albums:[{name, kind, "
    "isCurrent, stillCount, stills}]}.",
    _schema({"limit": {"type": "integer", "minimum": 1, "maximum": 200,
                       "description": "Stills listed per album (default 50)."}}),
    READ_ONLY, lua=r'''
local gal = need_project():GetGallery()
if not gal then fail("Resolve returned no gallery for this project.") end
local cur = gal:GetCurrentStillAlbum()
local curName = cur and gal:GetAlbumName(cur) or nil
local out = {}
local function add(list, kind)
  for _, a in ipairs(list or {}) do
    local stills = a:GetStills() or {}
    local slice = page_slice(stills, 0, args.limit or 50, 200)
    local rows = {}
    for i, s in ipairs(slice) do rows[#rows + 1] = { index = i, label = a:GetLabel(s) } end
    out[#out + 1] = { name = gal:GetAlbumName(a), kind = kind, isCurrent = (kind == "stills" and gal:GetAlbumName(a) == curName),
                      stillCount = #stills, stills = rows }
  end
end
add(gal:GetGalleryStillAlbums(), "stills")
add(gal:GetGalleryPowerGradeAlbums(), "powergrade")
return { current = curName, count = #out, albums = out }
''')

# 12. grab_still
_ctool(
    "grab_still",
    "Grab a still of the frame under the playhead on the current timeline into the current gallery album "
    "(move the playhead first with set_timecode). Optionally label it. Returns {ok, album, index, label}.",
    _schema({"label": {"type": "string", "maxLength": 200, "description": "Label for the new still."}}),
    WRITE, timeout=60, page="color", lua=r'''
local tl = need_timeline(nil)
local still = tl:GrabStill()
if not still then fail("Resolve could not grab a still (is there a video clip under the playhead?).") end
local gal = need_project():GetGallery()
local album = gal and gal:GetCurrentStillAlbum()
local index
if album then
  for i, s in ipairs(album:GetStills() or {}) do if s == still then index = i end end
  if args.label and args.label ~= "" then album:SetLabel(still, args.label) end
end
return { ok = true, album = album and gal:GetAlbumName(album) or nil, index = index,
         label = album and album:GetLabel(still) or nil }
''')

# 13. export_gallery_stills
_ctool(
    "export_gallery_stills",
    "Export stills from a gallery album or PowerGrade album (default: the current album) to an existing "
    "folder, as image files or .drx grades (format drx; use with apply_grade_from_drx). stillIndexes are "
    "1-based as listed by list_gallery_stills; omit them to export the whole album. Files are named from "
    "filePrefix (an image export also writes a .drx next to each image; stills of a PowerGrade album get "
    "filePrefix_1, filePrefix_2...); Resolve may replace files with the same names. Returns {ok, album, exported, folder}.",
    _schema({"folder": dict(_ABS_PATH, description="Absolute path of an existing folder."),
             "filePrefix": {"type": "string", "minLength": 1, "maxLength": 100,
                            "pattern": "^[A-Za-z0-9 _.-]+$", "patternHint": "letters, digits, space, _ . -",
                            "description": "File name prefix."},
             "format": {"type": "string", "enum": _STILL_FORMATS, "description": "File format."},
             "album": {"type": "string", "maxLength": 200, "description": "Still or PowerGrade album name (default: the current album)."},
             "stillIndexes": {"type": "array", "minItems": 1, "maxItems": 200, "items": {"type": "integer", "minimum": 1},
                              "description": "1-based stills to export (default all)."}},
            ["folder", "filePrefix", "format"]),
    WRITE, timeout=120, page="color", lua=r'''
if not is_abs(args.folder) then fail("Folder must be an absolute path.") end
if not bmd.direxists(args.folder) then fail("Folder does not exist: " .. args.folder .. ".") end
local gal = need_project():GetGallery()
if not gal then fail("Resolve returned no gallery for this project.") end
local album, powergrade = nil, false
if args.album and args.album ~= "" then
  for _, a in ipairs(gal:GetGalleryStillAlbums() or {}) do if gal:GetAlbumName(a) == args.album then album = a end end
  for _, a in ipairs(gal:GetGalleryPowerGradeAlbums() or {}) do
    if not album and gal:GetAlbumName(a) == args.album then album = a; powergrade = true end
  end
  if not album then fail("No still or PowerGrade album named '" .. args.album .. "'.") end
else
  album = gal:GetCurrentStillAlbum()
  if not album then fail("There is no current still album.") end
end
local stills = album:GetStills() or {}
local chosen = {}
if args.stillIndexes then
  for _, i in ipairs(args.stillIndexes) do
    if not stills[i] then fail("No still #" .. i .. "; the album has " .. #stills .. ".") end
    chosen[#chosen + 1] = stills[i]
  end
else
  chosen = stills
end
if #chosen == 0 then fail("The album has no stills to export.") end
if powergrade and #chosen > 1 then
  -- Resolve 21.2 gives every still of a PowerGrade album the same file name, so each one is exported on its own
  -- with a numbered prefix.
  for i, st in ipairs(chosen) do
    if not album:ExportStills({ st }, args.folder, args.filePrefix .. "_" .. i, args.format) then
      fail("Resolve could not export still " .. i .. " to " .. args.folder .. ".")
    end
  end
elseif not album:ExportStills(chosen, args.folder, args.filePrefix, args.format) then
  fail("Resolve could not export the stills to " .. args.folder .. ".")
end
return { ok = true, album = gal:GetAlbumName(album), exported = #chosen, folder = args.folder }
''')

# 14. list_color_groups
_ctool(
    "list_color_groups",
    "List the color groups of the current project and, for the current timeline, how many clips each has. "
    "Returns {count, groups:[{name, clipCount}]}.",
    _schema({}), READ_ONLY, lua=r'''
local p = need_project()
local tl = p:GetCurrentTimeline()
local out = {}
for _, cg in ipairs(p:GetColorGroupsList() or {}) do
  local row = { name = cg:GetName() }
  if tl then row.clipCount = #(cg:GetClipsInTimeline(tl) or {}) end
  out[#out + 1] = row
end
return { count = #out, timeline = tl and tl:GetName() or nil, groups = out }
''')

# 15. set_item_color_group
_ctool(
    "set_item_color_group",
    "Assign one timeline item to a color group (created if it does not exist and create is true), or remove "
    "it from its group with group \"None\". Returns {ok, item, colorGroup, created}.",
    _item_schema({"group": {"type": "string", "minLength": 1, "maxLength": 200,
                            "description": "Color group name, or \"None\" to remove the item from its group."},
                  "create": {"type": "boolean", "description": "Create the group if it does not exist (default false)."}},
                 ["group"]),
    WRITE, page="color", lua=r'''
local tl, it = need_item(args, true)
local p = need_project()
if args.group == "None" then
  if it:GetColorGroup() and not it:RemoveFromColorGroup() then fail("Resolve could not remove the item from its group.") end
  return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), colorGroup = nil, created = false })
end
local group
for _, cg in ipairs(p:GetColorGroupsList() or {}) do if cg:GetName() == args.group then group = cg end end
local created = false
if not group then
  if not args.create then fail("No color group named '" .. args.group .. "'; pass create:true to create it.") end
  group = p:AddColorGroup(args.group)
  if not group then fail("Resolve could not create color group '" .. args.group .. "'.") end
  created = true
end
if not it:AssignToColorGroup(group) then fail("Resolve could not assign the item to '" .. args.group .. "'.") end
local cg = it:GetColorGroup()
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), colorGroup = cg and cg:GetName() or nil,
                     created = created })
''')
