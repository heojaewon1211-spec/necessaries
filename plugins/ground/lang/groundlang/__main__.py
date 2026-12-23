import os
import sys

if sys.path and sys.path[0] in ("", os.getcwd()):
    del sys.path[0]  # `python -m` would otherwise take json.py and others from the folder it is started in
from .start import entry  # noqa: E402

entry()
