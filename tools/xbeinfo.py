#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Show the headers of an XBE program and check its section digests.

  xbeinfo.py XBE...

The exit status is 1 if an XBE is bad or a section digest is wrong.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xbelib  # noqa: E402

FLAG_NAMES = ((xbelib.SEC_WRITABLE, "W"), (xbelib.SEC_PRELOAD, "P"),
              (xbelib.SEC_EXECUTABLE, "X"), (xbelib.SEC_INSERTED_FILE, "I"),
              (xbelib.SEC_HEAD_PAGE_READONLY, "H"),
              (xbelib.SEC_TAIL_PAGE_READONLY, "T"))


def show(path):
    """Print the headers of the XBE at PATH. Return False if it is bad."""
    with open(path, "rb") as f:
        xbe = xbelib.XbeImage(f.read())
    h = xbe.header
    print("%s:" % path)
    print("  title          %s (ID 0x%08X, version %d)" %
          (xbe.title, xbe.title_id, xbe.version))
    print("  keys           %s" % xbe.keys)
    print("  entry point    0x%08X" % xbe.entry)
    print("  kernel thunk   0x%08X" % xbe.kernel_thunk)
    print("  image size     0x%X (headers 0x%X)" %
          (h["size_of_image"], h["size_of_headers"]))
    print("  stack size     0x%X" % h["stack_size"])
    print("  TLS            0x%08X" % h["tls"])
    print("  media 0x%08X  region 0x%08X" % (xbe.media, xbe.region))
    print("  sections:")
    for s in xbe.sections:
        flags = "".join(c if s.flags & b else "-" for b, c in FLAG_NAMES)
        print("    %-8s %s  0x%08X 0x%06X  raw 0x%06X @0x%06X" %
              (s.name, flags, s.vaddr, s.vsize, s.raw_size, s.raw_off))
    imports = xbe.kernel_imports()
    print("  kernel imports (%d): %s" %
          (len(imports), " ".join(str(i) for i in imports)))
    bad = xbe.check_digests()
    for name in bad:
        print("  error: the digest of section %s is wrong" % name)
    return not bad


def main():
    """Show each XBE on the command line."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xbe", nargs="+")
    ok = True
    for path in ap.parse_args().xbe:
        try:
            ok = show(path) and ok
        except (xbelib.FormatError, OSError) as e:
            print("xbeinfo: %s: %s" % (path, e), file=sys.stderr)
            ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
