"""The platform code picks the macOS or the Windows path. Each platform is checked in a fresh Python process,
with os.name set before the package loads; on the other platform, a stand-in records the fcntl calls."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROBE = r'''
import json, os, sys, types
import random, re, shutil, subprocess, tempfile, threading, time  # the standard library loads as usual
os.name = %(osname)r
calls = []
if os.name != "nt" and "fcntl" not in sys.modules:
    try:
        import fcntl
    except ImportError:
        fcntl = types.ModuleType("fcntl")
        fcntl.LOCK_EX, fcntl.LOCK_NB, fcntl.LOCK_UN = 2, 4, 8
        fcntl.flock = lambda fd, op: calls.append(op)
        sys.modules["fcntl"] = fcntl
sys.path.insert(0, %(root)r)
from davinci_mcp import prefs, docs, transport
from davinci_mcp.tools import status
out = {"profiles": prefs.PROFILES_DIR, "docs": docs.DOCS_DIR, "state": transport.STATE_DIR_DEFAULT,
       "chunk": transport.CHUNK_BYTES, "process": status._RESOLVE_PROCESS}
native = (os.name == "nt") == (sys.platform == "win32")
if native:  # never os.kill on Windows: it would end the process
    out["pid_alive"] = transport._pid_alive(os.getpid())
if native or calls is not None and "fcntl" in sys.modules and not hasattr(sys.modules["fcntl"], "__file__"):
    d = tempfile.mkdtemp()
    client = transport.BridgeClient(state_dir=d, log=lambda line: None)
    with client._process_lock(client):
        pass
    out["lock_ok"] = True
out["flock_calls"] = calls
print(json.dumps(out))
'''


def probe(osname):
    env = dict(os.environ)
    env.pop("DAVINCI_MCP_STATE_DIR", None)
    res = subprocess.run([sys.executable, "-I", "-c", PROBE % {"osname": osname, "root": ROOT}],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, env=env, timeout=60)
    if res.returncode != 0:
        raise AssertionError(res.stderr)
    return json.loads(res.stdout)


class PlatformTest(unittest.TestCase):
    def test_macos_paths(self):
        out = probe("posix")
        self.assertTrue(out["profiles"].replace("\\", "/").endswith(
            "Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Profiles"))
        self.assertEqual(out["docs"], "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
        self.assertTrue(out["state"].replace("\\", "/").endswith(
            "Library/Application Support/Blackmagic Design/DaVinci Resolve/ClaudeMCP"))
        self.assertEqual(out["chunk"], 120)
        self.assertEqual(out["process"], "DaVinci Resolve.app/Contents/MacOS/Resolve")
        self.assertTrue(out["lock_ok"])
        if sys.platform != "win32":
            self.assertTrue(out["pid_alive"])
        else:  # the stand-in fcntl saw a lock and an unlock
            self.assertEqual(out["flock_calls"], [2 | 4, 8])

    @unittest.skipUnless(sys.platform == "win32", "the Windows branch needs msvcrt and kernel32")
    def test_windows_paths(self):
        out = probe("nt")
        self.assertTrue(out["profiles"].endswith(os.path.join("DaVinci Resolve", "Support", "Fusion", "Profiles")))
        self.assertTrue(out["docs"].endswith(os.path.join("DaVinci Resolve", "Support", "Developer", "Scripting")))
        self.assertTrue(out["state"].endswith(os.path.join("mcp", "resolve-mcp", "state")))
        self.assertEqual(out["chunk"], 48)
        self.assertEqual(out["process"], "Resolve.exe")
        self.assertTrue(out["pid_alive"])
        self.assertTrue(out["lock_ok"])


if __name__ == "__main__":
    unittest.main()
