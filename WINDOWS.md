# Windows port

Windows notes for davinci-resolve-mcp-plus: what changed from the upstream macOS project, the tools this project added, and what the tests on Resolve 21.2.0.6 (free edition) and Windows 11 found. The README covers install and use on both systems.

## What changed from upstream

- `transport.py`: `fcntl.flock` replaced by `msvcrt.locking`. `os.kill(pid, 0)` replaced by `OpenProcess`/`GetExitCodeProcess`, because on Windows `os.kill` terminates the process. The default state dir is `~\mcp\resolve-mcp\state`, never `%TEMP%`. `CHUNK_BYTES` is 48, so request paths stay under MAX_PATH.
- `prefs.py`: Fusion profiles live in `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Profiles`.
- `docs.py`: the scripting reference lives in `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting`.
- `tools/status.py`: checks for `Resolve.exe` with `tasklist` instead of `pgrep`.
- `bridge/Claude_MCP_Bridge.lua`: keeps the separator of the stamped state dir. On Windows, `MediaStorage:GetSubFolderList` returns nothing for `/`-separated paths, even though `bmd.fileexists` accepts them.
- `install_windows.py`: the new installer.
- `transport.py`: the client re-reads `Fusion.prefs` every 250 ms even when the file signature has not changed. Before this, a read that landed while Fusion was rewriting the file missed the answer and the call hung for its full timeout (about 3% of calls; 0 in 300 after the fix).
- `_lua.py`: `is_abs()` accepts `C:/`, `C:\` and UNC paths. `import_media` and `export_timeline` accepted only paths that start with `/`, which rejected every Windows path.
- `transport.py`, `tools/status.py`: the same partial read could miss the bridge's session record, so a call or `resolve_status` reported "bridge not running" while the bridge was up. A "not running" verdict is now read again for up to 0.5 s before it counts.
- `transport.py`, `bridge/Claude_MCP_Bridge.lua`: the client no longer removes a request folder as soon as it reads the answer. The bridge lists that folder with `MediaStorage:GetSubFolderList`, and Resolve 21.2 crashed three times when the folder was removed right after a request that switched pages. Each time, Resolve's log (`ResolveDebug.txt`) showed `Path <inbox>\<id> not found` for that same request just before the crash dump; the id carries the time of the request, which matched the crash. Folders now stay for 30 seconds (`LINGER_S`) and later calls remove them. The bridge keeps two generations of the ids it has handled, so it never runs a request that is still on disk again. After the change, 40 requests that each switched pages and moved a clip, the full test of the new tools, and 80 calls that alternated Color and Edit tools ran without a crash.
- `tools/timelines.py`: `delete_timeline_items` makes its timeline the current one first, because `DeleteClips` fails on any other, and `export_timeline` refuses a folder at the path (an FCPXML 1.10 bundle). See "Checked on Resolve 21.2".
- `tools/timelines.py`, `tools/mediapool.py`, `tools/render.py`: the write tools open the page of their feature and leave it open, as the fork's own tools do (see the page note under "Tools added in this fork"). `create_timeline`, `add_marker` and `delete_markers` also make their timeline the current one, so the change shows. `open_page` and `make_current` moved into the shared prelude in `_lua.py`, and `lua_tool` takes a `page` argument that adds the switch and the note in the description.
- `transport.py`, `prefs.py`, `docs.py`, `tools/status.py`: since 1.0.0 the code picks the Windows or the macOS branch at run time (`os.name`), so one copy runs on both. The macOS branch is the upstream code, unchanged: `fcntl` for the lock, `os.kill` for the process check, `pgrep` for Resolve, the `~/Library` paths, and 120-byte request chunks.
- `tests/`: the Lua compile and bridge round-trip tests find `fuscript` on Windows too, and the macOS-only checks in `test_install.py` and `test_server.py` are skipped or adapted there. See Tests.

## Tools added in this fork

`editing.py` adds 11 tools for editing on the Edit page, tested on Resolve 21.2.0.6 free:

- `get_timeline_item`, `set_timeline_item_properties` (transform, crop, opacity, composite mode, scaling, retime, clip audio) and `set_timeline_item_attributes` (name, clip color, enabled, flags).
- `add_item_marker` and `delete_item_markers` for markers on a clip.
- `list_tracks`, `add_track`, `set_track` (name, enabled, locked) and `delete_track`.
- `duplicate_timeline` and `create_compound_clip`.

Two Resolve 21.2 behaviors shape them:

- Track edits apply only to the current timeline, and track enabled/locked states read wrong on any other. The write tools make their timeline the current one and say so in `switchedToTimeline`. `list_tracks` leaves those states out for a timeline that is not current.
- `SetProperties` rejects the whole table when one key does not apply to the item (an audio key on a still, for example), so `set_timeline_item_properties` sets one key at a time and reports the rest in `notApplied`.

`color.py` adds 15 tools for the Color page, tested on Resolve 21.2.0.6 free:

- `get_item_grade`: nodes (label, color, enabled, LUT, tools, CDL), current color version, version names and color group.
- `set_node_lut`, `set_node_cdl` and `set_node` (label, color, enabled) for one node.
- `apply_grade_from_drx`, `copy_grade` and `reset_item_grade`, which replace a grade and need `confirm: true`.
- `set_color_version` (add, load, rename) and `delete_color_version`.
- `export_item_lut` (.cube or Panasonic VLUT).
- `list_gallery_stills`, `grab_still` and `export_gallery_stills` (image files or `.drx` grades).
- `list_color_groups` and `set_item_color_group`.

Three Resolve 21.2 behaviors shape them:

- `ExportLUT` fails outside the Color page. During the first tests, a failed `ExportLUT` followed by `CopyGrades` crashed Resolve twice. Those crashes also show the `Path <inbox>\<id> not found` line of the transport crash above, so the removed request folder is the more likely cause. With the transport fix, `export_item_lut` followed at once by `copy_grade` ran without a crash.
- `ApplyGradeFromDRX` switches Resolve to the Color page.
- Resolve accepts two color versions with the same name. `set_color_version` refuses a name that is already taken, so load, rename and delete by name stay unambiguous.

`delete_color_version` also refuses to delete the version in use. What Resolve itself does in that case was not tested.

`edit_extras.py` adds 12 more tools for the Edit page, tested on Resolve 21.2.0.6 free:

- `trim_timeline_item` (frames off or onto the start and end, within the unused media) and `move_timeline_items` (new start frame, another track, linked items along).
- `set_item_speed`, with or without ripple.
- `add_transition` at the start or end of an item.
- `list_effects`, `get_item_effects`, `add_item_effect`, `set_item_effect` (enable, order) and `remove_item_effect`.
- `link_timeline_items` (link or unlink), `delete_timeline_gaps` and `export_frame` (.png, .jpg or .tif).

`get_timeline_item` now also reports the item's handles (unused media before and after the edit points) and speed.

What Resolve 21.2 does, and how the tools handle it:

- `MoveItems`, `SetLeftOffset` and `SetRightOffset` overwrite any clip in the way without a warning, although the API reference says `MoveItems` fails when an item cannot reach its destination. The tools check the destination first and refuse a move or an extension onto another clip. They also refuse a move that would put a linked item before the start of the timeline or onto a track that does not exist; Resolve refuses those moves without saying why.
- A transition is an item on its track, so `get_timeline_items` lists it and the positions after it shift by one.
- `SetClipsLinked(items, false)` reports success but keeps the link when it gets only part of a linked group. `link_timeline_items` passes the whole group when it unlinks and reads the result back.
- `DeleteGaps` closes only the spans where no video or audio track has anything. `delete_timeline_gaps` reports those spans before and after.
- `ExportFrame` replaces an existing file. `export_frame` refuses one.
- Without ripple, `SetSpeed` keeps the item's length and changes how much media it shows. With ripple, the media range stays and the length changes.

`media_extras.py` adds 8 tools for the media pool, tested on Resolve 21.2.0.6 free:

- `set_clip_metadata` (Metadata panel fields such as Comments, Scene and Take, and clip properties such as Data Level) and `set_clip_attributes` (name, clip color, flags).
- `move_media_pool_items` (clips and folders into another folder).
- `delete_media_pool_clips` and `delete_media_pool_folders`, which need `confirm: true`.
- `relink_clips` (find the files again in a folder on disk) and `set_clip_proxy` (link or unlink a proxy file).
- `export_clip_metadata` (CSV, like File > Export Metadata From).

What Resolve 21.2 does, and how the tools handle it:

- `SetMetadata` rejects the whole table when one key is unknown, and the success flag of `SetClipProperty` cannot be trusted. `set_clip_metadata` writes one key at a time, reads each one back and lists the rest in `notApplied`.
- `DeleteClips` deletes a clip that a timeline uses and leaves the timeline items without a source clip. The delete tools read the clip property `Usage` and refuse clips in use unless `allowInUse` is true.
- `RelinkClips` also searches subfolders and reports success even when it finds nothing. `relink_clips` returns each clip's path and online status before and after.
- `ExportMetadata` writes the CSV in UTF-16.
- `MoveFolders` was not tried with a folder moved into itself or into one of its subfolders; `move_media_pool_items` refuses that before calling Resolve.

`interchange.py` adds 15 tools for interchange files, projects and render presets, tested on Resolve 21.2.0.6 free:

- `import_timeline_file` (a new timeline from AAF, EDL, XML, FCPXML or OTIO) and `import_aaf_into_timeline` (AAF items added to a timeline that exists).
- `create_project`, `delete_project`, `export_project` (.drp), `import_project`, `archive_project` (.dra) and `restore_project`.
- `open_project_folder`, `create_project_folder` and `delete_project_folder` for the project manager's folders.
- `save_render_preset`, `delete_render_preset`, `export_render_preset` and `import_render_preset`.

What Resolve 21.2 does, and how the tools handle it:

- `ImportTimelineFromFile` under a timeline name that is already taken printed an internal error to Resolve's log and left its "Import Timeline" transaction open. The next import, of a file that did not exist, crashed Resolve. `import_timeline_file` needs a free name and an existing file before it calls Resolve.
- An FCPXML 1.10 export (from `export_timeline` too) is a folder named `*.fcpxml` with `Info.fcpxml` inside. `import_timeline_file` takes either path. `bmd.fileexists` is true for folders, so the tools also check `bmd.direxists`.
- Titles and generators do not travel in AAF: a timeline with only a title imported from AAF had no items.
- `ExportProject` replaces an existing file and `ArchiveProject` adds to an existing archive, without asking. The tools refuse both.
- `ArchiveProject` fails whenever the source media is left out, so `archive_project` always includes it.
- `ExportRenderPreset` takes a folder and writes `<preset name>.xml` in it; given a path that does not exist, it creates a folder with that name. `ImportRenderPreset` given a folder created a preset named after the folder. The tools require an existing folder and an `.xml` file.
- `ImportRenderPreset`, `ImportProject` and `RestoreProject` fail when the name is taken; the tools say so before calling Resolve.

`fusion_audio.py` adds 10 tools for Fusion compositions and audio levels, tested on Resolve 21.2.0.6 free:

- `get_item_fusion_comps`, `add_item_fusion_comp`, `import_item_fusion_comp` (.comp or .setting), `export_item_fusion_comp`, `set_item_fusion_comp` (make active, rename) and `delete_item_fusion_comp` for the Fusion compositions of a timeline item.
- `create_fusion_clip` (Edit > New Fusion Clip) and `set_item_render_cache` (Fusion and Color output cache).
- `analyze_audio_levels` (integrated loudness and true peak) and `normalize_audio`.

What Resolve 21.2 does, and how the tools handle it:

- `ImportFusionComp` does not add a composition, as the API reference says. It replaces the content of the item's active composition, or makes "Composition 1" on an item that has none. `import_item_fusion_comp` makes the composition named in `into` active first.
- `RenameFusionCompByName` accepts a name that is already in use, which leaves two compositions with the same name. `LoadFusionCompByName` returns an object even for a name that does not exist. The tools check the names first.
- `DeleteFusionCompByName` refuses the active composition, and the last one is always active. The tools say so.
- `ExportFusionComp` replaces an existing file; `export_item_fusion_comp` refuses one.
- `CreateFusionClip` leaves Resolve on the Edit page and adds the Fusion clip to the media pool.
- `SetFusionOutputCache` takes only the constants `CACHE_AUTO_ENABLED`, `CACHE_ENABLED` and `CACHE_DISABLED`, and `SetColorOutputCache` takes 1 or 0 but refuses `true` and `false`.
- `NormalizeAudioLevel` with EBU R128, YouTube and the other named loudness standards uses the standard's own target and ignores `targetLoudness`; only the ITU-R BS.1770 modes use it. `normalize_audio` refuses a target that would be ignored.
- `InsertAudioToCurrentTrackAtPlayhead` returned false in every test, from the Edit and the Fairlight page, so there is no tool for it.

`edit_more.py` adds 6 more tools for the Edit page, tested on Resolve 21.2.0.6 free:

- `export_item_frame` (one frame of an item, or part of it) and `export_thumbnails` (a labeled grid of frames from a timeline, an item or a media pool clip). Both write image files that can be opened to look at the edit.
- `set_item_fades`, `set_transition_duration` and `auto_align_clips` (by timecode or audio waveform).
- `remove_silence`, which needs `confirm: true`.

What Resolve 21.2 does, and how the tools handle it:

- `RippleDeleteSilence` ripples every unlocked track, so the silent ranges of one audio clip are also cut out of the video and the other audio tracks. `remove_silence` locks the other tracks for the call and unlocks them after; `allTracks: true` keeps Resolve's behavior. It can leave a piece one frame long at the end of the clip.
- `SetProperty("TransitionDuration")` works and Resolve shortens the transition to the media around the edit; `set_transition_duration` reports the length it took. `SetProperty("TransitionAlignment")` fails for every value tried, so alignment can only be chosen in `add_transition`.
- `DetectSceneCuts` was left out: scene cut detection is a Studio feature and could open the upgrade dialog, which blocks the bridge.

`color_more.py` adds 12 more tools for the Color page, tested on Resolve 21.2.0.6 free:

- `grab_all_stills` (one still from every clip of a timeline, first or middle frame), `import_gallery_stills` (.drx grades or image files), `set_gallery_still_label` and `delete_gallery_stills`, which needs `confirm: true`.
- `create_gallery_album` (still or PowerGrade album) and `set_gallery_album` (rename, make current).
- `get_color_group_grade`, `set_color_group_node` (label, color, enabled, LUT) and `reset_color_group_grade` for the pre-clip and post-clip node graphs of a color group; the reset needs `confirm: true`.
- `rename_color_group` and `delete_color_group`, which needs `confirm: true`.
- `apply_arri_cdl_lut` (Color > Apply ARRI CDL and LUT), for DaVinci Resolve Studio only.

`set_node` now also sets a node's cache mode (auto, on, off), `get_item_grade` reports it, and `export_gallery_stills` also exports from a PowerGrade album.

What Resolve 21.2 does, and how the tools handle it:

- `GrabAllStills` switches Resolve to the Color page.
- Albums can share a name. `create_gallery_album` and `set_gallery_album` refuse a name that is taken, so the tools can find albums by name.
- The API cannot delete albums. PowerGrade albums belong to the database, not to the project: one made in a test project also shows in every other project and has to be deleted by hand in the Gallery.
- `ImportStills` reports success even when a file in the list does not exist. `import_gallery_stills` checks every file first.
- `ExportStills` on a PowerGrade album gives every still the same file name (`<prefix>_I.Still.drx`), so each one replaces the last. `export_gallery_stills` exports PowerGrade stills one at a time as `<prefix>_1`, `<prefix>_2` and so on. An export to an image format also writes a `.drx` next to each image.
- `SetNodeCacheMode` fails on the node graphs of a color group and works on a clip's graph, so `set_color_group_node` has no cache mode.
- `ApplyArriCdlLut` on an ARRI ALEXA 35 clip (ARRIRAW, LogC4) put "LUT: Camera LUT" and a saturation tool on node 1, and the image changed from LogC to Rec.709. In the free edition, frames rendered after that carry a "DaVinci Resolve Studio" watermark, so `apply_arri_cdl_lut` calls `require_studio()` and refuses in the free edition. The tool was only tested in the free edition, where it refuses; the success path was tested with `run_lua`. On a clip that is not ARRI media, `ApplyArriCdlLut` returned true and changed nothing.

`interchange_more.py` adds 10 more tools for presets, bins and databases, tested on Resolve 21.2.0.6 free:

- `list_project_presets`, `apply_project_preset` (needs `confirm: true`), `save_project_preset`, `delete_project_preset` (needs `confirm: true`), `export_project_preset` and `import_project_preset` for project settings presets.
- `export_media_pool_folder` and `import_media_pool_folder` for bins as `.drb` files.
- `import_drt_timeline` for DaVinci Resolve timeline files (`.drt`).
- `get_database_info`, which reports the database in use and the list.

What Resolve 21.2 does, and how the tools handle it:

- Project settings presets belong to the user, not to the project: a preset saved in one project shows in every project. `SetProjectSettingsPreset` replaces the project's settings at once, with no Undo, so `apply_project_preset` needs `confirm: true`. "Current Project" and "System Config" are built in; the tools refuse to overwrite or delete them.
- `ExportProjectSettingsPreset` and `Folder:Export` replace an existing file, and `Folder:Export` adds `.drb` to a name without it. The export tools refuse an existing file and need the right extension.
- `Folder:Export` exports the media pool's current folder, whatever folder it is called on. With the root folder current, a bin export held the whole media pool. `export_media_pool_folder` makes the folder current for the export and then restores the previous one.
- `ImportFolderFromFile` imports into the current folder, adds a folder even when one with the same name exists, and adds its clips again on every import. A timeline inside the file comes in under its own name; the media pool item and the timeline inside a `.drb` can have different names. `import_media_pool_folder` reads both names from the file (a zip) before calling Resolve and refuses a name that is in use, since a timeline import under a taken name crashed Resolve before. Clips and timelines at the top level of an exported root folder did not come back, only its subfolders.
- `ImportTimelineFromFile` names a timeline from a `.drt` after the file, not after the timeline inside it, and links it to clips already in the media pool. `import_drt_timeline` refuses a file whose name is a timeline name in use.
- Resolve does not export ADL, so ADL import was not tested and is not offered. `GetBurnInPresetList` returned an empty list and the API cannot create a burn-in preset, so the burn-in preset calls were not tested either.

`audio_more.py` adds 5 tools for audio mapping and sync, tested on Resolve 21.2.0.6 free:

- `get_clip_audio_mapping` and `set_clip_audio_mapping` for the audio tracks of a media pool clip (Clip Attributes > Audio).
- `get_item_audio_mapping` and `set_item_audio_mapping` for the source channels an item on an audio track plays.
- `auto_sync_audio` (by waveform or timecode).

What Resolve 21.2 does, and how the tools handle it:

- `SetAudioMapping` and `SetSourceAudioChannelMapping` refuse a channel list whose length does not match the format, an unknown format and bad JSON. A channel number past the source's channels is accepted and stored as 0 (unconnected). The tools build the JSON themselves, check the list length, and refuse a channel the source does not have.
- `SetAudioMapping` can change how many tracks a clip has. Timeline items already cut from the clip keep their own mapping. `SetSourceAudioChannelMapping` takes exactly one track.
- `AutoSyncAudio` links the audio file to the video clip, with its offset in samples, and makes no new clip. By waveform it found the 0.5 s offset of the test file exactly (24000 samples at 48 kHz). A second sync replaces the link. Without `retainEmbeddedAudio`, the camera's own audio leaves the mapping. With only video clips in the list it returns false; `auto_sync_audio` needs a video clip and an audio-only clip.

Every write tool in `editing.py`, `edit_extras.py`, `edit_more.py`, `color.py`, `color_more.py` and `media_extras.py` now opens the page of its feature (Edit, Color or Media) and leaves it open. `export_clip_metadata` only writes a file and does not switch pages. `get_color_group_grade` is a read and does not switch pages either. In `interchange_more.py`, `import_media_pool_folder` opens the Media page and `import_drt_timeline` the Edit page; the preset, database and bin export tools do not switch pages. In `audio_more.py`, the clip mapping and sync tools open the Media page and `set_item_audio_mapping` the Fairlight page. In `interchange.py`, the timeline imports open the Edit page and the render preset writes open the Deliver page; the project and folder tools and `export_render_preset` do not switch pages. In `fusion_audio.py`, the composition writes open the Fusion page, `normalize_audio` the Fairlight page, and `create_fusion_clip` and `set_item_render_cache` the Edit page. The tools first returned to the page that was open; while the crash above was being traced, they were changed to stay, so no page switch follows a change to the timeline. Read tools do not switch pages.

The upstream write tools follow the same rule. `create_timeline`, `add_marker`, `delete_markers`, `insert_timeline_element`, `delete_timeline_items` and `append_clips_to_timeline` open the Edit page; `create_media_pool_folder` and `import_media` the Media page; `add_render_job`, `start_render`, `stop_render` and `delete_render_job` the Deliver page. The timeline tools also make their timeline the current one, which is what Resolve does when you work on a timeline by hand; `add_marker` switches only once the frame has been checked. Navigation and project tools (`set_current_timeline`, `set_timecode`, `open_page`, `open_project`, `save_project`, `set_project_setting`) and `export_timeline`, which only writes a file, do not switch pages. The Edit tools keep opening the Edit page even with the transport crash fixed: the user sees the change where it happened, the same way Resolve opens a page when you pick one of its features.

## Checked on Resolve 21.2

The "To check" items below were tested live on Resolve 21.2.0.6 free on December 2, 2026, in a separate test project that was deleted afterwards.

- Item markers: `AddMarker` on a timeline item counts frames in the source media from its first frame, not from the start of the item, and the marker stays on that media frame when the item is trimmed. A frame past the media's end was moved to its last frame, and a frame outside the part the item shows was accepted and left hidden. `add_item_marker` now refuses a frame outside the shown part and also returns the marker's timeline frame.
- `add_marker`, `delete_markers` and `export_timeline` work on a timeline that is not the current one. `DeleteClips` does not: `delete_timeline_items` failed there, and now makes the timeline current first and reports `switchedToTimeline`.
- `GrabStill` switches Resolve to the Color page. `ExportStills` and `ImportStills` work from the Edit page and leave it open. `ExportLUT` fails outside the Color page, as before. Four rounds of these calls, four failed `ExportLUT` calls included, left Resolve responsive.
- Page policy for the upstream tools, from the Color, Fusion and Media pages: each write tool opened its page and the timeline tools made their timeline current; a refused `add_marker` left the current timeline alone, and `get_timeline_items`, `get_render_status` and `set_current_timeline` stayed on the page that was open. `get_timeline_items` had picked up the timeline switch of `delete_timeline_items` by mistake in the previous fix and no longer changes the current timeline.
- `copy_grade` copies the grade of the source's current version into each target's current version. It does not copy color versions, so two versions with the same name in the source do not matter.
- Resolve itself refuses to delete the version in use, local or remote (`DeleteVersionByName` returns false). The check in `delete_color_version` only gives a clearer message.
- Timelines are media pool items. Moving a folder that holds one works. Deleting such a folder, or the timeline's media pool item, deletes the timeline, and its usage count is 0, so `delete_media_pool_folders` with `allowNonEmpty` deleted a timeline in the test. Both delete tools now find timelines through `Timeline:GetMediaPoolItem()` and need `allowTimelines: true` for them.
- An FCPXML 1.10 export over an existing bundle folder fails even with `overwrite`. `export_timeline` now refuses an existing folder at the path.
- `ImportTimelineFromFile` with `importSourceClips` (the default) adds the source clips to the media pool's current folder again, even when they are there already. The `import_timeline_file` description says so.
- With `updateLinked`, `SetLeftOffset` and `SetRightOffset` give the linked items the same offset into their media as the item, not the same change. A video item that ended 10 frames before its audio was trimmed by 5 frames, and the audio lost 15. `trim_timeline_item` now refuses a linked trim when a linked item's edge differs from the item's.

## Pending work

Recorded on December 2, 2026. Each item is open until a pull request closes it.

### Tools not written yet

The Resolve 21.2 scripting API (`DaVinciResolveScript.pyi` in the Developer folder) has these, and `run_lua` is the only way to reach them today:

- Edit page (the main tools were added on December 2, 2026; these remain): a transition's alignment, which `SetProperty` refuses in 21.2, and scene cut detection (`DetectSceneCuts`, Studio).
- Color page: all the tools are written. The API cannot add, delete or connect nodes, or delete albums.
- Interchange and project (the main tools were added on December 2, 2026; these remain): ADL timeline imports (Resolve does not export ADL, so there was no file to test), burn-in presets (none exist and the API cannot create one), cloud projects (they need a cloud account) and switching databases (`SetCurrentDatabase` closes the open project).
- Fusion and audio (the main tools were added on December 2, 2026; these remain): insert audio at the playhead (`InsertAudioToCurrentTrackAtPlayhead`, which returned false in the tests), Fairlight presets (`GetFairlightPresets` returned an empty list, so applying one could not be tested), Voice Isolation (Studio), and audio classification (`PerformAudioClassification`, not tried: it may be a Studio feature and open the upgrade dialog, which blocks the bridge).
- Studio only, behind `require_studio()`: subtitles from audio (`CreateSubtitlesFromAudio`) and transcription.

### To check

- `apply_arri_cdl_lut` in DaVinci Resolve Studio, which was not available for the tests.

### Housekeeping

- The transport fixes (re-reading `Fusion.prefs`, confirming "bridge not running") and the Windows path fix could be offered upstream to kingjamesch/davinci-resolve-mcp as a pull request.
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

All tests pass on Windows. The Lua compile tests and the bridge round-trip tests find `fuscript` in the Windows install too (`tests/fuscript.py`), and the round-trip harness lists folders with `dir` on Windows. `test_server.py` runs the server with the running Python when `/usr/bin/python3` does not exist, and `test_install.py` skips the Unix 0700 mode checks on Windows, which does not apply them. `test_platforms.py` loads the package in a fresh Python process for each system and checks the paths, chunk size, process name, and lock; on Windows it stands in for `fcntl` to check the macOS branch.
