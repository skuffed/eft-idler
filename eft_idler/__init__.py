"""EFT Idler - keeps Escape from Tarkov open in the hideout and checks it is still connected."""
import sys
from pathlib import Path

__version__ = "1.1.0"

# Use the bundled libraries (made by tools/make_portable.py) when they are present.
_LIBS = Path(__file__).resolve().parent.parent / "libs"
if _LIBS.is_dir() and str(_LIBS) not in sys.path:
    sys.path.insert(0, str(_LIBS))
