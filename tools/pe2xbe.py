#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Make an XBE program of the Xbox from a PE program.

Link the PE program at base address 0x10000, with no relocations, and
import only from xboxkrnl.exe through libxboxkrnl.a. The xbox.cfg config
file does this.

  pe2xbe.py [-t TITLE] [--title-id ID] [--debug] PE -o XBE
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xbelib  # noqa: E402


def main():
    """Parse the command line, convert the program and write the XBE."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pe", help="the PE program")
    ap.add_argument("-o", "--output", required=True, help="the XBE program")
    ap.add_argument("-t", "--title", help="the title (default: the name of "
                    "the output file)")
    ap.add_argument("--title-id", type=lambda s: int(s, 0),
                    help="the title ID (default: 'CR' and a CRC of the title)")
    ap.add_argument("--version", type=lambda s: int(s, 0), default=1,
                    help="the version of the title (default: 1)")
    ap.add_argument("--debug", action="store_true",
                    help="use the keys of debug kernels (development kits)")
    ap.add_argument("--timestamp", type=int,
                    help="the time stamp (default: now; set it for "
                    "reproducible output)")
    args = ap.parse_args()
    title = args.title or os.path.splitext(os.path.basename(args.output))[0]
    opts = xbelib.XbeOptions(
        title=title, title_id=args.title_id, version=args.version,
        keys="debug" if args.debug else "retail",
        path="\\Device\\Harddisk0\\Partition1\\" + os.path.basename(
            args.output), timestamp=args.timestamp)
    try:
        with open(args.pe, "rb") as f:
            pe = xbelib.PeImage(f.read())
        data = xbelib.XbeWriter(pe, opts).build()
    except (xbelib.FormatError, OSError) as e:
        sys.exit("pe2xbe: %s: %s" % (args.pe, e))
    with open(args.output, "wb") as f:
        f.write(data)


if __name__ == "__main__":
    main()
