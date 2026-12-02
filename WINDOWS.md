# Windows port

Port of the Lua-bridge MCP for DaVinci Resolve to Windows, tested on Resolve 21.2.0.6 (free edition), Windows 11.

## What changed from upstream

- `transport.py`: `fcntl.flock` replaced by `msvcrt.locking`. `os.kill(pid, 0)` replaced by `OpenProcess`/`GetExitCodeProcess`, because on Windows `os.kill` terminates the process. The default state dir is `~\mcp\resolve-mcp\state`, never `%TEMP%`. `CHUNK_BYTES` is 48, so request paths stay under MAX_PATH.
- `prefs.py`: Fusion profiles live in `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Profiles`.
- `docs.py`: the scripting reference lives in `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting`.
- `tools/status.py`: checks for `Resolve.exe` with `tasklist` instead of `pgrep`.
- `bridge/Claude_MCP_Bridge.lua`: keeps the separator of the stamped state dir. On Windows, `MediaStorage:GetSubFolderList` returns nothing for `/`-separated paths, even though `bmd.fileexists` accepts them.
- `install_windows.py`: the new installer.
- `transport.py`: the client re-reads `Fusion.prefs` every 250 ms even when the file signature has not changed. Before this, a read that landed while Fusion was rewriting the file missed the answer and the call hung for its full timeout (about 3% of calls; 0 in 300 after the fix).
- `_lua.py`: `is_abs()` accepts `C:/`, `C:\` and UNC paths. `import_media` and `export_timeline` accepted only paths that start with `/`, which rejected every Windows path.

## Tools added in this fork

`editing.py` adds 11 tools for editing on the Edit page, tested on Resolve 21.2.0.6 free:

- `get_timeline_item`, `set_timeline_item_properties` (transform, crop, opacity, composite mode, scaling, retime, clip audio) and `set_timeline_item_attributes` (name, clip color, enabled, flags).
- `add_item_marker` and `delete_item_markers` for markers on a clip.
- `list_tracks`, `add_track`, `set_track` (name, enabled, locked) and `delete_track`.
- `duplicate_timeline` and `create_compound_clip`.

Two Resolve 21.2 behaviours shape them:

- Track edits apply only to the current timeline, and track enabled/locked states read wrong on any other. The write tools make their timeline the current one and say so in `switchedToTimeline`. `list_tracks` leaves those states out for a timeline that is not current.
- `SetProperties` rejects the whole table when one key does not apply to the item (an audio key on a still, for example), so `set_timeline_item_properties` sets one key at a time and reports the rest in `notApplied`.

## Pending work

Recorded on December 2, 2026. Each item is open until a pull request closes it.

### Tools not written yet

The Resolve 21.2 scripting API (`DaVinciResolveScript.pyi` in the Developer folder) has these, and `run_lua` is the only way to reach them today:

- Edit page: trim (`SetLeftOffset`, `SetRightOffset`), move items (`MoveItems`, `SetPosition`), speed (`SetSpeed`), transitions (`AddTransition`), effects (`AddEffect`), link and unlink clips (`SetClipsLinked`), close gaps (`DeleteGaps`), export a frame (`ExportFrame`).
- Color page: LUT and CDL on a node (`SetLUT`, `SetCDL`), apply a `.drx` grade (`ApplyGradeFromDRX`), copy grades (`CopyGrades`), color versions, gallery stills (`GrabStill`, `ExportStills`).
- Media pool: write metadata and clip properties (`SetMetadata`, `SetClipProperty`), move clips between folders, delete clips and folders, relink offline media, link proxies.
- Interchange and project: import timelines from EDL, FCPXML, AAF or OTIO (`ImportTimelineFromFile`, `ImportIntoTimeline`), create, export, import and archive projects, save and load render presets.
- Fusion and audio: add, import and list Fusion comps on an item, insert audio at the playhead.
- Studio only, behind `require_studio()`: subtitles from audio (`CreateSubtitlesFromAudio`) and transcription.

### To check

- `add_item_marker`: the marker frame is an offset that Resolve counts inside the item. A marker at frame 5 was added and read back as frame 5, but its position in the clip was not checked against the source frames.
- The upstream timeline tools (`add_marker`, `delete_markers`, `delete_timeline_items`, `export_timeline`) do not switch to the timeline they edit. Check whether they have the same current-timeline limit as the track edits.
- The Lua compile tests of the upstream modules look only for the macOS `fuscript`, so they are skipped on Windows. `tests/test_tools_editing.py` also looks for `C:\Program Files\Blackmagic Design\DaVinci Resolve\fuscript.exe`. Use the same lookup in the other test files.
- Three upstream tests assume macOS and fail on Windows (see Tests below).

### Housekeeping

- `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `server.json` and `CHANGELOG.md` still describe the upstream release (version 0.2.0, 33 tools, install from kingjamesch/davinci-resolve-mcp). Decide whether this fork gets its own version and listing.
- The transport fix (re-reading `Fusion.prefs`) and the Windows path fix could be offered upstream to kingjamesch/davinci-resolve-mcp as a pull request.
- After a merge, update the running copy with `install_windows.py` (see Install) and restart Claude Code.

## Install

```
python -I install_windows.py
```

This step:

1. Copies the server to a private runtime folder (`~\mcp\resolve-mcp\app`).
2. Creates the state folder.
3. Stamps the state path into the bridge and installs both Lua scripts in `Fusion\Scripts\Utility`.

Register the server with `<python> -I ~\mcp\resolve-mcp\app\server.py`. Restart Resolve, open a project, and click **Workspace > Scripts > Claude_MCP_Bridge** once per Resolve session.

## Tests

Three upstream tests assume macOS and fail on Windows: the Unix 0700 modes in `test_install.py` and `/usr/bin/python3` in `test_server.py`. The rest pass.
