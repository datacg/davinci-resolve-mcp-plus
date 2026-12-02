# Windows port

Port of the Lua-bridge MCP for DaVinci Resolve to Windows, tested on Resolve 21.2.0.6 (free edition), Windows 11.

## What changed from upstream

- `transport.py`: `fcntl.flock` replaced by `msvcrt.locking`. `os.kill(pid, 0)` replaced by `OpenProcess`/`GetExitCodeProcess`, because on Windows `os.kill` terminates the process. The default state dir is `~\mcp\resolve-mcp\state`, never `%TEMP%`. `CHUNK_BYTES` is 48, so request paths stay under MAX_PATH.
- `prefs.py`: Fusion profiles live in `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Profiles`.
- `docs.py`: the scripting reference lives in `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting`.
- `tools/status.py`: checks for `Resolve.exe` with `tasklist` instead of `pgrep`.
- `bridge/Claude_MCP_Bridge.lua`: keeps the separator of the stamped state dir. On Windows, `MediaStorage:GetSubFolderList` returns nothing for `/`-separated paths, even though `bmd.fileexists` accepts them.
- `install_windows.py`: the new installer.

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
