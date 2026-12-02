"""More interchange and project tools: project settings presets, media pool bins as .drb files, timelines from
.drt files, and the database in use.

Preset and database tools work on the project and do not switch pages. The bin import opens the Media page and
the DRT import the Edit page (see editing._tool); the bin export only writes a file and does not switch pages."""

import html
import os
import re
import zipfile

from . import READ_ONLY, WRITE, DESTRUCTIVE, TOOLS, ToolError
from .editing import _CONFIRM, _schema, _tool

_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}
_PRESET = {"type": "string", "minLength": 1, "maxLength": 200,
           "description": "Exact project settings preset name (see list_project_presets)."}
_FOLDER = {"type": "string", "maxLength": 500,
           "description": "Slash path to a media pool folder, e.g. \"Master/B-roll\" (\"Master\" or \"/\" is the root)."}

# Lua helpers for this module. They run after editing._HELPERS.
_EXTRA = r'''
local function parent_dir(path)
  local parent = path:match("^(.*)[/\\][^/\\]+$")
  if parent and parent:match("^%a:$") then parent = parent .. "/" end
  return parent
end
local function base_name(path) return path:match("([^/\\]+)$") or path end
local function stem(path) return (base_name(path):gsub("%.[^.]*$", "")) end
local function ext(path) return (base_name(path):match("%.([^.]+)$") or ""):lower() end
local function need_new_file(path, want_ext)
  if not is_abs(path) then fail("Path must be absolute: " .. tostring(path) .. ".") end
  if ext(path) ~= want_ext then fail("Use a ." .. want_ext .. " file name.") end
  local parent = parent_dir(path)
  if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
  if bmd.fileexists(path) or bmd.direxists(path) then fail("Already exists: " .. path .. "; choose another name.") end
end
local function need_file(path, want_ext)
  if not is_abs(path) then fail("Path must be absolute: " .. tostring(path) .. ".") end
  if ext(path) ~= want_ext then fail("Use a ." .. want_ext .. " file.") end
  if not bmd.fileexists(path) or bmd.direxists(path) then fail("File not found: " .. path .. ".") end
end
local BUILT_IN = { ["Current Project"] = true, ["System Config"] = true }
local function preset_rows()
  local out = {}
  for _, p in ipairs(need_project():GetProjectSettingsPresetList() or {}) do
    out[#out + 1] = { name = p.Name, width = p.Width, height = p.Height, builtIn = BUILT_IN[p.Name] or false }
  end
  return out
end
local function preset_exists(name)
  for _, p in ipairs(preset_rows()) do if p.name == name then return true end end
  return false
end
local function need_preset(name)
  if not preset_exists(name) then fail("No project settings preset named '" .. name .. "' (see list_project_presets).") end
end
local function need_user_preset(name)
  if BUILT_IN[name] then fail("'" .. name .. "' is built into Resolve and cannot be changed or deleted.") end
  need_preset(name)
end
local function timeline_names()
  local p, out = need_project(), {}
  for i = 1, p:GetTimelineCount() or 0 do out[p:GetTimelineByIndex(i):GetName()] = true end
  return out
end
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
'''


def _xtool(name, description, schema, annotations, lua, timeout=30, page=None):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_EXTRA)


# 1. list_project_presets
_xtool(
    "list_project_presets",
    "List the project settings presets (File > Project Settings > Presets) with their timeline resolution. "
    "\"Current Project\" and \"System Config\" are built into Resolve (builtIn true). Presets belong to the "
    "user, not to the project. Returns {presets:[{name, width, height, builtIn}]}.",
    _schema({}), READ_ONLY, lua=r'''
return { presets = preset_rows() }
''')

# 2. apply_project_preset
_xtool(
    "apply_project_preset",
    "Load a project settings preset into the open project. This replaces the project's settings (timeline "
    "resolution, color science, and every other setting the preset holds) at once, and Resolve has no Undo for "
    "it. Requires confirm:true after the user agreed. Returns {ok, preset, width, height} with the project's "
    "timeline resolution read back.",
    _schema({"confirm": _CONFIRM, "name": _PRESET}, ["confirm", "name"]),
    DESTRUCTIVE, lua=r'''
need_preset(args.name)
local p = need_project()
if not p:SetProjectSettingsPreset(args.name) then fail("Resolve could not apply preset '" .. args.name .. "'.") end
return { ok = true, preset = args.name, width = tonumber(p:GetSetting("timelineResolutionWidth")),
         height = tonumber(p:GetSetting("timelineResolutionHeight")) }
''')

# 3. save_project_preset
_xtool(
    "save_project_preset",
    "Save the open project's settings as a project settings preset. A new name makes a new preset; to "
    "overwrite a preset that exists, pass replace:true. The built-in presets cannot be overwritten. Returns "
    "{ok, preset, replaced, presets}.",
    _schema({"name": dict(_PRESET, description="Preset name."),
             "replace": {"type": "boolean", "description": "Overwrite the preset with this name if it exists (default false)."}},
            ["name"]),
    WRITE, lua=r'''
local p = need_project()
local replaced = false
if preset_exists(args.name) then
  if not args.replace then fail("A preset named '" .. args.name .. "' exists; pass replace:true to overwrite it.") end
  need_user_preset(args.name)
  if not p:UpdateProjectSettingsPreset(args.name) then fail("Resolve could not update preset '" .. args.name .. "'.") end
  replaced = true
elseif not p:SaveCurrentProjectSettingsAsNewPreset(args.name) then
  fail("Resolve could not save preset '" .. args.name .. "'.")
end
return { ok = true, preset = args.name, replaced = replaced, presets = preset_rows() }
''')

# 4. delete_project_preset
_xtool(
    "delete_project_preset",
    "Delete a project settings preset. Projects that used it keep their settings. The built-in presets cannot "
    "be deleted. Irreversible. Requires confirm:true after the user agreed. Returns {ok, deleted, presets}.",
    _schema({"confirm": _CONFIRM, "name": _PRESET}, ["confirm", "name"]),
    DESTRUCTIVE, lua=r'''
need_user_preset(args.name)
if not need_project():DeleteProjectSettingsPreset(args.name) then fail("Resolve could not delete preset '" .. args.name .. "'.") end
return { ok = true, deleted = args.name, presets = preset_rows() }
''')

# 5. export_project_preset
_xtool(
    "export_project_preset",
    "Export a project settings preset to an .xml file. The file must not exist yet (Resolve would replace it). "
    "Returns {ok, preset, path}.",
    _schema({"name": _PRESET, "path": dict(_ABS, description="Absolute path of the new .xml file.")}, ["name", "path"]),
    WRITE, lua=r'''
need_preset(args.name)
need_new_file(args.path, "xml")
if not need_project():ExportProjectSettingsPreset(args.name, args.path) then
  fail("Resolve could not export preset '" .. args.name .. "'.")
end
return { ok = true, preset = args.name, path = args.path }
''')

# 6. import_project_preset
_xtool(
    "import_project_preset",
    "Import a project settings preset from an .xml file (as written by export_project_preset). The preset is "
    "named name, or after the file name when name is left out; that name must be free. Returns {ok, preset, "
    "presets}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .xml preset file."),
             "name": dict(_PRESET, description="Name for the imported preset (default: the file name).")}, ["path"]),
    WRITE, lua=r'''
need_file(args.path, "xml")
local name = (args.name ~= nil and args.name ~= "") and args.name or stem(args.path)
if preset_exists(name) then fail("A preset named '" .. name .. "' exists; give another name.") end
if not need_project():ImportProjectSettingsPreset(args.path, name) then
  fail("Resolve could not import " .. args.path .. " (is it a project settings preset?).")
end
return { ok = true, preset = name, presets = preset_rows() }
''')

# 7. export_media_pool_folder
_xtool(
    "export_media_pool_folder",
    "Export a media pool folder (bin) with its clips, subfolders and timelines to a .drb file, like File > "
    "Export > Bin. The file must not exist yet (Resolve would replace it). Clips are references to the media "
    "files, which are not copied. Resolve 21.2 exports the media pool's current folder whatever folder it is "
    "called on, so the tool makes the folder current for the export and then restores the previous one. "
    "Returns {ok, folder, path}.",
    _schema({"folder": dict(_FOLDER, description="Slash path of the folder to export, e.g. \"Master/B-roll\"."),
             "path": dict(_ABS, description="Absolute path of the new .drb file.")}, ["folder", "path"]),
    WRITE, lua=r'''
local f = find_folder(args.folder)
need_new_file(args.path, "drb")
local mp = need_project():GetMediaPool()
local prev = mp:GetCurrentFolder()
if not mp:SetCurrentFolder(f) then fail("Resolve could not select folder '" .. folder_path(f) .. "'.") end
local ok = f:Export(args.path)
if prev then mp:SetCurrentFolder(prev) end
if not ok then fail("Resolve could not export folder '" .. folder_path(f) .. "'.") end
return { ok = true, folder = folder_path(f), path = args.path }
''')

# 8. import_media_pool_folder
_xtool(
    "import_media_pool_folder",
    "Import the folders of a .drb file (from export_media_pool_folder or File > Export > Bin) into a media pool "
    "folder (default: the root). Resolve adds them even when a folder of the same name exists, and adds their "
    "clips again on every import. Clips and timelines at the top level of an exported root folder did not "
    "come back in the tests, only its subfolders. Timelines in the file keep their names, which must be free. "
    "Returns {ok, into, added:[folder path], timelines:[name]}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .drb file."),
             "into": dict(_FOLDER, description="Folder that receives the imported folders (default: the root)."),
             "sourceClipsPath": dict(_ABS, description="Absolute folder to search for media Resolve cannot find.")},
            ["path"]),
    WRITE, timeout=180, page="media", lua=r'''
need_file(args.path, "drb")
local taken = timeline_names()
for _, n in ipairs(args._timelines or {}) do
  if taken[n] then fail("The file holds a timeline named '" .. n .. "', and that name is in use; rename the timeline first.") end
end
if args.sourceClipsPath and (not is_abs(args.sourceClipsPath) or not bmd.direxists(args.sourceClipsPath)) then
  fail("Folder does not exist: " .. args.sourceClipsPath .. ".")
end
local mp = need_project():GetMediaPool()
local dest = find_folder(args.into)
local before = {}
for _, s in ipairs(dest:GetSubFolderList() or {}) do before[s:GetUniqueId()] = true end
local prev = mp:GetCurrentFolder()
mp:SetCurrentFolder(dest)
local ok = mp:ImportFolderFromFile(args.path, args.sourceClipsPath)
if prev then mp:SetCurrentFolder(prev) end
if not ok then fail("Resolve could not import " .. args.path .. ".") end
local added = {}
for _, s in ipairs(dest:GetSubFolderList() or {}) do
  if not before[s:GetUniqueId()] then added[#added + 1] = folder_path(s) end
end
local now = timeline_names()
local tls = {}
for _, n in ipairs(args._timelines or {}) do if now[n] then tls[#tls + 1] = n end end
return { ok = true, into = folder_path(dest), added = added, timelines = tls }
''')

# 9. import_drt_timeline
_xtool(
    "import_drt_timeline",
    "Create a timeline from a DaVinci Resolve timeline file (.drt, from export_timeline or File > Export > "
    "Timeline). Resolve names the new timeline after the file, not after the timeline inside it, so the file "
    "name (without .drt) must not be a timeline name in use: an import under a taken name crashed Resolve "
    "21.2 in earlier tests. The timeline links to clips already in the media pool. Returns {ok, timeline:{name, "
    "videoTracks, audioTracks, items}, current}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .drt file.")}, ["path"]),
    WRITE, timeout=180, page="edit", lua=r'''
need_file(args.path, "drt")
local name = stem(args.path)
if timeline_names()[name] then
  fail("A timeline named '" .. name .. "' exists, and Resolve names the import after the file; rename the file or the timeline.")
end
local tl = need_project():GetMediaPool():ImportTimelineFromFile(args.path)
if not tl then fail("Resolve could not import " .. args.path .. ".") end
local items = 0
for _, kind in ipairs({ "video", "audio", "subtitle" }) do
  for i = 1, tl:GetTrackCount(kind) or 0 do items = items + #(tl:GetItemListInTrack(kind, i) or {}) end
end
local cur = need_project():GetCurrentTimeline()
return { ok = true, timeline = { name = tl:GetName(), videoTracks = tl:GetTrackCount("video"),
         audioTracks = tl:GetTrackCount("audio"), items = items }, current = cur and cur:GetName() or nil }
''')

# 10. get_database_info
_xtool(
    "get_database_info",
    "Report the database in use and every database added to Resolve (type Disk or PostgreSQL, name, and IP "
    "address for PostgreSQL). Switching databases is not offered: it closes the open project. Returns "
    "{current:{type, name, ip}, databases:[{type, name, ip}]}.",
    _schema({}), READ_ONLY, lua=r'''
local pmgr = resolve:GetProjectManager()
local function row(d) return d and { type = d.DbType, name = d.DbName, ip = d.IpAddress } or nil end
local list = {}
for _, d in ipairs(pmgr:GetDatabaseList() or {}) do list[#list + 1] = row(d) end
return { current = row(pmgr:GetCurrentDatabase()), databases = list }
''')


# The .drb import needs the names of the timelines in the file before Resolve sees it. A .drb is a zip; each
# media pool folder is a MpFolder.xml in it. A timeline is an Sm2MpTimelineClip element (its media pool item)
# holding an Sm2Timeline element; the first Name child of each is the item's and the timeline's name, which
# can differ. Both are collected.
_TIMELINE_RE = re.compile(r"<(?:Sm2MpTimelineClip|Sm2Timeline)\b[^>]*>.*?<Name>([^<]*)</Name>", re.S)


def drb_timeline_names(path):
    """Timeline names in a .drb file, or [] when the file is missing (the Lua reports that)."""
    if not os.path.isfile(path):
        return []
    try:
        with zipfile.ZipFile(path) as z:
            names = []
            for entry in z.namelist():
                if entry.endswith("MpFolder.xml"):
                    text = z.read(entry).decode("utf-8", "replace")
                    names.extend(html.unescape(n) for n in _TIMELINE_RE.findall(text))
            return sorted(set(names))
    except zipfile.BadZipFile:
        raise ToolError("%s is not a .drb file (Resolve bins are zip files)." % path)


def _with_drb_names(spec):
    lua_handler = spec.handler

    def handler(client, args):
        args = dict(args or {})
        args["_timelines"] = drb_timeline_names(args.get("path", ""))
        return lua_handler(client, args)

    spec.handler = handler


_with_drb_names(TOOLS["import_media_pool_folder"])
