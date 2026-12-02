"""Windows installer for the DaVinci Resolve MCP bridge (stdlib only).

  python -I install_windows.py            install / update
  python -I install_windows.py --check    report what is installed
  python -I install_windows.py --uninstall

What it does:
  1. Copies server.py + davinci_mcp/ into a private runtime folder (default ~/mcp/resolve-mcp/app),
     so the running code is not in a folder other accounts can write to.
  2. Creates the private state folder (default ~/mcp/resolve-mcp/state/inbox). Never under %TEMP%.
  3. Stamps the state folder into Claude_MCP_Bridge.lua and writes it, plus the Stop script, to
     %APPDATA%/Blackmagic Design/DaVinci Resolve/Support/Fusion/Scripts/Utility.
It does not register the server with Claude; the README shows the entry to add.
"""
import os
import shutil
import sys

TOKEN = "@@STATE_DIR@@"
BRIDGE = "Claude_MCP_Bridge.lua"
STOP = "Claude_MCP_Bridge_Stop.lua"

HOME = os.path.expanduser("~")
APPDATA = os.environ.get("APPDATA") or os.path.join(HOME, "AppData", "Roaming")
SCRIPTS_UTILITY = os.path.join(APPDATA, "Blackmagic Design", "DaVinci Resolve", "Support",
                               "Fusion", "Scripts", "Utility")
RUNTIME_DIR = os.environ.get("DAVINCI_MCP_RUNTIME_DIR") or os.path.join(HOME, "mcp", "resolve-mcp", "app")
STATE_DIR = os.environ.get("DAVINCI_MCP_STATE_DIR") or os.path.join(HOME, "mcp", "resolve-mcp", "state")


def _lua_path(p):
    # Backslashes: Resolve's GetSubFolderList on Windows lists nothing for "/"-separated paths.
    return os.path.abspath(p).replace("/", "\\").rstrip("\\")


def install(repo):
    out = []
    # 1. runtime copy
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    dst_pkg = os.path.join(RUNTIME_DIR, "davinci_mcp")
    if os.path.isdir(dst_pkg):
        shutil.rmtree(dst_pkg)
    shutil.copytree(os.path.join(repo, "davinci_mcp"), dst_pkg,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(os.path.join(repo, "server.py"), os.path.join(RUNTIME_DIR, "server.py"))
    out.append("runtime   -> " + RUNTIME_DIR)
    # 2. state
    os.makedirs(os.path.join(STATE_DIR, "inbox"), exist_ok=True)
    out.append("state     -> " + STATE_DIR)
    # 3. bridge scripts
    with open(os.path.join(repo, "bridge", BRIDGE), "r", encoding="utf-8") as fh:
        src = fh.read()
    if src.count(TOKEN) != 1:
        raise RuntimeError("bridge source must contain %s exactly once" % TOKEN)
    if "]==]" in _lua_path(STATE_DIR):
        raise RuntimeError("state dir path cannot be stamped safely")
    os.makedirs(SCRIPTS_UTILITY, exist_ok=True)
    dest = os.path.join(SCRIPTS_UTILITY, BRIDGE)
    with open(dest, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(src.replace(TOKEN, _lua_path(STATE_DIR)))
    shutil.copyfile(os.path.join(repo, "bridge", STOP), os.path.join(SCRIPTS_UTILITY, STOP))
    out.append("bridge    -> " + SCRIPTS_UTILITY)
    return out


def check():
    bridge = os.path.join(SCRIPTS_UTILITY, BRIDGE)
    stamped = False
    if os.path.isfile(bridge):
        with open(bridge, "r", encoding="utf-8") as fh:
            stamped = _lua_path(STATE_DIR) in fh.read()
    return {
        "bridge_installed": os.path.isfile(bridge),
        "bridge_stamp_matches": stamped,
        "stop_script_present": os.path.isfile(os.path.join(SCRIPTS_UTILITY, STOP)),
        "runtime_server_present": os.path.isfile(os.path.join(RUNTIME_DIR, "server.py")),
        "inbox_present": os.path.isdir(os.path.join(STATE_DIR, "inbox")),
    }


def uninstall():
    out = []
    for name in (BRIDGE, STOP):
        p = os.path.join(SCRIPTS_UTILITY, name)
        if os.path.isfile(p):
            os.remove(p)
            out.append("removed " + p)
    return out


def main(argv):
    repo = os.path.dirname(os.path.abspath(__file__))
    if "--check" in argv:
        for k, v in check().items():
            print("%-24s %s" % (k, v))
    elif "--uninstall" in argv:
        print("\n".join(uninstall()) or "nothing to remove")
    else:
        print("\n".join(install(repo)))
        print("\nServer command: <python 3.9+> -I %s" % os.path.join(RUNTIME_DIR, "server.py"))
        print("Then restart DaVinci Resolve and click Workspace > Scripts > Claude_MCP_Bridge.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
