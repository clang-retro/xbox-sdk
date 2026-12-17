# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Read PE programs, and read and write XBE programs of the Xbox.

pe2xbe.py, xbeinfo.py and xbe-run.py use this module. The XBE format is
as xboxdevwiki.net records it (https://xboxdevwiki.net/Xbe).
"""

import hashlib
import struct
import time
import zlib

XBE_MAGIC = b"XBEH"
XBE_BASE = 0x00010000
IMAGE_HEADER_SIZE = 0x178
CERTIFICATE_SIZE = 0x1D0
SECTION_HEADER_SIZE = 0x38
LIBRARY_VERSION_SIZE = 0x10

# The XOR keys of the entry point and the kernel thunk address.
KEYS = {
    "retail": (0xA8FC57AB, 0x5B6D40B6),
    "debug": (0x94859D4B, 0xEFB1F152),
}

# Section flags.
SEC_WRITABLE = 0x01
SEC_PRELOAD = 0x02
SEC_EXECUTABLE = 0x04
SEC_INSERTED_FILE = 0x08
SEC_HEAD_PAGE_READONLY = 0x10
SEC_TAIL_PAGE_READONLY = 0x20

# Allowed media of the certificate.
MEDIA_HARD_DISK = 0x00000001
MEDIA_DVD_X2 = 0x00000002
MEDIA_DVD_CD = 0x00000004
MEDIA_CD = 0x00000008
MEDIA_DVD_5_RO = 0x00000010
MEDIA_DVD_9_RO = 0x00000020
MEDIA_DVD_5_RW = 0x00000040
MEDIA_DVD_9_RW = 0x00000080
MEDIA_NONSECURE_HARD_DISK = 0x40000000
MEDIA_NONSECURE_MODE = 0x80000000
MEDIA_ALL = 0xC00000FF

# Game regions of the certificate.
REGION_NA = 0x00000001
REGION_JAPAN = 0x00000002
REGION_REST_OF_WORLD = 0x00000004
REGION_MANUFACTURING = 0x80000000
REGION_ALL = 0x80000007

# The image header fields after the magic and the signature, in order.
HEADER_FIELDS = (
    "base", "size_of_headers", "size_of_image", "size_of_image_header",
    "time_date", "certificate", "number_of_sections", "section_headers",
    "init_flags", "entry_point", "tls", "stack_size", "pe_heap_reserve",
    "pe_heap_commit", "pe_base", "pe_size_of_image", "pe_checksum",
    "pe_time_date", "debug_pathname", "debug_filename",
    "debug_unicode_filename", "kernel_thunk", "non_kernel_import_dir",
    "number_of_library_versions", "library_versions",
    "kernel_library_version", "xapi_library_version", "logo_bitmap",
    "logo_bitmap_size")

# The PE section flags that pe2xbe uses.
IMAGE_SCN_CNT_UNINITIALIZED_DATA = 0x00000080
IMAGE_SCN_MEM_DISCARDABLE = 0x02000000
IMAGE_SCN_MEM_EXECUTE = 0x20000000
IMAGE_SCN_MEM_WRITE = 0x80000000


class FormatError(Exception):
    """Report a file that this module cannot read or convert."""


def align(value, alignment):
    """Return VALUE rounded up to a multiple of ALIGNMENT."""
    return (value + alignment - 1) & ~(alignment - 1)


def cstring(data, offset):
    """Return the NUL-terminated byte string at OFFSET in DATA."""
    end = data.index(b"\0", offset)
    return data[offset:end]


class PeSection:
    """Hold one section of a PE program."""

    def __init__(self, name, vaddr, vsize, data, flags):
        """Keep the name, the RVA, the sizes, the data and the flags."""
        self.name = name
        self.vaddr = vaddr
        self.vsize = vsize
        self.data = data
        self.flags = flags


class PeImage:
    """Read the parts of a 32-bit x86 PE program that an XBE needs."""

    def __init__(self, data):
        """Parse the PE program in DATA. Raise FormatError if it is bad."""
        self.data = data
        if data[:2] != b"MZ":
            raise FormatError("not a PE program (no MZ header)")
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise FormatError("not a PE program (no PE signature)")
        (machine, nsect, self.time_date, _, _, opt_size,
         _) = struct.unpack_from("<HHIIIHH", data, pe + 4)
        if machine != 0x14C:
            raise FormatError("not an i386 program (machine 0x%x)" % machine)
        opt = pe + 24
        if struct.unpack_from("<H", data, opt)[0] != 0x10B:
            raise FormatError("not a PE32 program")
        self.entry = struct.unpack_from("<I", data, opt + 16)[0]
        (self.image_base, self.section_alignment, _) = struct.unpack_from(
            "<III", data, opt + 28)
        (self.size_of_image, self.size_of_headers,
         self.checksum) = struct.unpack_from("<III", data, opt + 56)
        (self.stack_reserve, _, self.heap_reserve,
         self.heap_commit) = struct.unpack_from("<IIII", data, opt + 72)
        ndirs = struct.unpack_from("<I", data, opt + 92)[0]
        self.dirs = [struct.unpack_from("<II", data, opt + 96 + 8 * i)
                     for i in range(min(ndirs, 16))]
        self.sections = []
        sh = opt + opt_size
        for i in range(nsect):
            (name, vsize, vaddr, rawsize, rawptr, _, _, _, _,
             flags) = struct.unpack_from("<8sIIIIIIHHI", data, sh + 40 * i)
            name = name.rstrip(b"\0").decode("ascii", "replace")
            raw = b"" if flags & IMAGE_SCN_CNT_UNINITIALIZED_DATA else \
                data[rawptr:rawptr + min(rawsize, vsize or rawsize)]
            self.sections.append(PeSection(name, vaddr, vsize or rawsize,
                                           raw, flags))

    def directory(self, index):
        """Return the (RVA, size) of data directory INDEX, or (0, 0)."""
        return self.dirs[index] if index < len(self.dirs) else (0, 0)

    def read(self, rva, size):
        """Return SIZE bytes at RVA, with zeros past the raw data."""
        for s in self.sections:
            if s.vaddr <= rva < s.vaddr + s.vsize:
                off = rva - s.vaddr
                out = s.data[off:off + size]
                return out + b"\0" * (size - len(out))
        raise FormatError("RVA 0x%x is not in a section" % rva)

    def read_u32(self, rva):
        """Return the 32-bit value at RVA."""
        return struct.unpack("<I", self.read(rva, 4))[0]

    def read_cstring(self, rva):
        """Return the NUL-terminated string at RVA."""
        out = b""
        while True:
            c = self.read(rva + len(out), 1)
            if c == b"\0":
                return out
            out += c

    def imports(self):
        """Return a list of (dll, iat_rva, [(ordinal or name), ...])."""
        rva, size = self.directory(1)
        result = []
        if not rva:
            return result
        while True:
            (ilt, _, _, name, iat) = struct.unpack(
                "<IIIII", self.read(rva, 20))
            if not (ilt or name or iat):
                return result
            dll = self.read_cstring(name).decode("ascii")
            entries = []
            p = ilt or iat
            while True:
                v = self.read_u32(p)
                if not v:
                    break
                if v & 0x80000000:
                    entries.append(v & 0xFFFF)
                else:
                    entries.append(self.read_cstring(v + 2).decode("ascii"))
                p += 4
            result.append((dll, iat, entries))
            rva += 20


def title_id_for(name):
    """Return a title ID for the title NAME: "CR" and 16 bits of its CRC."""
    return 0x43520000 | (zlib.crc32(name.encode("utf-8")) & 0xFFFF)


class XbeOptions:
    """Hold the choices for an XBE that are not in the PE program."""

    def __init__(self, title="", title_id=None, version=1, keys="retail",
                 media=MEDIA_ALL, region=REGION_ALL, ratings=0xFFFFFFFF,
                 init_flags=0, path="", timestamp=None):
        """Keep the title, the certificate values and the key set."""
        self.title = title
        self.title_id = title_id if title_id is not None else \
            title_id_for(title)
        self.version = version
        self.keys = keys
        self.media = media
        self.region = region
        self.ratings = ratings
        self.init_flags = init_flags
        self.path = path
        self.timestamp = timestamp


class XbeWriter:
    """Make an XBE program from a PE program linked for the Xbox."""

    def __init__(self, pe, options):
        """Keep the PE image PE and the XbeOptions OPTIONS."""
        self.pe = pe
        self.opt = options

    def kernel_thunk(self):
        """Return the RVA of the kernel thunk table, or raise FormatError.

        The program can import only from xboxkrnl.exe, and only by
        ordinal: the IAT then holds 0x80000000 | ordinal in each entry,
        which is the form that the kernel loader expects.
        """
        imports = self.pe.imports()
        if not imports:
            return None
        bad = [d for d, _, _ in imports if d.lower() != "xboxkrnl.exe"]
        if bad:
            raise FormatError("the program imports from %s; an XBE can "
                              "import only from xboxkrnl.exe" %
                              ", ".join(bad))
        if len(imports) > 1:
            raise FormatError("xboxkrnl.exe has more than one import table")
        dll, iat, entries = imports[0]
        names = [e for e in entries if not isinstance(e, int)]
        if names:
            raise FormatError("imports by name from xboxkrnl.exe: %s "
                              "(link with libxboxkrnl.a)" %
                              ", ".join(names))
        return iat

    def sections(self):
        """Return the PE sections that go into the XBE."""
        out = []
        for s in self.pe.sections:
            if s.flags & IMAGE_SCN_MEM_DISCARDABLE or not s.vsize:
                continue
            out.append(s)
        if not out:
            raise FormatError("the program has no sections")
        return out

    def build(self):
        """Return the bytes of the XBE program."""
        pe, opt = self.pe, self.opt
        if pe.image_base != XBE_BASE:
            raise FormatError("the image base is 0x%x; link the program "
                              "at 0x%x" % (pe.image_base, XBE_BASE))
        if pe.directory(5)[1] and any(
                s.name == ".reloc" and not s.flags & IMAGE_SCN_MEM_DISCARDABLE
                for s in pe.sections):
            raise FormatError("the program has a .reloc section that is "
                              "not discardable")
        secs = self.sections()
        thunk = self.kernel_thunk()
        ep_key, kt_key = KEYS[opt.keys]
        stamp = int(time.time()) if opt.timestamp is None else opt.timestamp

        # The layout of the headers, from the base address up.
        cert_off = IMAGE_HEADER_SIZE
        sh_off = cert_off + CERTIFICATE_SIZE
        names_off = sh_off + SECTION_HEADER_SIZE * len(secs)
        names = b""
        name_offsets = []
        for s in secs:
            name_offsets.append(names_off + len(names))
            names += s.name.encode("ascii") + b"\0"
        refs_off = align(names_off + len(names), 2)
        refs_size = 2 * (len(secs) + 1)
        lib_off = align(refs_off + refs_size, 4)
        lib = struct.pack("<8sHHHH", b"CLANGRTO", 0, 0, 0, 0)
        path = (opt.path or (opt.title or "default") + ".xbe").encode(
            "ascii", "replace")
        fname = path.replace(b"/", b"\\").split(b"\\")[-1]
        uname_off = align(lib_off + len(lib), 2)
        uname = fname.decode("ascii").encode("utf-16-le") + b"\0\0"
        path_off = uname_off + len(uname)
        fname_off = path_off + len(path) - len(fname)
        headers_size = align(path_off + len(path) + 1, 4)
        first = min(s.vaddr for s in secs)
        if headers_size > first:
            raise FormatError("the XBE headers (0x%x bytes) do not fit "
                              "before the first section (RVA 0x%x)" %
                              (headers_size, first))

        image_size = align(max(s.vaddr + s.vsize for s in secs), 0x1000)
        tls_rva = pe.directory(9)[0]
        header = struct.pack(
            "<4s256s" + "I" * len(HEADER_FIELDS), XBE_MAGIC, b"\0" * 256,
            XBE_BASE, headers_size, image_size, IMAGE_HEADER_SIZE, stamp,
            XBE_BASE + cert_off, len(secs), XBE_BASE + sh_off,
            opt.init_flags, (XBE_BASE + pe.entry) ^ ep_key,
            XBE_BASE + tls_rva if tls_rva else 0, pe.stack_reserve,
            pe.heap_reserve, pe.heap_commit, pe.image_base, pe.size_of_image,
            pe.checksum, pe.time_date, XBE_BASE + path_off,
            XBE_BASE + fname_off, XBE_BASE + uname_off,
            ((XBE_BASE + thunk) if thunk is not None else 0) ^ kt_key, 0, 1,
            XBE_BASE + lib_off, 0, 0, 0, 0)
        assert len(header) == IMAGE_HEADER_SIZE

        title = opt.title.encode("utf-16-le")[:78]
        cert = struct.pack(
            "<III80s64sIIIII16s16s256s", CERTIFICATE_SIZE, stamp,
            opt.title_id, title, b"\0" * 64, opt.media, opt.region,
            opt.ratings, 0, opt.version, b"\0" * 16, b"\0" * 16, b"\0" * 256)
        assert len(cert) == CERTIFICATE_SIZE

        # The raw data of the sections follows the headers, each section
        # at a 4K boundary of the file.
        raw_off = align(headers_size, 0x1000)
        sheaders = b""
        body = b""
        for i, s in enumerate(secs):
            flags = SEC_PRELOAD
            if s.flags & IMAGE_SCN_MEM_WRITE:
                flags |= SEC_WRITABLE
            else:
                flags |= SEC_HEAD_PAGE_READONLY | SEC_TAIL_PAGE_READONLY
            if s.flags & IMAGE_SCN_MEM_EXECUTE:
                flags |= SEC_EXECUTABLE
            data = s.data
            off = raw_off + len(body) if data else 0
            digest = hashlib.sha1(struct.pack("<I", len(data)) + data).digest()
            sheaders += struct.pack(
                "<IIIIIIIII20s", flags, XBE_BASE + s.vaddr, s.vsize, off,
                len(data), XBE_BASE + name_offsets[i], 0,
                XBE_BASE + refs_off + 2 * i, XBE_BASE + refs_off + 2 * i + 2,
                digest)
            if data:
                body += data + b"\0" * (align(len(data), 0x1000) - len(data))

        head = (header + cert + sheaders + names).ljust(refs_off, b"\0")
        head += b"\0" * refs_size
        head = head.ljust(lib_off, b"\0") + lib
        head = head.ljust(uname_off, b"\0") + uname + path + b"\0"
        head = head.ljust(raw_off, b"\0")
        return head + body


class XbeSection:
    """Hold one section of an XBE program."""

    def __init__(self, name, flags, vaddr, vsize, raw_off, raw_size, digest):
        """Keep the fields of the section header."""
        self.name = name
        self.flags = flags
        self.vaddr = vaddr
        self.vsize = vsize
        self.raw_off = raw_off
        self.raw_size = raw_size
        self.digest = digest


class XbeImage:
    """Read an XBE program."""

    def __init__(self, data):
        """Parse the XBE program in DATA. Raise FormatError if it is bad."""
        self.data = data
        if data[:4] != XBE_MAGIC:
            raise FormatError("not an XBE program")
        values = struct.unpack_from("<" + "I" * len(HEADER_FIELDS), data,
                                    0x104)
        self.header = dict(zip(HEADER_FIELDS, values))
        h = self.header
        self.base = h["base"]
        c = self.offset(h["certificate"])
        (size, stamp, self.title_id, title, _, self.media, self.region,
         self.ratings, self.disk, self.version) = struct.unpack_from(
            "<III80s64sIIIII", data, c)
        self.title = title.decode("utf-16-le").split("\0")[0]
        self.sections = []
        for i in range(h["number_of_sections"]):
            (flags, vaddr, vsize, raw_off, raw_size, name, _, _, _,
             digest) = struct.unpack_from(
                "<IIIIIIIII20s", data,
                self.offset(h["section_headers"]) + SECTION_HEADER_SIZE * i)
            self.sections.append(XbeSection(
                cstring(data, self.offset(name)).decode("ascii", "replace"),
                flags, vaddr, vsize, raw_off, raw_size, digest))
        self.keys = self.find_keys()

    def offset(self, address):
        """Return the file offset of ADDRESS in the headers."""
        off = address - self.base
        if not 0 <= off < self.header["size_of_headers"]:
            raise FormatError("address 0x%x is not in the headers" % address)
        return off

    def find_keys(self):
        """Return the name of the key set that gives a valid entry point."""
        for name, (ep_key, _) in KEYS.items():
            ep = self.header["entry_point"] ^ ep_key
            if any(s.vaddr <= ep < s.vaddr + s.vsize for s in self.sections):
                return name
        raise FormatError("the entry point is not valid with a known key")

    @property
    def entry(self):
        """Return the entry point address."""
        return self.header["entry_point"] ^ KEYS[self.keys][0]

    @property
    def kernel_thunk(self):
        """Return the address of the kernel thunk table."""
        return self.header["kernel_thunk"] ^ KEYS[self.keys][1]

    def section_data(self, section):
        """Return the raw data of SECTION."""
        return self.data[section.raw_off:section.raw_off + section.raw_size]

    def check_digests(self):
        """Return the names of the sections whose SHA-1 digest is wrong."""
        bad = []
        for s in self.sections:
            data = self.section_data(s)
            d = hashlib.sha1(struct.pack("<I", len(data)) + data).digest()
            if d != s.digest:
                bad.append(s.name)
        return bad

    def read(self, address, size):
        """Return SIZE bytes at ADDRESS as the loader maps them."""
        if self.base <= address < self.base + self.header["size_of_headers"]:
            off = address - self.base
            return self.data[off:off + size]
        for s in self.sections:
            if s.vaddr <= address < s.vaddr + s.vsize:
                off = address - s.vaddr
                out = self.section_data(s)[off:off + size]
                return out + b"\0" * (size - len(out))
        raise FormatError("address 0x%x is not in the image" % address)

    def kernel_imports(self):
        """Return the ordinals in the kernel thunk table, in order."""
        out = []
        addr = self.kernel_thunk
        while True:
            v = struct.unpack("<I", self.read(addr, 4))[0]
            if not v:
                return out
            if not v & 0x80000000:
                raise FormatError("thunk entry 0x%x is not an ordinal" % v)
            out.append(v & 0x7FFFFFFF)
            addr += 4
