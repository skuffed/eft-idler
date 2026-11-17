"""Check that a built program folder carries every DLL it needs.

    python tools\\check_deps.py "dist\\EFT Idler"

Reads the import tables of every .exe/.dll/.pyd in the folder. Each DLL they need must be
either inside the folder or a part of Windows itself. Visual C++ runtime DLLs (msvcp140,
vcruntime140...) are NOT part of Windows - a PC without the VC++ redistributable lacks them -
so they must be in the folder. Exit code 1 and a list if anything is missing.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pefile

SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
# Present in System32 here only because some program installed them; not guaranteed elsewhere.
REDISTRIBUTABLE = re.compile(r"^(msvcp\d|vcruntime|concrt|vcomp|vccorlib|mfc|msvcr\d|d3dx|xinput1_[0-3]|"
                             r"d3dcompiler_(?!47)|python\d|libssl|libcrypto|libffi)", re.I)


def imports_of(path: Path) -> set[str]:
    try:
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
    except pefile.PEFormatError:
        return set()
    names = set()
    for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
        for entry in getattr(pe, attr, []):
            names.add(entry.dll.decode("ascii", "replace").lower())
    pe.close()
    return names


def main(folder: Path) -> int:
    files = [p for p in folder.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    bundled = {p.name.lower() for p in files}
    problems: dict[str, list[str]] = {}
    for f in files:
        for dll in imports_of(f):
            if dll in bundled or dll.startswith(("api-ms-win-", "ext-ms-")):
                continue
            in_windows = (SYSTEM32 / dll).exists()
            if in_windows and not REDISTRIBUTABLE.match(dll):
                continue
            reason = "Visual C++ / redistributable, not part of Windows" if in_windows else "not found anywhere"
            problems.setdefault(f"{dll}  ({reason})", []).append(str(f.relative_to(folder)))
    print(f"Checked {len(files)} files in {folder}")
    if not problems:
        print("OK: every DLL needed is either in the folder or part of Windows.")
        return 0
    print("MISSING:")
    for dll, users in sorted(problems.items()):
        print(f"  {dll}\n      needed by: {', '.join(sorted(set(users))[:4])}")
    return 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
