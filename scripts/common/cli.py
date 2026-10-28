"""Argument handling for scripts run via ``blender --python``."""

import sys


def script_argv():
    # Blender swallows its own argv, so only the arguments after "--" belong to the script.
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
