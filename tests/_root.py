"""Where the tests find the plugin they test.

The repository root is the nearest folder, starting from this one and going up, that holds
plugin/.claude-plugin/plugin.json; the root is found by that file, not by a fixed number of levels.
"""
from pathlib import Path

TESTS = Path(__file__).resolve().parent
DATA = TESTS / "data"


def repository_root(start=TESTS):
    for folder in (start, *start.parents):
        if (folder / "plugin" / ".claude-plugin" / "plugin.json").is_file():
            return folder
    raise RuntimeError(f"no folder above {start} holds plugin/.claude-plugin/plugin.json")


ROOT = repository_root()
PLUGIN = ROOT / "plugin"
