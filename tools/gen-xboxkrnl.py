#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Make the Xbox kernel declarations and import library definition.

Read kernel/xboxkrnl.spec. Write include/xboxkrnl/exports.h and
kernel/xboxkrnl.def. The output is the same each time for the same input,
so the check workflow can compare it with the files in the repository.

  gen-xboxkrnl.py [--header FILE] [--def FILE] [SPEC]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kernelspec import read_spec  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_header(exports, path):
    """Write the declarations of EXPORTS to the header at PATH."""
    out = [
        "/* SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */",
        "/* Copyright (c) 2026 clang-retro contributors */",
        "/*",
        " * The exports of the Xbox kernel. tools/gen-xboxkrnl.py writes this",
        " * file from kernel/xboxkrnl.spec: do not edit it. Include",
        " * <xboxkrnl/xboxkrnl.h>, not this file.",
        " */",
        "#ifndef XBOXKRNL_EXPORTS_H",
        "#define XBOXKRNL_EXPORTS_H",
        "",
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "",
    ]
    for e in exports:
        out.append("/* %d */ %s" % (e.ordinal, e.c_declaration()))
    out += ["", "#ifdef __cplusplus", "}", "#endif", "",
            "#endif /* XBOXKRNL_EXPORTS_H */", ""]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))


def write_def(exports, path):
    """Write the import library definition of EXPORTS to PATH."""
    out = [
        "; SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception",
        "; Copyright (c) 2026 clang-retro contributors",
        "; The exports of the Xbox kernel, imported by ordinal only.",
        "; tools/gen-xboxkrnl.py writes this file from kernel/xboxkrnl.spec.",
        "LIBRARY xboxkrnl.exe",
        "EXPORTS",
    ]
    for e in exports:
        data = " DATA" if e.kind == "data" else ""
        out.append("  %-44s @%d NONAME%s" % (e.def_name(), e.ordinal, data))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def main():
    """Parse the command line and write the requested files."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", nargs="?",
                    default=os.path.join(ROOT, "kernel", "xboxkrnl.spec"))
    ap.add_argument("--header", default=os.path.join(
        ROOT, "include", "xboxkrnl", "exports.h"))
    ap.add_argument("--def", dest="deffile", default=os.path.join(
        ROOT, "kernel", "xboxkrnl.def"))
    args = ap.parse_args()
    exports = read_spec(args.spec)
    write_header(exports, args.header)
    write_def(exports, args.deffile)


if __name__ == "__main__":
    main()
