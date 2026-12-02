"""More media pool tools: clip metadata and properties, clip name/color/flags, move, delete, relink, proxies,
metadata export. Every write tool opens the Media page and leaves it open (see editing._tool)."""

from . import WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _CONFIRM, _CLIP_COLORS, _FLAG_COLORS, _schema, _tool

_FOLDER = {"type": "string", "maxLength": 500,
           "description": "Slash path to a media pool folder, e.g. \"Master/B-roll\" (\"Master\" or \"/\" is the root)."}
_CLIP_NAME = {"type": "string", "maxLength": 500, "description": "Clip name (use id when names repeat)."}
_CLIP_ID = {"type": "string", "maxLength": 100, "description": "Clip unique id from list_media_pool (preferred)."}
_CLIP_REF = {"type": "object", "additionalProperties": False,
             "properties": {"name": _CLIP_NAME, "id": _CLIP_ID}}
_CLIPS = {"type": "array", "minItems": 1, "maxItems": 200, "items": _CLIP_REF,
          "description": "Clips, each by id (preferred) or name."}
_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}

# Lua helpers for this module. They run after editing._HELPERS.
_EXTRA = r'''
local function folder_path(f)
  local parts, guard = {}, 0
  local root = need_project():GetMediaPool():GetRootFolder()
  while f and guard < 100 do
    if f:GetUniqueId() == root:GetUniqueId() then break end
    table.insert(parts, 1, f:GetName())
    local ok, p = pcall(function() return f:GetParentFolder() end)
    f = ok and p or nil
    guard = guard + 1
  end
  return "Master" .. ((#parts > 0) and ("/" .. table.concat(parts, "/")) or "")
end
local function clip_row(c)
  local okP, parent = pcall(function() return c:GetParentFolder() end)
  return { name = c:GetName(), id = c:GetUniqueId(), folder = (okP and parent) and folder_path(parent) or nil,
           usage = tonumber(c:GetClipProperty("Usage")) or 0 }
end
local function need_clips(refs)
  local list, seen = {}, {}
  for _, ref in ipairs(refs or {}) do
    if (ref.id == nil or ref.id == "") and (ref.name == nil or ref.name == "") then fail("Each clip needs an id or a name.") end
    local c = find_clip(ref.name, ref.id)
    if not seen[c:GetUniqueId()] then seen[c:GetUniqueId()] = true; list[#list + 1] = c end
  end
  return list
end
local function need_folders(paths)
  local root = need_project():GetMediaPool():GetRootFolder()
  local list, seen = {}, {}
  for _, p in ipairs(paths or {}) do
    local f = find_folder(p)
    if f:GetUniqueId() == root:GetUniqueId() then fail("The root folder (Master) cannot be moved or deleted.") end
    if not seen[f:GetUniqueId()] then seen[f:GetUniqueId()] = true; list[#list + 1] = f end
  end
  return list
end
-- Media pool items that are timelines, by unique id -> timeline name. Deleting one deletes the timeline.
local function timeline_items()
  local p, out = need_project(), {}
  for i = 1, p:GetTimelineCount() or 0 do
    local t = p:GetTimelineByIndex(i)
    local ok, m = pcall(function() return t:GetMediaPoolItem() end)
    if ok and m then out[m:GetUniqueId()] = t:GetName() end
  end
  return out
end
-- Every clip under a folder, its subfolders included.
local function clips_under(f, out)
  out = out or {}
  for _, c in ipairs(f:GetClipList() or {}) do out[#out + 1] = c end
  for _, s in ipairs(f:GetSubFolderList() or {}) do clips_under(s, out) end
  return out
end
local function is_inside(f, ancestor)
  local guard = 0
  while f and guard < 100 do
    if f:GetUniqueId() == ancestor:GetUniqueId() then return true end
    local ok, p = pcall(function() return f:GetParentFolder() end)
    f = ok and p or nil
    guard = guard + 1
  end
  return false
end
local function same(a, b)
  if type(a) == "number" or type(b) == "number" then return tonumber(a) ~= nil and tonumber(a) == tonumber(b) end
  return tostring(a or "") == tostring(b or "")
end
'''


def _mtool(name, description, schema, annotations, lua, timeout=30, page="media"):
    _tool(name, description, schema, annotations, lua=lua, timeout=timeout, page=page, helpers=_EXTRA)


# 1. set_clip_metadata
_mtool(
    "set_clip_metadata",
    "Write metadata fields (Comments, Description, Keywords, Scene, Shot, Take and the other fields of "
    "Resolve's Metadata panel) and clip properties (for example PAR, Super Scale, Data Level) of one media "
    "pool clip. Values are strings, as Resolve stores them. Each key is written on its own and read back, "
    "because Resolve refuses a whole batch for one unknown key and its success flag for properties is not "
    "reliable; keys that did not take are listed in notApplied. Read the current values with "
    "get_clip_properties. Returns {ok, clip, applied, notApplied}.",
    _schema({"name": _CLIP_NAME, "id": _CLIP_ID,
             "metadata": {"type": "object", "description": "Metadata field -> new value (string)."},
             "properties": {"type": "object", "description": "Clip property -> new value (string)."}}),
    WRITE_IDEMPOTENT, lua=r'''
local function count(t) local n = 0 for _ in pairs(t or {}) do n = n + 1 end return n end
if count(args.metadata) + count(args.properties) == 0 then fail("Give at least one metadata field or property.") end
if count(args.metadata) + count(args.properties) > 100 then fail("Give at most 100 keys per call.") end
for _, t in ipairs({ args.metadata or {}, args.properties or {} }) do
  for k, v in pairs(t) do
    if type(v) ~= "string" then fail("The value of '" .. tostring(k) .. "' must be a string.") end
    if #v > 4000 then fail("The value of '" .. tostring(k) .. "' is over 4000 characters.") end
  end
end
local c = find_clip(args.name, args.id)
local applied, notApplied = { metadata = {}, properties = {} }, {}
local function sorted(t) local ks = {} for k in pairs(t or {}) do ks[#ks + 1] = k end table.sort(ks) return ks end
for _, k in ipairs(sorted(args.metadata)) do
  local one = {}
  one[k] = args.metadata[k]
  pcall(function() return c:SetMetadata(one) end)
  local ok, got = pcall(function() return c:GetMetadata(k) end)
  if ok and same(got, args.metadata[k]) then applied.metadata[k] = got else notApplied[#notApplied + 1] = "metadata." .. k end
end
for _, k in ipairs(sorted(args.properties)) do
  pcall(function() return c:SetClipProperty(k, args.properties[k]) end)
  local ok, got = pcall(function() return c:GetClipProperty(k) end)
  if ok and same(got, args.properties[k]) then applied.properties[k] = got else notApplied[#notApplied + 1] = "properties." .. k end
end
return { ok = #notApplied == 0, clip = clip_row(c), applied = applied, notApplied = notApplied }
''')

# 2. set_clip_attributes
_mtool(
    "set_clip_attributes",
    "Rename one media pool clip, set or clear its clip color, clear flags (one color or \"All\") and add "
    "flags. Clearing runs before adding. Timeline items made from the clip keep their own names. Returns "
    "{ok, clip, clipColor, flags}.",
    _schema({"name": _CLIP_NAME, "id": _CLIP_ID,
             "newName": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New clip name."},
             "clipColor": {"type": "string", "enum": ["None"] + _CLIP_COLORS,
                           "description": "Clip color, or \"None\" to clear it."},
             "clearFlags": {"type": "string", "enum": ["All"] + _FLAG_COLORS,
                            "description": "Remove flags of this color, or \"All\"."},
             "addFlags": {"type": "array", "maxItems": 16, "items": {"type": "string", "enum": _FLAG_COLORS},
                          "description": "Flag colors to add."}}),
    WRITE, lua=r'''
if args.newName == nil and args.clipColor == nil and args.clearFlags == nil and (args.addFlags == nil or #args.addFlags == 0) then
  fail("Give at least one of newName, clipColor, clearFlags or addFlags.")
end
local c = find_clip(args.name, args.id)
if args.newName ~= nil then
  c:SetName(args.newName)
  if c:GetName() ~= args.newName then fail("Resolve refused the name '" .. args.newName .. "'.") end
end
if args.clipColor ~= nil then
  if args.clipColor == "None" then c:ClearClipColor() else c:SetClipColor(args.clipColor) end
  local now = c:GetClipColor() or ""
  if (args.clipColor == "None" and now ~= "") or (args.clipColor ~= "None" and now ~= args.clipColor) then
    fail("Resolve could not set clip color " .. args.clipColor .. ".")
  end
end
if args.clearFlags ~= nil then c:ClearFlags(args.clearFlags) end
for _, f in ipairs(args.addFlags or {}) do
  if not c:AddFlag(f) then fail("Resolve could not add flag " .. f .. ".") end
end
local color = c:GetClipColor()
return { ok = true, clip = clip_row(c), clipColor = (color ~= nil and color ~= "") and color or nil, flags = c:GetFlagList() or {} }
''')

# 3. move_media_pool_items
_mtool(
    "move_media_pool_items",
    "Move media pool clips and/or folders into another folder. Clips keep their place in timelines. A "
    "folder cannot move into itself or one of its subfolders, and the root folder cannot move. Returns {ok, "
    "to, clips:[{name, id, folder}], folders:[path]}.",
    _schema({"clips": dict(_CLIPS, description="Clips to move, each by id (preferred) or name."),
             "folders": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "string", "maxLength": 500},
                         "description": "Slash paths of folders to move."},
             "to": dict(_FOLDER, description="Destination folder slash path.")}, ["to"]),
    WRITE, lua=r'''
if (args.clips == nil or #args.clips == 0) and (args.folders == nil or #args.folders == 0) then
  fail("Give clips and/or folders to move.")
end
local mp = need_project():GetMediaPool()
local dest = find_folder(args.to)
local clips = need_clips(args.clips)
local folders = need_folders(args.folders)
for _, f in ipairs(folders) do
  if is_inside(dest, f) then fail("Folder '" .. folder_path(f) .. "' cannot move into itself or one of its subfolders.") end
end
if #clips > 0 and not mp:MoveClips(clips, dest) then fail("Resolve could not move the clips.") end
if #folders > 0 and not mp:MoveFolders(folders, dest) then fail("Resolve could not move the folders.") end
local outC, outF = {}, {}
for _, c in ipairs(clips) do outC[#outC + 1] = clip_row(c) end
for _, f in ipairs(folders) do outF[#outF + 1] = folder_path(f) end
return { ok = true, to = folder_path(dest), clips = outC, folders = outF }
''')

# 4. delete_media_pool_clips
_mtool(
    "delete_media_pool_clips",
    "Delete clips from the media pool (the files on disk stay). A clip used in a timeline is refused unless "
    "allowInUse is true: Resolve then keeps the timeline items but cuts them off from their source clip. "
    "Timelines are media pool items too, and deleting one deletes the timeline; that needs allowTimelines. "
    "Irreversible except via Resolve's Undo. Requires confirm:true after the user agreed. Returns {ok, "
    "deleted:[{name, id, folder, usage}], timelines:[name]}.",
    _schema({"confirm": _CONFIRM, "clips": dict(_CLIPS, description="Clips to delete, each by id (preferred) or name."),
             "allowInUse": {"type": "boolean", "description": "Also delete clips used in timelines (default false)."},
             "allowTimelines": {"type": "boolean", "description": "Also delete timelines given in clips (default false)."}},
            ["confirm", "clips"]),
    DESTRUCTIVE, lua=r'''
local clips = need_clips(args.clips)
local tls = timeline_items()
local rows, used, timelines = {}, {}, {}
for _, c in ipairs(clips) do
  local row = clip_row(c)
  rows[#rows + 1] = row
  if tls[c:GetUniqueId()] then timelines[#timelines + 1] = tls[c:GetUniqueId()]
  elseif row.usage > 0 then used[#used + 1] = row.name .. " (" .. row.usage .. " use(s))" end
end
if #timelines > 0 and not args.allowTimelines then
  fail("These are timelines, and deleting them deletes the timelines: " .. table.concat(timelines, ", ") ..
       ". Pass allowTimelines:true (after the user agreed) to delete them.")
end
if #used > 0 and not args.allowInUse then
  fail("In use in timelines: " .. table.concat(used, ", ") .. ". Pass allowInUse:true (after the user agreed) to delete them anyway.")
end
if not need_project():GetMediaPool():DeleteClips(clips) then fail("Resolve could not delete the clips.") end
return { ok = true, deleted = rows, timelines = timelines }
''')

# 5. delete_media_pool_folders
_mtool(
    "delete_media_pool_folders",
    "Delete media pool folders with everything in them (the files on disk stay). A folder that holds clips "
    "or subfolders is refused unless allowNonEmpty is true, and one with clips used in timelines also needs "
    "allowInUse. A folder that holds a timeline also needs allowTimelines, because Resolve deletes the "
    "timeline with the folder. The root folder cannot be deleted. Irreversible except via Resolve's Undo. "
    "Requires confirm:true after the user agreed. Returns {ok, deleted:[{folder, clips, inUse, timelines}]}.",
    _schema({"confirm": _CONFIRM,
             "folders": {"type": "array", "minItems": 1, "maxItems": 50, "items": {"type": "string", "maxLength": 500},
                         "description": "Slash paths of the folders to delete."},
             "allowNonEmpty": {"type": "boolean", "description": "Also delete folders that hold clips or subfolders (default false)."},
             "allowInUse": {"type": "boolean", "description": "Also delete folders whose clips are used in timelines (default false)."},
             "allowTimelines": {"type": "boolean", "description": "Also delete folders that hold timelines, and those timelines (default false)."}},
            ["confirm", "folders"]),
    DESTRUCTIVE, lua=r'''
local folders = need_folders(args.folders)
local tls = timeline_items()
local rows = {}
for _, f in ipairs(folders) do
  local clips = clips_under(f)
  local inUse, timelines = 0, {}
  for _, c in ipairs(clips) do
    if tls[c:GetUniqueId()] then timelines[#timelines + 1] = tls[c:GetUniqueId()]
    elseif (tonumber(c:GetClipProperty("Usage")) or 0) > 0 then inUse = inUse + 1 end
  end
  local subs = #(f:GetSubFolderList() or {})
  local path = folder_path(f)
  if (#clips > 0 or subs > 0) and not args.allowNonEmpty then
    fail("Folder '" .. path .. "' holds " .. #clips .. " clip(s) and " .. subs .. " subfolder(s); pass allowNonEmpty:true " ..
         "(after the user agreed) to delete it with them.")
  end
  if inUse > 0 and not args.allowInUse then
    fail("Folder '" .. path .. "' holds " .. inUse .. " clip(s) used in timelines; pass allowInUse:true (after the user " ..
         "agreed) to delete them anyway.")
  end
  if #timelines > 0 and not args.allowTimelines then
    fail("Folder '" .. path .. "' holds timelines, and Resolve deletes them with the folder: " .. table.concat(timelines, ", ") ..
         ". Pass allowTimelines:true (after the user agreed) to delete them too.")
  end
  rows[#rows + 1] = { folder = path, clips = #clips, inUse = inUse, timelines = timelines }
end
for i, f in ipairs(folders) do
  for j, g in ipairs(folders) do
    if i ~= j and is_inside(f, g) then fail("Give either '" .. folder_path(g) .. "' or a folder inside it, not both.") end
  end
end
if not need_project():GetMediaPool():DeleteFolders(folders) then fail("Resolve could not delete the folders.") end
return { ok = true, deleted = rows }
''')

# 6. relink_clips
_mtool(
    "relink_clips",
    "Reconnect media pool clips to their files in a folder on disk, for example after the media moved. "
    "Resolve looks for files with the same names in the folder and its subfolders. Returns {ok, clips:[{name, "
    "id, before:{path, status}, after:{path, status}}]}; check after.status and after.path, because Resolve "
    "reports success even when it found nothing.",
    _schema({"clips": dict(_CLIPS, description="Clips to relink, each by id (preferred) or name."),
             "folderPath": dict(_ABS, description="Absolute path of the folder to search.")}, ["clips", "folderPath"]),
    WRITE, timeout=120, lua=r'''
if not is_abs(args.folderPath) then fail("folderPath must be absolute.") end
if not bmd.direxists(args.folderPath) then fail("Folder does not exist: " .. args.folderPath .. ".") end
local clips = need_clips(args.clips)
local function state(c) return { path = c:GetClipProperty("File Path"), status = c:GetClipProperty("Online Status") } end
local before = {}
for i, c in ipairs(clips) do before[i] = state(c) end
if not need_project():GetMediaPool():RelinkClips(clips, args.folderPath) then fail("Resolve could not relink the clips.") end
local out = {}
for i, c in ipairs(clips) do out[i] = { name = c:GetName(), id = c:GetUniqueId(), before = before[i], after = state(c) } end
return { ok = true, clips = out }
''')

# 7. set_clip_proxy
_mtool(
    "set_clip_proxy",
    "Link a proxy file (a lighter copy for smooth editing) to one media pool clip, or unlink its proxy with "
    "proxyPath \"\". The proxy must have the same length as the clip. Returns {ok, clip, proxy, proxyPath}.",
    _schema({"name": _CLIP_NAME, "id": _CLIP_ID,
             "proxyPath": {"type": "string", "maxLength": 1000,
                           "description": "Absolute path of the proxy file, or \"\" to unlink the proxy."}},
            ["proxyPath"]),
    WRITE_IDEMPOTENT, lua=r'''
local c = find_clip(args.name, args.id)
if args.proxyPath == "" then
  c:UnlinkProxyMedia()
else
  if not is_abs(args.proxyPath) then fail("proxyPath must be absolute.") end
  if not bmd.fileexists(args.proxyPath) then fail("File not found: " .. args.proxyPath .. ".") end
  if not c:LinkProxyMedia(args.proxyPath) then fail("Resolve refused the proxy (check that it matches the clip's length).") end
end
local p = c:GetClipProperty("Proxy Media Path") or ""
if args.proxyPath == "" and p ~= "" then fail("Resolve did not unlink the proxy.") end
if args.proxyPath ~= "" and p == "" then fail("Resolve reported success but no proxy is linked.") end
return { ok = true, clip = clip_row(c), proxy = c:GetClipProperty("Proxy"), proxyPath = (p ~= "" and p) or nil }
''')

# 8. export_clip_metadata
_mtool(
    "export_clip_metadata",
    "Write the metadata of media pool clips (default: every clip in the pool) to a CSV file, the same file "
    "as Resolve's File > Export Metadata From. Resolve writes it in UTF-16. The folder must exist and the "
    "file must not. Returns {ok, path, clips}.",
    _schema({"path": dict(_ABS, description="Absolute output path ending in .csv."),
             "clips": dict(_CLIPS, description="Clips to export, each by id (preferred) or name (default: all).")},
            ["path"]),
    WRITE, timeout=120, page=None, lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
if not args.path:lower():match("%.csv$") then fail("Use a .csv file name.") end
local parent = args.path:match("^(.*)[/\\][^/\\]+$")
if parent and parent:match("^%a:$") then parent = parent .. "/" end
if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
if bmd.fileexists(args.path) then fail("File exists: " .. args.path .. "; choose another name.") end
local mp = need_project():GetMediaPool()
local clips, ok = nil, nil
if args.clips then
  clips = need_clips(args.clips)
  ok = mp:ExportMetadata(args.path, clips)
else
  ok = mp:ExportMetadata(args.path)
end
if not ok or not bmd.fileexists(args.path) then fail("Resolve could not export the metadata to " .. args.path .. ".") end
return { ok = true, path = args.path, clips = clips and #clips or "all" }
''')
