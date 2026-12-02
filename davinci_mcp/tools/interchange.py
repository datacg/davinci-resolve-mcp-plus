"""Interchange and project tools: import timelines from AAF, EDL, XML, FCPXML and OTIO; create, delete, export,
import, archive and restore projects; project-manager folders; save, delete, export and import render presets.

Timeline imports open the Edit page and render preset writes open the Deliver page (see editing._tool). Project
tools work in the project manager and do not switch pages."""

from . import WRITE, WRITE_IDEMPOTENT, DESTRUCTIVE
from .editing import _CONFIRM, _TIMELINE, _schema, _tool

_ABS = {"type": "string", "minLength": 1, "maxLength": 1000}
_PROJECT = {"type": "string", "minLength": 1, "maxLength": 200, "description": "Exact project name."}
_PRESET = {"type": "string", "minLength": 1, "maxLength": 200, "description": "Exact render preset name."}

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
  if want_ext and ext(path) ~= want_ext then fail("Use a ." .. want_ext .. " file name.") end
  local parent = parent_dir(path)
  if not parent or not bmd.direxists(parent) then fail("Folder does not exist: " .. tostring(parent) .. ".") end
  if bmd.fileexists(path) or bmd.direxists(path) then fail("Already exists: " .. path .. "; choose another name.") end
end
local function need_file(path)
  if not is_abs(path) then fail("Path must be absolute: " .. tostring(path) .. ".") end
  if not bmd.fileexists(path) or bmd.direxists(path) then fail("File not found: " .. path .. ".") end
end
local function pm() return resolve:GetProjectManager() end
local function has(list, name)
  for _, n in ipairs(list or {}) do if n == name then return true end end
  return false
end
local function projects() return pm():GetProjectListInCurrentFolder() or {} end
local function need_project_name(name)
  if not has(projects(), name) then
    fail("No project named '" .. name .. "' in the current project-manager folder (see list_projects).")
  end
end
local function free_project_name(name)
  if has(projects(), name) then fail("A project named '" .. name .. "' already exists in this folder; choose another name.") end
end
local function open_name()
  local p = pm():GetCurrentProject()
  return p and p:GetName() or nil
end
local function folder_state()
  return { folder = pm():GetCurrentFolder(), projects = projects(), folders = pm():GetFolderListInCurrentFolder() or {} }
end
local function presets() return need_project():GetRenderPresetList() or {} end
local function timeline_names()
  local p, out = need_project(), {}
  for i = 1, p:GetTimelineCount() or 0 do out[#out + 1] = p:GetTimelineByIndex(i):GetName() end
  return out
end
local function timeline_row(tl)
  local items = 0
  for _, kind in ipairs({ "video", "audio", "subtitle" }) do
    for i = 1, tl:GetTrackCount(kind) or 0 do items = items + #(tl:GetItemListInTrack(kind, i) or {}) end
  end
  return { name = tl:GetName(), videoTracks = tl:GetTrackCount("video"), audioTracks = tl:GetTrackCount("audio"),
           items = items, start = tl:GetStartFrame(), ["end"] = tl:GetEndFrame() }
end
'''


def _itool(name, description, schema, annotations, lua, timeout=30, page=None):
    _tool(name, description, schema, annotations, lua, timeout=timeout, page=page, helpers=_EXTRA)


# 1. import_timeline_file
_itool(
    "import_timeline_file",
    "Create a timeline from an AAF, EDL, XML (Final Cut Pro 7 / Premiere), FCPXML or OTIO file. The file "
    "must exist and timelineName must be free: in Resolve 21.2 an import under a name that is already taken "
    "left Resolve in a broken state that crashed it on the next import. By default Resolve also imports the "
    "source clips into the media pool's current folder, even clips that are already in the media pool, which "
    "makes second copies; with importSourceClips false it links the timeline to clips already in the media "
    "pool folders given in sourceClipsFolders. An FCPXML 1.10 export is a folder named *.fcpxml with "
    "Info.fcpxml inside; either path works. Titles and generators do not travel in AAF. Returns {ok, timeline:{name, videoTracks, "
    "audioTracks, items, start, end}, current}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .aaf, .edl, .xml, .fcpxml or .otio file."),
             "timelineName": {"type": "string", "minLength": 1, "maxLength": 200,
                              "description": "Name of the new timeline; must not be in use."},
             "importSourceClips": {"type": "boolean",
                                   "description": "Import the source clips into the media pool (default true)."},
             "sourceClipsPath": dict(_ABS, description="Absolute folder to search for source media Resolve cannot find."),
             "sourceClipsFolders": {"type": "array", "minItems": 1, "maxItems": 50,
                                    "items": {"type": "string", "maxLength": 500},
                                    "description": "Media pool folder slash paths to search for the clips when "
                                                   "importSourceClips is false."}},
            ["path", "timelineName"]),
    WRITE, timeout=180, page="edit", lua=r'''
local path = args.path
if is_abs(path) and bmd.direxists(path) and ext(path) == "fcpxml" then
  local sep = path:match("[/\\]$") and "" or "/"
  path = path .. sep .. "Info.fcpxml"
end
need_file(path)
local e = ext(path)
if not has({ "aaf", "edl", "xml", "fcpxml", "otio" }, e) then
  fail("Use an .aaf, .edl, .xml, .fcpxml or .otio file (for .drt use import_drt_timeline; ADL is not offered).")
end
if has(timeline_names(), args.timelineName) then
  fail("A timeline named '" .. args.timelineName .. "' already exists; choose another name.")
end
local opts = { timelineName = args.timelineName }
if args.importSourceClips ~= nil then opts.importSourceClips = args.importSourceClips end
if args.sourceClipsPath then
  if not is_abs(args.sourceClipsPath) or not bmd.direxists(args.sourceClipsPath) then
    fail("Folder does not exist: " .. args.sourceClipsPath .. ".")
  end
  opts.sourceClipsPath = args.sourceClipsPath
end
if args.sourceClipsFolders then
  if args.importSourceClips ~= false then fail("sourceClipsFolders needs importSourceClips:false.") end
  local fs = {}
  for _, path in ipairs(args.sourceClipsFolders) do fs[#fs + 1] = find_folder(path) end
  opts.sourceClipsFolders = fs
end
local tl = need_project():GetMediaPool():ImportTimelineFromFile(path, opts)
if not tl then fail("Resolve could not import " .. path .. ".") end
local cur = need_project():GetCurrentTimeline()
return { ok = true, timeline = timeline_row(tl), current = cur and cur:GetName() or nil }
''')

# 2. import_aaf_into_timeline
_itool(
    "import_aaf_into_timeline",
    "Add the items of an AAF file to an existing timeline (default: current). Options follow Resolve's AAF "
    "import dialog. Returns {ok, timeline, before, after} with the timeline's track and item counts.",
    _schema({"path": dict(_ABS, description="Absolute path of the .aaf file."),
             "timeline": _TIMELINE,
             "importSourceClips": {"type": "boolean",
                                   "description": "Import the source clips into the media pool (default true)."},
             "ignoreFileExtensionsWhenMatching": {"type": "boolean", "description": "Default false."},
             "linkToSourceCameraFiles": {"type": "boolean", "description": "Default false."},
             "useSizingInfo": {"type": "boolean", "description": "Default false."},
             "importMultiChannelAudioTracksAsLinkedGroups": {"type": "boolean", "description": "Default false."},
             "insertAdditionalTracks": {"type": "boolean", "description": "Add tracks for the AAF items (default true)."}},
            ["path"]),
    WRITE, timeout=180, page="edit", lua=r'''
need_file(args.path)
if ext(args.path) ~= "aaf" then fail("Use an .aaf file.") end
local tl = need_active_timeline(args.timeline)
local opts = {}
if args.importSourceClips ~= nil then opts.autoImportSourceClipsIntoMediaPool = args.importSourceClips end
for _, k in ipairs({ "ignoreFileExtensionsWhenMatching", "linkToSourceCameraFiles", "useSizingInfo",
                     "importMultiChannelAudioTracksAsLinkedGroups", "insertAdditionalTracks" }) do
  if args[k] ~= nil then opts[k] = args[k] end
end
local before = timeline_row(tl)
if not tl:ImportIntoTimeline(args.path, opts) then fail("Resolve could not import " .. args.path .. " into the timeline.") end
return with_switch({ ok = true, timeline = tl:GetName(), before = before, after = timeline_row(tl) })
''')

# 3. create_project
_itool(
    "create_project",
    "Create a project in the current project-manager folder and open it. The open project is saved first. "
    "Returns {ok, project, previous, folder}.",
    _schema({"name": dict(_PROJECT, description="Name of the new project; must not be in use in this folder."),
             "mediaLocationPath": dict(_ABS, description="Optional absolute folder for the project's media.")},
            ["name"]),
    WRITE, timeout=120, lua=r'''
free_project_name(args.name)
if args.mediaLocationPath and (not is_abs(args.mediaLocationPath) or not bmd.direxists(args.mediaLocationPath)) then
  fail("Folder does not exist: " .. args.mediaLocationPath .. ".")
end
local previous = open_name()
if previous then pm():SaveProject() end
local p
if args.mediaLocationPath then p = pm():CreateProject(args.name, args.mediaLocationPath) else p = pm():CreateProject(args.name) end
if not p then fail("Resolve could not create project '" .. args.name .. "'.") end
return { ok = true, project = p:GetName(), previous = previous, folder = pm():GetCurrentFolder() }
''')

# 4. delete_project
_itool(
    "delete_project",
    "Delete a project from the current project-manager folder, with its timelines and media pool (the media "
    "files on disk stay). The open project cannot be deleted. Irreversible: export or archive the project "
    "first to keep a copy. Requires confirm:true after the user agreed. Returns {ok, deleted, projects}.",
    _schema({"confirm": _CONFIRM, "name": _PROJECT}, ["confirm", "name"]),
    DESTRUCTIVE, timeout=120, lua=r'''
if args.name == open_name() then fail("'" .. args.name .. "' is open; open another project first.") end
need_project_name(args.name)
if not pm():DeleteProject(args.name) then fail("Resolve could not delete project '" .. args.name .. "'.") end
return { ok = true, deleted = args.name, projects = projects() }
''')

# 5. export_project
_itool(
    "export_project",
    "Export a project of the current project-manager folder (default: the open one, saved first) to a .drp "
    "file. Resolve replaces an existing file without asking, so the tool refuses one. Returns {ok, project, "
    "path}.",
    _schema({"path": dict(_ABS, description="Absolute output path ending in .drp."),
             "name": dict(_PROJECT, description="Project to export (default: the open project)."),
             "withStillsAndLUTs": {"type": "boolean", "description": "Include gallery stills and LUTs (default true)."}},
            ["path"]),
    WRITE, timeout=300, lua=r'''
need_new_file(args.path, "drp")
local name = args.name or open_name()
if not name then fail("No project is open; give name.") end
need_project_name(name)
if name == open_name() then pm():SaveProject() end
local with = args.withStillsAndLUTs ~= false
if not pm():ExportProject(name, args.path, with) or not bmd.fileexists(args.path) then
  fail("Resolve could not export project '" .. name .. "' to " .. args.path .. ".")
end
return { ok = true, project = name, path = args.path }
''')

# 6. import_project
_itool(
    "import_project",
    "Import a .drp project file into the current project-manager folder without opening it. The name "
    "defaults to the file name and must not be in use. Returns {ok, project, projects}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .drp file."),
             "name": dict(_PROJECT, description="Name for the imported project (default: the file name).")},
            ["path"]),
    WRITE, timeout=300, lua=r'''
need_file(args.path)
if ext(args.path) ~= "drp" then fail("Use a .drp file.") end
local name = args.name or stem(args.path)
free_project_name(name)
if not pm():ImportProject(args.path, name) then fail("Resolve could not import " .. args.path .. ".") end
return { ok = true, project = name, projects = projects() }
''')

# 7. archive_project
_itool(
    "archive_project",
    "Archive a project of the current project-manager folder (default: the open one, saved first) to a .dra "
    "folder with copies of its source media, like File > Media Management > Archive. Resolve 21.2 fails "
    "every archive made without the source media, so the media is always included; this can take long and "
    "use a lot of disk. Resolve adds to an existing archive without asking, so the tool refuses one. "
    "Returns {ok, project, path}.",
    _schema({"path": dict(_ABS, description="Absolute path of the new .dra archive folder."),
             "name": dict(_PROJECT, description="Project to archive (default: the open project)."),
             "renderCache": {"type": "boolean", "description": "Include the render cache (default false)."},
             "proxyMedia": {"type": "boolean", "description": "Include proxy media (default false)."}},
            ["path"]),
    WRITE, timeout=1800, lua=r'''
need_new_file(args.path, "dra")
local name = args.name or open_name()
if not name then fail("No project is open; give name.") end
need_project_name(name)
if name == open_name() then pm():SaveProject() end
if not pm():ArchiveProject(name, args.path, true, args.renderCache == true, args.proxyMedia == true)
   or not bmd.direxists(args.path) then
  fail("Resolve could not archive project '" .. name .. "' to " .. args.path .. ".")
end
return { ok = true, project = name, path = args.path }
''')

# 8. restore_project
_itool(
    "restore_project",
    "Restore a project from a .dra archive folder into the current project-manager folder without opening "
    "it. The name defaults to the archive folder name and must not be in use. Returns {ok, project, "
    "projects}.",
    _schema({"path": dict(_ABS, description="Absolute path of the .dra archive folder."),
             "name": dict(_PROJECT, description="Name for the restored project (default: the archive name).")},
            ["path"]),
    WRITE, timeout=1800, lua=r'''
if not is_abs(args.path) then fail("Path must be absolute.") end
if ext(args.path) ~= "dra" or not bmd.direxists(args.path) then fail("Archive folder not found: " .. args.path .. ".") end
local name = args.name or stem(args.path)
free_project_name(name)
if not pm():RestoreProject(args.path, name) then fail("Resolve could not restore " .. args.path .. ".") end
return { ok = true, project = name, projects = projects() }
''')

# 9. open_project_folder
_itool(
    "open_project_folder",
    "Move the project manager into a sub-folder of the current folder, to its parent (\"..\") or to the "
    "root (\"/\"). Other project tools (list_projects, open_project, create_project...) work in the current "
    "folder. Returns {ok, folder, projects, folders}; the root folder's name is \"\".",
    _schema({"folder": {"type": "string", "minLength": 1, "maxLength": 200,
                        "description": "Sub-folder name, \"..\" for the parent or \"/\" for the root."}}, ["folder"]),
    WRITE_IDEMPOTENT, lua=r'''
local ok
if args.folder == "/" then ok = pm():GotoRootFolder()
elseif args.folder == ".." then
  ok = pm():GotoParentFolder()
  if not ok then fail("The current folder is the root; it has no parent.") end
else
  if not has(pm():GetFolderListInCurrentFolder(), args.folder) then
    fail("No folder named '" .. args.folder .. "' in the current folder.")
  end
  ok = pm():OpenFolder(args.folder)
end
if not ok then fail("Resolve could not open folder '" .. args.folder .. "'.") end
local s = folder_state()
s.ok = true
return s
''')

# 10. create_project_folder
_itool(
    "create_project_folder",
    "Create a folder in the current project-manager folder. Returns {ok, folder, folders}.",
    _schema({"name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "New folder name."}}, ["name"]),
    WRITE, lua=r'''
if has(pm():GetFolderListInCurrentFolder(), args.name) then fail("A folder named '" .. args.name .. "' already exists here.") end
if not pm():CreateFolder(args.name) then fail("Resolve could not create folder '" .. args.name .. "'.") end
return { ok = true, folder = args.name, folders = pm():GetFolderListInCurrentFolder() or {} }
''')

# 11. delete_project_folder
_itool(
    "delete_project_folder",
    "Delete an empty folder of the current project-manager folder. A folder that holds projects or folders "
    "is refused. Requires confirm:true after the user agreed. Returns {ok, deleted, folders}.",
    _schema({"confirm": _CONFIRM,
             "name": {"type": "string", "minLength": 1, "maxLength": 200, "description": "Folder name."}},
            ["confirm", "name"]),
    DESTRUCTIVE, lua=r'''
if not has(pm():GetFolderListInCurrentFolder(), args.name) then fail("No folder named '" .. args.name .. "' here.") end
if not pm():OpenFolder(args.name) then fail("Resolve could not open folder '" .. args.name .. "' to check it.") end
local np, nf = #projects(), #(pm():GetFolderListInCurrentFolder() or {})
pm():GotoParentFolder()
if np > 0 or nf > 0 then
  fail("Folder '" .. args.name .. "' holds " .. np .. " project(s) and " .. nf .. " folder(s); only empty folders are deleted.")
end
if not pm():DeleteFolder(args.name) then fail("Resolve could not delete folder '" .. args.name .. "'.") end
return { ok = true, deleted = args.name, folders = pm():GetFolderListInCurrentFolder() or {} }
''')

# 12. save_render_preset
_itool(
    "save_render_preset",
    "Save the current render settings (Deliver page) as a new render preset, or with replace:true update a "
    "preset that exists. Returns {ok, preset, replaced}.",
    _schema({"name": _PRESET,
             "replace": {"type": "boolean", "description": "Update the existing preset of this name (default false)."}},
            ["name"]),
    WRITE, page="deliver", lua=r'''
local p = need_project()
local exists = has(presets(), args.name)
if args.replace then
  if not exists then fail("No render preset named '" .. args.name .. "' to replace.") end
  if not p:UpdateRenderPreset(args.name) then fail("Resolve could not update render preset '" .. args.name .. "'.") end
else
  if exists then fail("A render preset named '" .. args.name .. "' exists; pass replace:true to update it.") end
  if not p:SaveAsNewRenderPreset(args.name) then fail("Resolve could not save render preset '" .. args.name .. "'.") end
end
return { ok = true, preset = args.name, replaced = args.replace == true }
''')

# 13. delete_render_preset
_itool(
    "delete_render_preset",
    "Delete a render preset. Requires confirm:true after the user agreed. Returns {ok, deleted}.",
    _schema({"confirm": _CONFIRM, "name": _PRESET}, ["confirm", "name"]),
    DESTRUCTIVE, page="deliver", lua=r'''
if not has(presets(), args.name) then fail("No render preset named '" .. args.name .. "'.") end
if not need_project():DeleteRenderPreset(args.name) then fail("Resolve could not delete render preset '" .. args.name .. "'.") end
return { ok = true, deleted = args.name }
''')

# 14. export_render_preset
_itool(
    "export_render_preset",
    "Export a render preset to <folder>/<preset name>.xml; Resolve picks the file name. The folder must exist "
    "and the file must not. Returns {ok, preset, path}.",
    _schema({"name": _PRESET, "folder": dict(_ABS, description="Absolute path of an existing folder.")},
            ["name", "folder"]),
    WRITE, lua=r'''
if not is_abs(args.folder) or not bmd.direxists(args.folder) then fail("Folder does not exist: " .. args.folder .. ".") end
if not has(presets(), args.name) then fail("No render preset named '" .. args.name .. "'.") end
local sep = args.folder:match("[/\\]$") and "" or "/"
local path = args.folder .. sep .. args.name .. ".xml"
if bmd.fileexists(path) then fail("File exists: " .. path .. "; choose another folder.") end
if not resolve:ExportRenderPreset(args.name, args.folder) or not bmd.fileexists(path) then
  fail("Resolve could not export render preset '" .. args.name .. "'.")
end
return { ok = true, preset = args.name, path = path }
''')

# 15. import_render_preset
_itool(
    "import_render_preset",
    "Import a render preset from an .xml file made by export_render_preset or Resolve. Resolve also loads it "
    "into the render settings. It refuses a preset whose name is already in use. Returns {ok, added}.",
    _schema({"path": dict(_ABS, description="Absolute path of the preset .xml file.")}, ["path"]),
    WRITE, page="deliver", lua=r'''
need_file(args.path)
if ext(args.path) ~= "xml" then fail("Use an .xml preset file.") end
local before = {}
for _, n in ipairs(presets()) do before[n] = true end
if not resolve:ImportRenderPreset(args.path) then
  fail("Resolve could not import " .. args.path .. "; a preset with the same name may already exist.")
end
local added = {}
for _, n in ipairs(presets()) do if not before[n] then added[#added + 1] = n end end
return { ok = true, added = added }
''')
