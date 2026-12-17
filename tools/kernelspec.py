# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Read kernel/xboxkrnl.spec, the list of the Xbox kernel exports.

gen-xboxkrnl.py and xbe-run.py use this module.
"""

import os
import re
import sys

SPEC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), "kernel", "xboxkrnl.spec")

# The parameter types that use 8 bytes on the stack. All other types use
# 4 bytes (the i386 stack slot size).
WIDE_TYPES = {"LARGE_INTEGER", "ULARGE_INTEGER", "LONGLONG", "ULONGLONG"}

SPEC_LINE = re.compile(r"^(\d+)\s+(stdcall|fastcall|cdecl|data)\s+(.+)$")
FUNC_DECL = re.compile(r"^(.+?)\b(\w+)\((.*)\)$")
DATA_DECL = re.compile(r"^(.+?)\b(\w+)(\[[^\]]+\])?$")


class Export:
    """Hold one export of the kernel: its ordinal, kind and declaration."""

    def __init__(self, ordinal, kind, decl):
        """Parse the declaration DECL of an export of kind KIND."""
        self.ordinal = ordinal
        self.kind = kind
        self.decl = decl
        if kind == "data":
            m = DATA_DECL.match(decl)
            if not m:
                raise ValueError("bad data declaration: " + decl)
            self.type = m.group(1).strip()
            self.name = m.group(2)
            self.array = m.group(3) or ""
            self.params = []
        else:
            m = FUNC_DECL.match(decl)
            if not m:
                raise ValueError("bad function declaration: " + decl)
            self.type = m.group(1).strip()
            self.name = m.group(2)
            self.array = ""
            args = m.group(3).strip()
            self.params = [] if args == "VOID" else [
                a.strip() for a in args.split(",")]

    def arg_bytes(self):
        """Return the number of bytes of arguments on the stack."""
        size = 0
        for p in self.params:
            if p == "...":
                continue
            words = p.replace("*", " * ").split()
            # The type is all of the words but the parameter name.
            ptype = words[:-1] if len(words) > 1 else words
            wide = len(ptype) == 1 and ptype[0] in WIDE_TYPES
            size += 8 if wide else 4
        return size

    def def_name(self):
        """Return the name for the .def file, decorated as clang does."""
        if self.kind == "stdcall":
            return "%s@%d" % (self.name, self.arg_bytes())
        if self.kind == "fastcall":
            return "@%s@%d" % (self.name, self.arg_bytes())
        return self.name

    def c_declaration(self):
        """Return the C declaration for exports.h."""
        if self.kind == "data":
            return "XBOXAPI_DATA %s %s%s;" % (self.type, self.name, self.array)
        conv = {"stdcall": "NTAPI", "fastcall": "FASTCALL",
                "cdecl": "__cdecl"}[self.kind]
        params = ", ".join(self.params) if self.params else "VOID"
        return "XBOXAPI %s %s %s(%s);" % (self.type, conv, self.name, params)


def read_spec(path=SPEC):
    """Read the spec file at PATH and return its exports in order."""
    exports = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = SPEC_LINE.match(line)
            if not m:
                sys.exit("%s:%d: bad line" % (path, n))
            exports.append(Export(int(m.group(1)), m.group(2), m.group(3)))
    ordinals = [e.ordinal for e in exports]
    if ordinals != sorted(set(ordinals)):
        sys.exit("%s: the ordinals must increase and be unique" % path)
    return exports
