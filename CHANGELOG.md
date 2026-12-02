# Changelog

## 1.0.0 (2026-12-02)

First release of davinci-resolve-mcp-plus, built on kingjamesch/davinci-resolve-mcp 0.2.0. It now runs on Windows as well as macOS and adds 104 tools, for 137 in all. Every new tool was tested on DaVinci Resolve 21.2.0.6 free on Windows 11. WINDOWS.md has the test notes and what Resolve 21.2 does differently from its documentation.

- Windows support: `install_windows.py` installs the server into a private folder and the bridge into Resolve's Scripts folder. The transport, paths, process check, and file lock pick the Windows or the macOS code at run time. The macOS paths are the upstream code, unchanged; they were not tested on a Mac for this release, but CI runs the unit tests on macOS.
- Edit page (29 tools): item markers, properties, attributes, speed, fades, effects, transitions, tracks, trims, moves, links, compound clips, gap removal, auto align, silence removal, frame and thumbnail export, and timeline duplication.
- Color page (27 tools): node settings, CDL and LUTs, grades from DRX files, copying and resetting grades, LUT export, color groups and versions, gallery albums and stills, and ARRI CDL LUTs.
- Media pool (8 tools): clip metadata (set and export), attributes, proxies, relinking, moves and deletes. Deleting a folder or clip that is a timeline needs `allowTimelines`, because Resolve deletes the timeline too.
- Projects and interchange (25 tools): projects (create, delete, archive, restore, import, and export); project folders (open, create, and delete); project presets; render presets; timeline imports (timeline files, AAF and DRT); media pool folder export and import; database information.
- Fusion and audio (15 tools): Fusion compositions on timeline items, Fusion clips, render cache, audio analysis and normalization, audio mapping of clips and items, and Auto Sync Audio.
- Pages: the write tools open the page of their feature (Edit, Color, Media, Fusion, Fairlight, or Deliver) and leave it open. Reads, project tools, and tools that only write a file do not switch pages. The timeline tools make their timeline the current one, so the change shows.
- Transport: Windows fixes for the file lock, process check, and request path length, a re-read of `Fusion.prefs` that no longer misses answers, and request folders that stay for 30 seconds, which stopped a Resolve 21.2 crash.
- Bridge and stop script report version 1.0.0. The protocol did not change.

## 0.2.0 — 2026-10-31

- Claude Code plugin: the repository is now its own plugin marketplace. `/plugin marketplace add kingjamesch/davinci-resolve-mcp` then `/plugin install davinci-resolve@davinci-resolve-mcp` registers the `davinci` MCP server without cloning.
- Bundled skill `davinci-resolve` with the measured Resolve conventions (frame spaces, marker rules, Lua idioms, Studio-only traps) so Claude drives Resolve correctly from the first call.
- `/davinci-resolve:setup` command that copies the Lua bridge into Resolve's Scripts folder from inside Claude Code.
- Bridge and stop script report version 0.2.0 (no protocol change; a 0.1.0 bridge keeps working).
- Listed on the MCP Registry as `io.github.kingjamesch/davinci-resolve-mcp` (metadata-only `server.json`).

## 0.1.0 — 2026-10-31

Initial release.

- Lua bridge (`Claude_MCP_Bridge`) that runs inside DaVinci Resolve 21.1 and answers requests through `Fusion.prefs`.
- Stop script (`Claude_MCP_Bridge_Stop`).
- Python stdio MCP server named `davinci`, standard library only, Python 3.9 compatible.
- 33 tools: 13 read tools, 19 write tools and the open-ended `run_lua`.
- Destructive tools require `confirm: true`. Responses are size-capped.
- `scripting_api_docs` searches Blackmagic's shipped scripting API reference.
- Installer (`install.sh`) with `--no-claude`, `--claude-desktop`, `--check` and `--uninstall [--purge]`, plus `uninstall.sh`.
- Generated tool reference in `docs/TOOLS.md`.
- Unit tests, an offline bridge round-trip test, and a contract test for the tool list.
