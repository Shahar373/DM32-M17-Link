# SPDX-License-Identifier: MIT
"""Write SHA256SUMS for the installer and the portable zip (`sha256sum -c` format). The files are not signed: a sum
shows that a download is the file the build produced, not who built it."""
import hashlib
import os
import sys

NAMES = ("M17LinkStudio-Setup.exe", "M17LinkStudio-portable.zip")


def main(folder: str) -> int:
    lines = []
    for name in NAMES:
        h = hashlib.sha256()
        with open(os.path.join(folder, name), "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        lines.append(f"{h.hexdigest()}  {name}\n")
    with open(os.path.join(folder, "SHA256SUMS"), "w", encoding="ascii", newline="\n") as f:
        f.writelines(lines)
    print("".join(lines), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
