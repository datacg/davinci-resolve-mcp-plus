"""More Color-page tools: grab stills from every clip, import, label and delete gallery stills, create and set
gallery albums (still and PowerGrade), and the pre-clip and post-clip grades of color groups. Writes open the
Color page (see editing._tool); reads do not switch pages."""

from . import READ_ONLY, WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _CONFIRM, _TIMELINE, _schema, _tool
from .color import _NODE_COLORS, _ctool, _item_schema

_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}
_ALBUM = {"type": "string", "minLength": 1, "maxLength": 200,
          "description": "Still or PowerGrade album name from list_gallery_stills (default: the current album)."}
_GROUP = {"type": "string", "minLength": 1, "maxLength": 200, "description": "Color group name (see list_color_groups)."}
_GRAPH = {"type": "string", "enum": ["pre", "post"], "description": "The group's pre-clip or post-clip grade."}
_NODE = {"type": "integer", "minimum": 1, "description": "1-based node number (see get_color_group_grade)."}

_MORE = r'''
local function gallery()
  local g = need_project():GetGallery()
  if not g then fail("Resolve returned no gallery for this project.") end
  return g
end
local function all_albums(gal)
  local out = {}
  for _, a in ipairs(gal:GetGalleryStillAlbums() or {}) do out[#out + 1] = { album = a, kind = "stills" } end
  for _, a in ipairs(gal:GetGalleryPowerGradeAlbums() or {}) do out[#out + 1] = { album = a, kind = "powergrade" } end
  return out
end
local function album_taken(gal, name)
  for _, x in ipairs(all_albums(gal)) do if gal:GetAlbumName(x.album) == name then return true end end
  return false
end
local function need_album(gal, name)
  if name == nil or name == "" then
    local a = gal:GetCurrentStillAlbum()
    if not a then fail("There is no current album.") end
    return a
  end
  local found, n = nil, 0
  for _, x in ipairs(all_albums(gal)) do
    if gal:GetAlbumName(x.album) == name then found = found or x.album; n = n + 1 end
  end
  if not found then fail("No still or PowerGrade album named '" .. name .. "' (see list_gallery_stills).") end
  if n > 1 then fail(n .. " albums are named '" .. name .. "'; rename one with set_gallery_album first.") end
  return found
end
local function still_rows(album)
  local rows = {}
  for i, s in ipairs(album:GetStills() or {}) do rows[#rows + 1] = { index = i, label = album:GetLabel(s) } end
  return rows
end
local function need_group(name)
  for _, cg in ipairs(need_project():GetColorGroupsList() or {}) do if cg:GetName() == name then return cg end end
  fail("No color group named '" .. name .. "' (see list_color_groups).")
end
local function group_graph(cg, which)
  local ok, g
  if which == "pre" then ok, g = pcall(function() return cg:GetPreClipNodeGraph() end)
  else ok, g = pcall(function() return cg:GetPostClipNodeGraph() end) end
  if not ok or not g then fail("Resolve returned no " .. which .. "-clip graph for group '" .. cg:GetName() .. "'.") end
  return g
end
local function graph_nodes(g)
  local nodes = {}
  for i = 1, (g:GetNumNodes() or 0) do
    local color, lut = g:GetNodeColor(i), g:GetLUT(i)
    nodes[#nodes + 1] = { index = i, label = g:GetNodeLabel(i), color = (color ~= "" and color) or nil,
                          enabled = g:GetNodeEnabled(i), lut = (lut ~= "" and lut) or nil, tools = g:GetToolsInNode(i) or {} }
  end
  return nodes
end
'''


def _cmtool(name, description, schema, annotations, lua, timeout=30, page="color"):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_MORE)


# 1. grab_all_stills
_cmtool(
    "grab_all_stills",
    "Grab a still of every clip of a timeline (default: current) into the current gallery album, from each "
    "clip's first or middle frame. Returns {ok, album, grabbed, stills}.",
    _schema({"frame": {"type": "string", "enum": ["first", "middle"], "description": "Frame of each clip (default first)."},
             "timeline": _TIMELINE}),
    WRITE, timeout=300, lua=r'''
local tl = need_active_timeline(args.timeline)
local gal = gallery()
local album = gal:GetCurrentStillAlbum()
if not album then fail("There is no current still album.") end
local got = tl:GrabAllStills(args.frame == "middle" and 2 or 1)
if not got or #got == 0 then fail("Resolve grabbed no stills (does the timeline have video clips?).") end
return with_switch({ ok = true, timeline = tl:GetName(), album = gal:GetAlbumName(album), grabbed = #got,
                     stills = still_rows(album) })
''')

# 2. import_gallery_stills
_cmtool(
    "import_gallery_stills",
    "Import stills into a gallery or PowerGrade album (default: the current album) from .drx grade files or "
    "image files. Every file must exist: Resolve reports success for a list with a missing file. Returns "
    "{ok, album, added, stills}.",
    _schema({"paths": {"type": "array", "minItems": 1, "maxItems": 100, "items": _ABS,
                       "description": "Absolute paths of .drx or image files."},
             "album": _ALBUM}, ["paths"]),
    WRITE, timeout=120, lua=r'''
for _, p in ipairs(args.paths) do
  if not is_abs(p) or not bmd.fileexists(p) or bmd.direxists(p) then fail("File not found: " .. tostring(p) .. ".") end
end
local gal = gallery()
local album = need_album(gal, args.album)
local before = #(album:GetStills() or {})
if not album:ImportStills(args.paths) then fail("Resolve could not import the stills.") end
local rows = still_rows(album)
return { ok = true, album = gal:GetAlbumName(album), added = #rows - before, stills = rows }
''')

# 3. set_gallery_still_label
_cmtool(
    "set_gallery_still_label",
    "Set the label of one still of a gallery or PowerGrade album (default: the current album). Returns {ok, "
    "album, index, label}.",
    _schema({"index": {"type": "integer", "minimum": 1, "description": "1-based still number (see list_gallery_stills)."},
             "label": {"type": "string", "maxLength": 200, "description": "New label."},
             "album": _ALBUM}, ["index", "label"]),
    WRITE_IDEMPOTENT, lua=r'''
local gal = gallery()
local album = need_album(gal, args.album)
local s = (album:GetStills() or {})[args.index]
if not s then fail("No still #" .. args.index .. " in the album.") end
if not album:SetLabel(s, args.label) then fail("Resolve refused the label.") end
return { ok = true, album = gal:GetAlbumName(album), index = args.index, label = album:GetLabel(s) }
''')

# 4. delete_gallery_stills
_cmtool(
    "delete_gallery_stills",
    "Delete stills from a gallery or PowerGrade album (default: the current album) by 1-based index. "
    "Irreversible except via Resolve's Undo; export them first to keep them. Requires confirm:true after the "
    "user agreed. Returns {ok, album, deleted, stills}.",
    _schema({"confirm": _CONFIRM,
             "stillIndexes": {"type": "array", "minItems": 1, "maxItems": 200, "items": {"type": "integer", "minimum": 1},
                              "description": "1-based stills to delete (see list_gallery_stills)."},
             "album": _ALBUM}, ["confirm", "stillIndexes"]),
    DESTRUCTIVE, lua=r'''
local gal = gallery()
local album = need_album(gal, args.album)
local stills = album:GetStills() or {}
local chosen, seen = {}, {}
for _, i in ipairs(args.stillIndexes) do
  if not stills[i] then fail("No still #" .. i .. "; the album has " .. #stills .. ".") end
  if not seen[i] then seen[i] = true; chosen[#chosen + 1] = stills[i] end
end
if not album:DeleteStills(chosen) then fail("Resolve could not delete the stills.") end
return { ok = true, album = gal:GetAlbumName(album), deleted = #chosen, stills = still_rows(album) }
''')

# 5. create_gallery_album
_cmtool(
    "create_gallery_album",
    "Create a gallery still album or PowerGrade album (PowerGrade albums are shared by every project of the "
    "database) with a name that is not in use. Albums cannot be deleted through Resolve's API, only in the "
    "Gallery. Returns {ok, album, kind}.",
    _schema({"kind": {"type": "string", "enum": ["stills", "powergrade"], "description": "Album kind."},
             "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Album name."}},
            ["kind", "name"]),
    WRITE, lua=r'''
local gal = gallery()
if album_taken(gal, args.name) then fail("An album named '" .. args.name .. "' already exists.") end
local a
if args.kind == "powergrade" then a = gal:CreateGalleryPowerGradeAlbum() else a = gal:CreateGalleryStillAlbum() end
if not a then fail("Resolve could not create the album.") end
if not gal:SetAlbumName(a, args.name) then fail("Resolve created album '" .. gal:GetAlbumName(a) .. "' but refused the name.") end
return { ok = true, album = gal:GetAlbumName(a), kind = args.kind }
''')

# 6. set_gallery_album
_cmtool(
    "set_gallery_album",
    "Rename a gallery or PowerGrade album (to a name not in use: Resolve would accept a duplicate) and/or make "
    "it the current album, where grab_still and grab_all_stills put new stills. Returns {ok, album, current}.",
    _schema({"album": dict(_ALBUM, description="Album name from list_gallery_stills."),
             "newName": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New album name."},
             "makeCurrent": {"type": "boolean", "description": "Make it the current album."}}, ["album"]),
    WRITE, lua=r'''
if not args.newName and not args.makeCurrent then fail("Give newName and/or makeCurrent:true.") end
local gal = gallery()
local a = need_album(gal, args.album)
if args.newName and args.newName ~= args.album then
  if album_taken(gal, args.newName) then fail("An album named '" .. args.newName .. "' already exists.") end
  if not gal:SetAlbumName(a, args.newName) then fail("Resolve refused the name '" .. args.newName .. "'.") end
end
if args.makeCurrent and not gal:SetCurrentStillAlbum(a) then fail("Resolve could not make the album current.") end
local cur = gal:GetCurrentStillAlbum()
return { ok = true, album = gal:GetAlbumName(a), current = cur and gal:GetAlbumName(cur) or nil }
''')

# 7. get_color_group_grade
_cmtool(
    "get_color_group_grade",
    "Describe a color group: its pre-clip and post-clip grades (nodes with label, color, enabled, LUT and "
    "tools used) and its clips on a timeline (default: current). Returns {group, pre, post, clips}.",
    _schema({"group": _GROUP, "timeline": _TIMELINE}, ["group"]),
    READ_ONLY, page=None, lua=r'''
local cg = need_group(args.group)
local tl = find_timeline(args.timeline)
local clips = {}
if tl then
  for _, it in ipairs(cg:GetClipsInTimeline(tl) or {}) do
    local okT, tp = pcall(function() return it:GetTrackTypeAndIndex() end)
    clips[#clips + 1] = { name = it:GetName(), track = okT and tp and (tp[1] .. tp[2]) or nil, start = it:GetStart() }
  end
end
return { group = cg:GetName(), pre = graph_nodes(group_graph(cg, "pre")), post = graph_nodes(group_graph(cg, "post")),
         timeline = tl and tl:GetName() or nil, clips = clips }
''')

# 8. set_color_group_node
_cmtool(
    "set_color_group_node",
    "Change one node of a color group's pre-clip or post-clip grade: label, color (\"None\" clears it), "
    "enabled, and LUT (absolute path or relative to the LUT folders; \"\" removes it). The node cache mode "
    "cannot be set on group grades in Resolve 21.2. Returns {ok, group, graph, node}.",
    _schema({"group": _GROUP, "graph": _GRAPH, "node": _NODE,
             "label": {"type": "string", "maxLength": 200, "description": "Node label (\"\" clears it)."},
             "color": {"type": "string", "enum": ["None"] + _NODE_COLORS, "description": "Node color, or \"None\"."},
             "enabled": {"type": "boolean", "description": "Enable (true) or bypass (false) the node."},
             "lutPath": {"type": "string", "maxLength": 1000, "description": "LUT path; \"\" removes the LUT."}},
            ["group", "graph", "node"]),
    WRITE_IDEMPOTENT, lua=r'''
if args.label == nil and args.color == nil and args.enabled == nil and args.lutPath == nil then
  fail("Give at least one of label, color, enabled or lutPath.")
end
local cg = need_group(args.group)
local g = group_graph(cg, args.graph)
local n = args.node
local count = g:GetNumNodes() or 0
if n > count then fail("Node " .. n .. " does not exist; the " .. args.graph .. "-clip grade has " .. count .. " node(s).") end
if args.label ~= nil and not g:SetNodeLabel(n, args.label) then fail("Resolve refused the label.") end
if args.color ~= nil and not g:SetNodeColor(n, (args.color == "None") and "" or args.color) then
  fail("Resolve refused color " .. args.color .. ".")
end
if args.enabled ~= nil and not g:SetNodeEnabled(n, args.enabled) then fail("Resolve could not change the node's enabled state.") end
if args.lutPath ~= nil then
  local ok = g:SetLUT(n, args.lutPath)
  if not ok and args.lutPath ~= "" then
    need_project():RefreshLUTList()
    g = group_graph(cg, args.graph)
    ok = g:SetLUT(n, args.lutPath)
  end
  if not ok then fail("Resolve refused LUT '" .. args.lutPath .. "'.") end
end
return { ok = true, group = cg:GetName(), graph = args.graph, node = graph_nodes(g)[n] }
''')

# 9. reset_color_group_grade
_cmtool(
    "reset_color_group_grade",
    "Reset a color group's pre-clip grade, post-clip grade or both, clearing node labels too. Irreversible "
    "except via Resolve's Undo. Requires confirm:true after the user agreed. Returns {ok, group, reset}.",
    _schema({"confirm": _CONFIRM, "group": _GROUP,
             "graph": {"type": "string", "enum": ["pre", "post", "both"], "description": "Which grade to reset."}},
            ["confirm", "group", "graph"]),
    DESTRUCTIVE, lua=r'''
local cg = need_group(args.group)
local which = args.graph == "both" and { "pre", "post" } or { args.graph }
for _, w in ipairs(which) do
  if not group_graph(cg, w):ResetAllGrades() then fail("Resolve could not reset the " .. w .. "-clip grade.") end
end
return { ok = true, group = cg:GetName(), reset = which }
''')

# 10. rename_color_group
_cmtool(
    "rename_color_group",
    "Rename a color group to a name that is not in use. Returns {ok, group}.",
    _schema({"group": _GROUP, "newName": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New name."}},
            ["group", "newName"]),
    WRITE, lua=r'''
local cg = need_group(args.group)
for _, x in ipairs(need_project():GetColorGroupsList() or {}) do
  if x:GetName() == args.newName and args.newName ~= args.group then fail("A color group named '" .. args.newName .. "' exists.") end
end
if not cg:SetName(args.newName) then fail("Resolve refused the name.") end
return { ok = true, group = cg:GetName() }
''')

# 11. delete_color_group
_cmtool(
    "delete_color_group",
    "Delete a color group with its pre-clip and post-clip grades; its clips leave the group and keep their "
    "own grades. Irreversible except via Resolve's Undo. Requires confirm:true after the user agreed. "
    "Returns {ok, deleted, groups}.",
    _schema({"confirm": _CONFIRM, "group": _GROUP}, ["confirm", "group"]),
    DESTRUCTIVE, lua=r'''
local cg = need_group(args.group)
local p = need_project()
if not p:DeleteColorGroup(cg) then fail("Resolve could not delete color group '" .. args.group .. "'.") end
local left = {}
for _, x in ipairs(p:GetColorGroupsList() or {}) do left[#left + 1] = x:GetName() end
return { ok = true, deleted = args.group, groups = left }
''')

# 12. apply_arri_cdl_lut
_ctool(
    "apply_arri_cdl_lut",
    "DaVinci Resolve Studio only. Apply the CDL and camera LUT recorded in the metadata of ARRI media to the "
    "grade of a timeline item (Color > Apply ARRI CDL and LUT). On an ARRI ALEXA 35 clip, Resolve put "
    "\"LUT: Camera LUT\" and a saturation tool on node 1. The free edition runs it but then renders with a "
    "Studio watermark, so the tool refuses there; Resolve also reports success on media that is not ARRI and "
    "changes nothing. Returns {ok, item, nodes} with each node's LUT and tools read back.",
    _item_schema(),
    WRITE, page="color", lua=r'''
require_studio()
local tl, it = need_item(args, true)
local g = need_graph(it)
if not g:ApplyArriCdlLut() then fail("Resolve could not apply the ARRI CDL and LUT to this item.") end
g = need_graph(it)
local nodes = {}
for i = 1, g:GetNumNodes() do
  local lut = g:GetLUT(i)
  nodes[#nodes + 1] = { node = i, lut = (lut ~= "" and lut) or nil, tools = g:GetToolsInNode(i) or {} }
end
return with_switch({ ok = true, timeline = tl:GetName(), item = it:GetName(), nodes = nodes })
''')
