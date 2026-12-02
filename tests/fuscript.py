"""Where fuscript lives: the Lua compile and bridge tests run when it is installed and are skipped otherwise."""
import os

FUSCRIPTS = (
    "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fuscript",
    r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fuscript.exe",
)
FUSCRIPT = next((p for p in FUSCRIPTS if os.path.exists(p)), None)
