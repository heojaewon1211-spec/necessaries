"""Runs the bundled copy of Ground (lang/groundlang), so the plugin needs no installation."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from groundlang.start import entry  # noqa: E402

if __name__ == "__main__":
    entry()
