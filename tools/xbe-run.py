#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
"""Run an XBE program on an emulated CPU with a model of the Xbox kernel.

The script loads the XBE as the kernel does, runs its x86 code with the
Unicorn engine (pip install unicorn), and does the kernel calls itself:
debug output, memory, files, time and threads. It has no hardware (no
graphics, sound or controllers), and it uses no Microsoft files. The tests
use it to run programs without an Xbox or an emulator.

  xbe-run.py [--root DIR] [--timeout SECONDS] XBE

DbgPrint output goes to the standard output. The disk is the directory
DIR (default: a new temporary directory): \\Device\\Harddisk0\\Partition1
(the E: drive) is DIR, and the program runs from DIR/Apps/NAME (the D:
drive). The exit status is 0 when the program goes back to the dashboard
(HalReturnToFirmware), and 1 when it stops on an error.
"""

import argparse
import datetime
import fnmatch
import os
import shutil
import struct
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kernelspec  # noqa: E402
import xbelib  # noqa: E402

try:
    import unicorn
    from unicorn import x86_const as X
except ImportError:
    sys.exit("xbe-run: the unicorn module is necessary: pip install unicorn")

PAGE = 0x1000
STUB_BASE = 0x80010000   # one byte for each kernel function
DATA_BASE = 0x80020000   # the kernel variables
DATA_SIZE = 0x10000
THREAD_EXIT = STUB_BASE + 0x1000  # the return address of a thread
VM_BASE = 0x00800000     # NtAllocateVirtualMemory and stacks
VM_END = 0x04000000      # 64 MB, as on a retail Xbox
CONTIG_BASE = 0x83000000  # MmAllocateContiguousMemory
PERF_FREQUENCY = 733333333
NT_EPOCH = 116444736000000000

STATUS_SUCCESS = 0
STATUS_NO_MORE_FILES = 0x80000006
STATUS_BUFFER_OVERFLOW = 0x80000005
STATUS_TIMEOUT = 0x102
STATUS_MUTANT_NOT_OWNED = 0xC0000046
STATUS_END_OF_FILE = 0xC0000011
STATUS_NO_SUCH_FILE = 0xC000000F
STATUS_INVALID_HANDLE = 0xC0000008
STATUS_INVALID_PARAMETER = 0xC000000D
STATUS_NO_MEMORY = 0xC0000017
STATUS_OBJECT_NAME_NOT_FOUND = 0xC0000034
STATUS_OBJECT_NAME_COLLISION = 0xC0000035
STATUS_OBJECT_PATH_NOT_FOUND = 0xC000003A
STATUS_FILE_IS_A_DIRECTORY = 0xC00000BA
STATUS_NOT_A_DIRECTORY = 0xC0000103
STATUS_DIRECTORY_NOT_EMPTY = 0xC0000101
STATUS_ACCESS_DENIED = 0xC0000022
STATUS_NOT_IMPLEMENTED = 0xC0000002


class Stop(Exception):
    """Stop the program: KIND is "exit" or "error"."""

    def __init__(self, kind, message):
        """Keep the kind of the stop and its message."""
        super().__init__(message)
        self.kind = kind


class Thread:
    """Hold one thread: its saved CPU context and its state."""

    def __init__(self, handle, context):
        """Keep the handle and the saved context of a new thread."""
        self.handle = handle
        self.context = context
        self.done = False
        # None, or a function that returns a false value while the thread
        # waits. When it can run, the function returns True (the thread
        # gets the status that block() set) or the status of the wait.
        self.wait = None
        self.deadline = None  # The clock value at which a wait times out.
        self.kthread = 0  # The fake KTHREAD address (KeGetCurrentThread).
        self.stack = None  # (base, size) of its stack.
        self.start = None  # (EIP, ESP) of a thread that has not run.
        # Registers to set when the thread runs again: a register write in
        # a hook is not in the context that Unicorn saves.
        self.pending = {}


class Event:
    """Hold a kernel event: a notification (manual reset) event or a
    synchronization (auto-reset) event."""

    def __init__(self, auto_reset, state):
        """Keep the kind and the first state."""
        self.auto_reset = auto_reset
        self.state = state


class Mutant:
    """Hold a kernel mutant: its owner thread and how often it holds it."""

    def __init__(self):
        """Make a free mutant."""
        self.owner = None
        self.count = 0


class OpenFile:
    """Hold an open file or directory of the host."""

    def __init__(self, path, is_dir, fobj):
        """Keep the host path, the kind and the Python file object."""
        self.path = path
        self.is_dir = is_dir
        self.fobj = fobj
        self.delete_on_close = False
        self.entries = None  # The names of a directory, for its queries.
        self.next_entry = 0


def c_format(fmt, next_arg, read_string):
    """Format FMT as C printf does, taking 32-bit arguments from NEXT_ARG.

    NEXT_ARG(n) returns the next argument of n bytes. READ_STRING(addr,
    maxlen) returns the bytes of a C string.
    """
    out = []
    i = 0
    while i < len(fmt):
        c = fmt[i]
        if c != "%":
            out.append(c)
            i += 1
            continue
        i += 1
        flags = ""
        while i < len(fmt) and fmt[i] in "-+ #0":
            flags += fmt[i]
            i += 1
        width = ""
        if i < len(fmt) and fmt[i] == "*":
            width = str(struct.unpack("<i", next_arg(4))[0])
            i += 1
        while i < len(fmt) and fmt[i].isdigit():
            width += fmt[i]
            i += 1
        prec = None
        if i < len(fmt) and fmt[i] == ".":
            i += 1
            prec = ""
            if i < len(fmt) and fmt[i] == "*":
                prec = str(struct.unpack("<i", next_arg(4))[0])
                i += 1
            while i < len(fmt) and fmt[i].isdigit():
                prec += fmt[i]
                i += 1
            prec = prec or "0"
        size = 4
        while i < len(fmt) and fmt[i] in "hlLqjztI":
            if fmt[i:i + 3] == "I64":
                size = 8
                i += 3
                continue
            if fmt[i] in "Lqj" or fmt[i:i + 2] == "ll":
                size = 8
            i += 2 if fmt[i:i + 2] in ("ll", "hh") else 1
        if i >= len(fmt):
            break
        conv = fmt[i]
        i += 1
        spec = "%" + flags + width + ("." + prec if prec is not None else "")
        if conv == "%":
            out.append("%")
        elif conv in "di":
            v = int.from_bytes(next_arg(size), "little", signed=True)
            out.append((spec + "d") % v)
        elif conv in "uxXo":
            v = int.from_bytes(next_arg(size), "little")
            out.append((spec + conv.replace("u", "d")) % v)
        elif conv == "c":
            out.append((spec + "c") % chr(next_arg(4)[0]))
        elif conv == "p":
            out.append("0x%08x" % struct.unpack("<I", next_arg(4))[0])
        elif conv == "s":
            addr = struct.unpack("<I", next_arg(4))[0]
            n = int(prec) if prec is not None else 4096
            s = read_string(addr, n).decode("latin-1") if addr else "(null)"
            out.append((("%" + flags + width) + "s") % s)
        elif conv in "eEfFgG":
            v = struct.unpack("<d", next_arg(8))[0]
            out.append((spec + conv) % v)
        else:
            out.append("%" + conv)
    return "".join(out)


class Kernel:
    """Model the Xbox kernel calls that programs use, on a Unicorn CPU."""

    def __init__(self, xbe, root, image_name, out):
        """Load XBE into a new CPU, with the disk at the host path ROOT."""
        self.xbe = xbe
        self.root = root
        self.out = out
        self.uc = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        self.exports = {e.ordinal: e for e in kernelspec.read_spec()}
        self.handlers = {}
        for name in dir(self):
            if name.startswith("k_"):
                self.handlers[name[2:]] = getattr(self, name)
        self.handles = {}
        self.next_handle = 0x100
        self.links = {}
        self.vm_next = VM_BASE
        self.contig_next = CONTIG_BASE
        self.threads = []
        self.free_stacks = []  # (base, size) of the stacks of ended threads
        self.current = None
        self.clock = 0
        self.ticks = 0
        self.image_name = image_name
        self.trace = bool(os.environ.get("XBE_RUN_TRACE"))
        self.load()

    # Memory.

    def map(self, address, size):
        """Map SIZE bytes at ADDRESS (both multiples of the page size)."""
        self.uc.mem_map(address, size, unicorn.UC_PROT_ALL)

    def read(self, address, size):
        """Return SIZE bytes at ADDRESS."""
        return bytes(self.uc.mem_read(address, size))

    def write(self, address, data):
        """Write DATA at ADDRESS."""
        self.uc.mem_write(address, bytes(data))

    def u32(self, address):
        """Return the 32-bit value at ADDRESS."""
        return struct.unpack("<I", self.read(address, 4))[0]

    def put32(self, address, value):
        """Write the 32-bit VALUE at ADDRESS."""
        self.write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def cstring(self, address, maximum=4096):
        """Return the NUL-terminated string at ADDRESS."""
        out = b""
        while len(out) < maximum:
            chunk = self.read(address + len(out), 64)
            n = chunk.find(b"\0")
            if n >= 0:
                return (out + chunk[:n])[:maximum]
            out += chunk
        return out[:maximum]

    def ansi_string(self, address):
        """Return the text of the OBJECT_STRING at ADDRESS."""
        length, _, buf = struct.unpack("<HHI", self.read(address, 8))
        return self.read(buf, length).decode("latin-1") if length else ""

    def vm_alloc(self, size, top=False):
        """Map SIZE bytes of new memory and return their address."""
        size = xbelib.align(max(size, 1), 0x10000)
        if top:
            addr = self.contig_next
            self.contig_next += size
        else:
            addr = self.vm_next
            if addr + size > VM_END:
                return 0
            self.vm_next += size
        self.map(addr, size)
        return addr

    def load(self):
        """Map the XBE, the kernel stubs and the kernel variables."""
        xbe, h = self.xbe, self.xbe.header
        base = xbe.base
        self.map(base, xbelib.align(h["size_of_image"], PAGE))
        self.write(base, xbe.data[:h["size_of_headers"]])
        for s in xbe.sections:
            data = xbe.section_data(s)
            if data:
                self.write(s.vaddr, data)
        self.map(STUB_BASE, 0x2000)
        self.write(STUB_BASE, b"\xC3" * 0x2000)
        self.map(DATA_BASE, DATA_SIZE)
        self.data_next = DATA_BASE
        self.variables = {}
        # The kernel thunk table: an address for each import.
        addr = xbe.kernel_thunk
        while True:
            v = self.u32(addr)
            if not v:
                break
            ordinal = v & 0x7FFFFFFF
            e = self.exports.get(ordinal)
            if e is None:
                raise Stop("error", "import of unknown ordinal %d" % ordinal)
            if e.kind == "data":
                self.put32(addr, self.variable(e.name))
            else:
                self.put32(addr, STUB_BASE + ordinal)
            addr += 4
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self.on_stub, begin=STUB_BASE,
                         end=STUB_BASE + 0x1FFF)
        self.uc.hook_add(unicorn.UC_HOOK_MEM_INVALID, self.on_bad_memory)
        self.uc.hook_add(unicorn.UC_HOOK_INTR, self.on_interrupt)
        # SSE: CR4.OSFXSR and OSXMMEXCPT, CR0.MP and no CR0.EM.
        self.uc.reg_write(X.UC_X86_REG_CR4, 0x600)
        cr0 = self.uc.reg_read(X.UC_X86_REG_CR0)
        self.uc.reg_write(X.UC_X86_REG_CR0, (cr0 & ~4) | 2)

    def variable(self, name):
        """Return the address of the kernel variable NAME."""
        if name in self.variables:
            return self.variables[name]
        addr = self.data_next
        self.data_next += 0x400
        self.variables[name] = addr
        if name == "XeImageFileName":
            text = self.image_name.encode("latin-1")
            self.write(addr + 8, text + b"\0")
            self.write(addr, struct.pack("<HHI", len(text), len(text) + 1,
                                         addr + 8))
        elif name == "XboxKrnlVersion":
            self.write(addr, struct.pack("<HHHH", 1, 0, 5838, 1))
        elif name == "LaunchDataPage":
            self.put32(addr, 0)
        return addr

    # Threads.

    def new_thread(self, start, args, stack_size):
        """Make a thread that calls START with ARGS (stdcall) and return it.

        When START returns, the thread ends.
        """
        size = xbelib.align(stack_size, 0x10000)
        # Use again the stack of a thread that ended, if one is large
        # enough: the model has no NtFreeVirtualMemory.
        for i, (base, n) in enumerate(self.free_stacks):
            if n >= size:
                stack, size = self.free_stacks.pop(i)
                break
        else:
            stack = self.vm_alloc(size)
            if not stack:
                raise Stop("error", "no memory for the stack of a thread")
        sp = stack + size
        frame = struct.pack("<I", THREAD_EXIT) + b"".join(
            struct.pack("<I", a) for a in args)
        sp -= len(frame)
        sp &= ~0xF
        sp -= 4  # The return address goes below a 16-byte boundary.
        self.write(sp, frame)
        handle = self.new_handle("thread")
        # The thread gets its registers when it first runs.
        t = Thread(handle, None)
        t.kthread = 0xC0000000 + 0x200 * len(self.threads)
        t.start = (start, sp)
        t.stack = (stack, size)
        self.handles[handle] = t
        self.threads.append(t)
        return t

    def new_handle(self, value):
        """Return a new handle for VALUE."""
        h = self.next_handle
        self.next_handle += 4
        self.handles[h] = value
        return h

    def switch(self):
        """Run the next thread that can run, after the current one."""
        if self.current is not None and not self.current.done:
            self.current.context = self.uc.context_save()
        # Round robin: the first thread after the current one that can run.
        # The wait function of a thread runs only when the thread is next
        # in turn, because it may take the object that the thread waits on.
        order = self.threads
        i = order.index(self.current) if self.current in order else -1
        while True:
            for k in range(1, len(order) + 1):
                t = order[(i + k) % len(order)]
                if t.done:
                    continue
                ready = True if t.wait is None else t.wait()
                if ready is not False and ready is not None:
                    break
            else:
                t = None
            if t is not None:
                break
            if not any(not t.done for t in self.threads):
                raise Stop("error", "all of the threads ended")
            # All threads wait. Move the clock to the first time-out.
            deadlines = [t.deadline for t in self.threads
                         if not t.done and t.deadline is not None]
            if not deadlines:
                raise Stop("error", "all of the threads wait (deadlock)")
            self.clock = max(self.clock, min(deadlines))
        if ready is not True:
            t.pending[X.UC_X86_REG_EAX] = ready
        t.wait = None
        t.deadline = None
        self.current = t
        self.resume(t)

    def resume(self, t):
        """Load the CPU registers of the thread T."""
        if t.start:
            eip, esp = t.start
            t.start = None
            for reg in (X.UC_X86_REG_EAX, X.UC_X86_REG_EBX, X.UC_X86_REG_ECX,
                        X.UC_X86_REG_EDX, X.UC_X86_REG_ESI, X.UC_X86_REG_EDI,
                        X.UC_X86_REG_EBP):
                self.uc.reg_write(reg, 0)
            self.uc.reg_write(X.UC_X86_REG_ESP, esp)
            self.uc.reg_write(X.UC_X86_REG_EIP, eip)
            self.uc.reg_write(X.UC_X86_REG_EFLAGS, 0x202)
        else:
            self.uc.context_restore(t.context)
        for reg, value in t.pending.items():
            self.uc.reg_write(reg, value)
        t.pending = {}

    # Hooks.

    def on_bad_memory(self, uc, access, address, size, value, data):
        """Stop on an access to memory that is not mapped."""
        eip = uc.reg_read(X.UC_X86_REG_EIP)
        raise Stop("error", "bad memory access at 0x%08X (EIP 0x%08X)" %
                   (address, eip))

    def on_interrupt(self, uc, number, data):
        """Stop on a CPU exception or an INT instruction."""
        eip = uc.reg_read(X.UC_X86_REG_EIP)
        raise Stop("error", "interrupt %d at EIP 0x%08X" % (number, eip))

    def on_stub(self, uc, address, size, data):
        """Do the kernel call whose stub is at ADDRESS."""
        try:
            if address == THREAD_EXIT:
                self.end_thread()
                return
            ordinal = address - STUB_BASE
            e = self.exports.get(ordinal)
            if e is None:
                raise Stop("error", "call to unknown ordinal %d" % ordinal)
            handler = self.handlers.get(e.name)
            if handler is None:
                raise Stop("error", "the kernel function %s (%d) is not in "
                           "xbe-run" % (e.name, ordinal))
            esp = uc.reg_read(X.UC_X86_REG_ESP)
            ret = self.u32(esp)
            nbytes = e.arg_bytes()
            if e.kind == "fastcall":
                regs = [uc.reg_read(X.UC_X86_REG_ECX),
                        uc.reg_read(X.UC_X86_REG_EDX)]
                stack = [self.u32(esp + 4 + 4 * i)
                         for i in range(max(0, nbytes // 4 - 2))]
                args = regs[:nbytes // 4] + stack
                pop = max(0, nbytes - 8)
            else:
                # Up to 8 words for the variadic functions. The words past
                # the arguments may be past the top of the stack.
                args = [self.u32(esp + 4 + 4 * i) if i < nbytes // 4
                        else self.try_u32(esp + 4 + 4 * i)
                        for i in range(max(nbytes // 4, 8))]
                pop = nbytes if e.kind == "stdcall" else 0
            # The handler may switch to another thread: then it returns
            # None and the CPU state is already that of the new thread.
            cur = self.current
            if self.trace:
                print("xbe-run: [%d] %s(%s)" % (
                    self.threads.index(cur), e.name,
                    ", ".join("0x%X" % a for a in args[:nbytes // 4])),
                    file=sys.stderr)
            self.call = (ret, esp + 4 + pop)
            result = handler(esp + 4, *args)
            if self.current is not cur:
                return
            uc.reg_write(X.UC_X86_REG_ESP, esp + 4 + pop)
            if result is not None:
                uc.reg_write(X.UC_X86_REG_EAX, result & 0xFFFFFFFF)
                uc.reg_write(X.UC_X86_REG_EDX, (result >> 32) & 0xFFFFFFFF)
            uc.reg_write(X.UC_X86_REG_EIP, ret)
        except Stop as s:
            self.stop = s
            uc.emu_stop()

    def end_thread(self):
        """End the current thread and run another."""
        self.current.done = True
        self.free_stacks.append(self.current.stack)
        self.switch()

    def run(self, timeout):
        """Run the program. Return the Stop that ended it."""
        # The kernel starts the XBE on a thread with a small stack.
        t = self.new_thread(self.xbe.entry, [0], 0x10000)
        self.current = t
        self.resume(t)
        self.stop = None
        deadline = time.monotonic() + timeout
        while self.stop is None:
            if time.monotonic() > deadline:
                return Stop("error", "the program did not end in %g "
                            "seconds" % timeout)
            eip = self.uc.reg_read(X.UC_X86_REG_EIP)
            try:
                self.uc.emu_start(eip, 0xFFFFFFFF, count=2000000)
            except unicorn.UcError as e:
                if self.stop is None:
                    eip = self.uc.reg_read(X.UC_X86_REG_EIP)
                    return Stop("error", "CPU error %s at EIP 0x%08X" %
                                (e, eip))
            self.clock += 200000
            self.ticks += 1
        return self.stop

    # Paths and files.

    def host_path(self, name):
        """Return the host path for the kernel object name NAME, or None."""
        for _ in range(8):
            low = name.lower()
            for link, target in self.links.items():
                if low == link.lower() or low.startswith(link.lower() + "\\"):
                    name = target + name[len(link):]
                    break
            else:
                break
        prefix = "\\device\\harddisk0\\partition1"
        if not name.lower().startswith(prefix):
            return None
        rest = [p for p in name[len(prefix):].split("\\") if p]
        path = self.root
        for part in rest:
            # The disk is not case-sensitive: find the name in any case.
            match = part
            if os.path.isdir(path):
                for entry in os.listdir(path):
                    if entry.lower() == part.lower():
                        match = entry
                        break
            path = os.path.join(path, match)
        return path

    def object_path(self, attributes):
        """Return the host path for the OBJECT_ATTRIBUTES at ATTRIBUTES."""
        root, name_ptr, _ = struct.unpack("<III", self.read(attributes, 12))
        name = self.ansi_string(name_ptr)
        if root:
            f = self.handles.get(root)
            if isinstance(f, OpenFile):
                return os.path.join(f.path, *name.split("\\"))
        return self.host_path(name)

    def io_status(self, address, status, information):
        """Fill the IO_STATUS_BLOCK at ADDRESS."""
        if address:
            self.write(address, struct.pack("<II", status & 0xFFFFFFFF,
                                            information))
        return status

    def file_info(self, path):
        """Return FILE_NETWORK_OPEN_INFORMATION for the host PATH."""
        st = os.stat(path)
        is_dir = os.path.isdir(path)

        def nt(t):
            return int(t * 10000000) + NT_EPOCH
        size = 0 if is_dir else st.st_size
        attrs = 0x10 if is_dir else 0x80
        return struct.pack("<qqqqqqII", nt(st.st_ctime), nt(st.st_atime),
                           nt(st.st_mtime), nt(st.st_mtime),
                           xbelib.align(size, 512), size, attrs, 0)

    # Kernel calls. Each k_NAME does the kernel function NAME. ARGS is the
    # address of the stack arguments, and the other parameters are the
    # arguments as 32-bit values.

    def k_DbgPrint(self, args, fmt, *_):
        """Print a formatted message."""
        pos = [args + 4]

        def next_arg(n):
            v = self.read(pos[0], n)
            pos[0] += n
            return v
        text = c_format(self.cstring(fmt).decode("latin-1"), next_arg,
                        self.cstring)
        self.out.write(text)
        self.out.flush()
        return 0

    def k_HalReturnToFirmware(self, args, routine, *_):
        """Stop: the program goes back to the dashboard."""
        raise Stop("exit", "HalReturnToFirmware(%d)" % routine)

    def k_KeBugCheck(self, args, code, *_):
        """Stop on a bug check."""
        raise Stop("error", "KeBugCheck(0x%X)" % code)

    def k_KeBugCheckEx(self, args, code, *_):
        """Stop on a bug check."""
        raise Stop("error", "KeBugCheckEx(0x%X)" % code)

    def k_DbgBreakPoint(self, args, *_):
        """Stop on a break point."""
        raise Stop("error", "DbgBreakPoint")

    def k_IoCreateSymbolicLink(self, args, link, device, *_):
        """Make a symbolic link."""
        name = self.ansi_string(link)
        if name.lower() in (k.lower() for k in self.links):
            return STATUS_OBJECT_NAME_COLLISION
        self.links[name] = self.ansi_string(device)
        return STATUS_SUCCESS

    def k_IoDeleteSymbolicLink(self, args, link, *_):
        """Delete a symbolic link."""
        name = self.ansi_string(link).lower()
        for k in list(self.links):
            if k.lower() == name:
                del self.links[k]
                return STATUS_SUCCESS
        return STATUS_OBJECT_NAME_NOT_FOUND

    def k_KeQuerySystemTime(self, args, out, *_):
        """Write the current time as NT time."""
        self.write(out, struct.pack("<q", int(time.time() * 10000000) +
                                    NT_EPOCH))

    def k_KeQueryPerformanceCounter(self, args, *_):
        """Return the performance counter."""
        return self.clock

    def k_KeQueryPerformanceFrequency(self, args, *_):
        """Return the frequency of the performance counter."""
        return PERF_FREQUENCY

    def k_KeQueryInterruptTime(self, args, *_):
        """Return the interrupt time in 100 ns units."""
        return self.clock * 10000000 // PERF_FREQUENCY

    def k_KeDelayExecutionThread(self, args, mode, alertable, interval, *_):
        """Wait: move the clock on and let the other threads run."""
        v = struct.unpack("<q", self.read(interval, 8))[0]
        if v < 0:
            self.clock += (-v * PERF_FREQUENCY + 9999999) // 10000000
        return self.block(lambda: True, STATUS_SUCCESS)

    def k_NtYieldExecution(self, args, *_):
        """Let the other threads run."""
        return self.block(lambda: True, STATUS_SUCCESS)

    def k_InterlockedExchange(self, args, target, value, *_):
        """Exchange a 32-bit value (the model runs one thread at a time)."""
        old = self.u32(target)
        self.put32(target, value)
        return old

    def k_InterlockedExchangeAdd(self, args, addend, value, *_):
        """Add to a 32-bit value and return the old value."""
        old = self.u32(addend)
        self.put32(addend, old + value)
        return old

    def k_InterlockedIncrement(self, args, addend, *_):
        """Add 1 to a 32-bit value and return the new value."""
        new = (self.u32(addend) + 1) & 0xFFFFFFFF
        self.put32(addend, new)
        return new

    def k_InterlockedDecrement(self, args, addend, *_):
        """Take 1 from a 32-bit value and return the new value."""
        new = (self.u32(addend) - 1) & 0xFFFFFFFF
        self.put32(addend, new)
        return new

    def k_InterlockedCompareExchange(self, args, dest, exchange, *_):
        """Exchange a 32-bit value if it is equal to the comparand."""
        comparand = self.u32(args)
        old = self.u32(dest)
        if old == comparand:
            self.put32(dest, exchange)
        return old

    def k_RtlTimeToTimeFields(self, args, time_ptr, fields, *_):
        """Split an NT time into TIME_FIELDS."""
        t = struct.unpack("<q", self.read(time_ptr, 8))[0]
        days, rem = divmod(t // 10000, 86400000)
        d = datetime.date(1601, 1, 1) + datetime.timedelta(days=days)
        h, rem = divmod(rem, 3600000)
        m, rem = divmod(rem, 60000)
        sec, ms = divmod(rem, 1000)
        self.write(fields, struct.pack("<8h", d.year, d.month, d.day, h, m,
                                       sec, ms, (d.weekday() + 1) % 7))

    def k_MmQueryStatistics(self, args, out, *_):
        """Fill MM_STATISTICS for 64 MB of memory."""
        free = (VM_END - self.vm_next) // PAGE
        self.write(out + 4, struct.pack("<II", 16384, free))
        return STATUS_SUCCESS

    def k_NtAllocateVirtualMemory(self, args, base_ptr, zero_bits, size_ptr,
                                  alloc_type, protect, *_):
        """Reserve or commit memory. A reservation maps all of it."""
        base = self.u32(base_ptr)
        size = self.u32(size_ptr)
        if base:
            # A commit in a reservation: the memory is already mapped.
            for begin, end, _ in self.uc.mem_regions():
                if begin <= base <= end:
                    return STATUS_SUCCESS
            return STATUS_INVALID_PARAMETER
        addr = self.vm_alloc(size)
        if not addr:
            return STATUS_NO_MEMORY
        self.put32(base_ptr, addr)
        self.put32(size_ptr, xbelib.align(size, PAGE))
        return STATUS_SUCCESS

    def k_NtFreeVirtualMemory(self, args, *_):
        """Free memory (the model does not use it again)."""
        return STATUS_SUCCESS

    def k_MmAllocateContiguousMemory(self, args, size, *_):
        """Allocate contiguous memory."""
        return self.vm_alloc(size, top=True)

    def k_MmAllocateContiguousMemoryEx(self, args, size, *_):
        """Allocate contiguous memory."""
        return self.vm_alloc(size, top=True)

    def k_MmFreeContiguousMemory(self, args, *_):
        """Free contiguous memory (the model does not use it again)."""

    def k_ExAllocatePool(self, args, size, *_):
        """Allocate pool memory."""
        return self.vm_alloc(size)

    def k_ExAllocatePoolWithTag(self, args, size, *_):
        """Allocate pool memory."""
        return self.vm_alloc(size)

    def k_ExFreePool(self, args, *_):
        """Free pool memory (the model does not use it again)."""

    def k_PsCreateSystemThreadEx(self, args, handle_ptr, ext, stack, tls,
                                 tid_ptr, start, context, suspended, dbg,
                                 system_routine):
        """Make a thread. It runs when the current thread waits or ends."""
        if system_routine:
            t = self.new_thread(system_routine, [start, context],
                                max(stack, 0x10000))
        else:
            t = self.new_thread(start, [context], max(stack, 0x10000))
        self.handles[t.handle] = t
        self.put32(handle_ptr, t.handle)
        if tid_ptr:
            self.put32(tid_ptr, t.handle)
        return STATUS_SUCCESS

    def k_PsCreateSystemThread(self, args, handle_ptr, tid_ptr, start,
                               context, dbg, *_):
        """Make a thread with the default stack size."""
        return self.k_PsCreateSystemThreadEx(args, handle_ptr, 0, 0x10000, 0,
                                             tid_ptr, start, context, 0, dbg,
                                             0)

    def k_PsTerminateSystemThread(self, args, status, *_):
        """End the current thread."""
        self.end_thread()

    def k_NtWaitForSingleObject(self, args, handle, alertable, timeout, *_):
        """Wait for a thread, an event or a mutant."""
        return self.wait_for(handle, timeout)

    def k_NtWaitForSingleObjectEx(self, args, handle, mode, alertable,
                                  timeout, *_):
        """Wait for a thread, an event or a mutant."""
        return self.wait_for(handle, timeout)

    def take(self, obj, thread):
        """Take OBJ for THREAD if it is signaled. Return True if taken."""
        if isinstance(obj, Thread):
            return obj.done
        if isinstance(obj, Event):
            if not obj.state:
                return False
            if obj.auto_reset:
                obj.state = False
            return True
        if obj.owner is not None and obj.owner is not thread:
            return False
        obj.owner = thread
        obj.count += 1
        return True

    def wait_for(self, handle, timeout):
        """Wait for the object HANDLE. Return the status, or None.

        A negative TIMEOUT is a time from now in 100 ns units; zero tests
        the object. The model does not support an absolute time: it tests
        the object.
        """
        obj = self.handles.get(handle)
        if not isinstance(obj, (Thread, Event, Mutant)):
            return STATUS_INVALID_HANDLE
        cur = self.current
        if self.take(obj, cur):
            return STATUS_SUCCESS
        deadline = None
        if timeout:
            v = struct.unpack("<q", self.read(timeout, 8))[0]
            if v >= 0:
                return STATUS_TIMEOUT
            deadline = self.clock + (-v * PERF_FREQUENCY + 9999999) // 10000000

        def ready():
            if self.take(obj, cur):
                return STATUS_SUCCESS
            if deadline is not None and self.clock >= deadline:
                return STATUS_TIMEOUT
            return False

        cur.deadline = deadline
        return self.block(ready, STATUS_SUCCESS)

    def k_KeGetCurrentThread(self, args, *_):
        """Return the fake KTHREAD address of the current thread."""
        return self.current.kthread

    def k_NtCreateEvent(self, args, handle_ptr, attributes, event_type,
                        state, *_):
        """Make an event: type 0 is a notification event, 1 a
        synchronization event."""
        self.put32(handle_ptr, self.new_handle(
            Event(event_type & 0xFF == 1, bool(state & 0xFF))))
        return STATUS_SUCCESS

    def k_NtSetEvent(self, args, handle, previous_ptr, *_):
        """Signal an event."""
        e = self.handles.get(handle)
        if not isinstance(e, Event):
            return STATUS_INVALID_HANDLE
        if previous_ptr:
            self.put32(previous_ptr, int(e.state))
        e.state = True
        return STATUS_SUCCESS

    def k_NtClearEvent(self, args, handle, *_):
        """Reset an event."""
        e = self.handles.get(handle)
        if not isinstance(e, Event):
            return STATUS_INVALID_HANDLE
        e.state = False
        return STATUS_SUCCESS

    def k_NtCreateMutant(self, args, handle_ptr, attributes, owner, *_):
        """Make a mutant, held by the current thread if OWNER."""
        m = Mutant()
        if owner & 0xFF:
            m.owner = self.current
            m.count = 1
        self.put32(handle_ptr, self.new_handle(m))
        return STATUS_SUCCESS

    def k_NtReleaseMutant(self, args, handle, previous_ptr, *_):
        """Release a mutant that the current thread holds."""
        m = self.handles.get(handle)
        if not isinstance(m, Mutant):
            return STATUS_INVALID_HANDLE
        if m.owner is not self.current:
            return STATUS_MUTANT_NOT_OWNED
        if previous_ptr:
            self.put32(previous_ptr, (1 - m.count) & 0xFFFFFFFF)
        m.count -= 1
        if m.count == 0:
            m.owner = None
        return STATUS_SUCCESS

    def try_u32(self, addr):
        """Return the 32-bit word at ADDR, or 0 if it is not mapped."""
        try:
            return self.u32(addr)
        except unicorn.UcError:
            return 0

    def block(self, ready, status):
        """Make the current thread wait until READY() is true.

        The thread returns from the current kernel call with STATUS when
        it runs again. Return None: another thread runs now.
        """
        ret, esp = self.call
        self.current.pending = {X.UC_X86_REG_EIP: ret, X.UC_X86_REG_ESP: esp,
                                X.UC_X86_REG_EAX: status}
        self.current.wait = ready
        self.switch()
        return None

    def k_NtClose(self, args, handle, *_):
        """Close a handle."""
        f = self.handles.pop(handle, None)
        if f is None:
            return STATUS_INVALID_HANDLE
        if isinstance(f, OpenFile):
            if f.fobj:
                f.fobj.close()
            if f.delete_on_close:
                try:
                    if f.is_dir:
                        os.rmdir(f.path)
                    else:
                        os.unlink(f.path)
                except OSError:
                    pass
        return STATUS_SUCCESS

    def k_NtCreateFile(self, args, handle_ptr, access, attributes, iosb,
                       alloc, file_attrs, share, disposition, options):
        """Open or make a file or a directory."""
        path = self.object_path(attributes)
        if path is None:
            return self.io_status(iosb, STATUS_OBJECT_PATH_NOT_FOUND, 0)
        exists = os.path.exists(path)
        want_dir = options & 1
        not_dir = options & 0x40
        if not os.path.isdir(os.path.dirname(path)):
            return self.io_status(iosb, STATUS_OBJECT_PATH_NOT_FOUND, 0)
        if exists:
            if disposition == 2:
                return self.io_status(iosb, STATUS_OBJECT_NAME_COLLISION, 0)
            is_dir = os.path.isdir(path)
            if want_dir and not is_dir:
                return self.io_status(iosb, STATUS_NOT_A_DIRECTORY, 0)
            if not_dir and is_dir:
                return self.io_status(iosb, STATUS_FILE_IS_A_DIRECTORY, 0)
            info = 1
            if not is_dir and disposition in (0, 4, 5):
                open(path, "wb").close()
                info = 3
        else:
            if disposition in (1, 4):
                return self.io_status(iosb, STATUS_OBJECT_NAME_NOT_FOUND, 0)
            if want_dir:
                os.mkdir(path)
            else:
                open(path, "wb").close()
            is_dir = bool(want_dir)
            info = 2
        fobj = None if is_dir else open(path, "r+b")
        h = self.new_handle(OpenFile(path, is_dir, fobj))
        self.put32(handle_ptr, h)
        return self.io_status(iosb, STATUS_SUCCESS, info)

    def k_NtOpenFile(self, args, handle_ptr, access, attributes, iosb, share,
                     options, *_):
        """Open a file or a directory that exists."""
        return self.k_NtCreateFile(args, handle_ptr, access, attributes, iosb,
                                   0, 0, share, 1, options)

    def k_NtQueryDirectoryFile(self, args, handle, event, apc, ctx, iosb, buf,
                               length, info_class, mask, restart, *_):
        """Give the next entry of a directory as FILE_DIRECTORY_INFORMATION.
        MASK, when it is not NULL, is a pattern with * and ?."""
        f = self.open_file(handle)
        if f is None or not f.is_dir:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if info_class != 1:
            return self.io_status(iosb, STATUS_INVALID_PARAMETER, 0)
        if restart & 0xFF or f.entries is None:
            pattern = self.ansi_string(mask) if mask else "*"
            f.entries = [n for n in sorted(os.listdir(f.path))
                         if fnmatch.fnmatchcase(n.lower(), pattern.lower())]
            f.next_entry = 0
        if f.next_entry >= len(f.entries):
            return self.io_status(iosb, STATUS_NO_MORE_FILES, 0)
        name = f.entries[f.next_entry]
        encoded = name.encode("latin-1", "replace")
        info = self.file_info(os.path.join(f.path, name))
        times = info[:32]
        size, alloc = struct.unpack("<qq", info[40:48] + info[32:40])
        attrs = struct.unpack("<I", info[48:52])[0]
        data = struct.pack("<II", 0, 0) + times + struct.pack(
            "<qqII", size, alloc, attrs, len(encoded)) + encoded
        if len(data) > length:
            return self.io_status(iosb, STATUS_BUFFER_OVERFLOW, 0)
        f.next_entry += 1
        self.write(buf, data)
        return self.io_status(iosb, STATUS_SUCCESS, len(data))

    def k_NtQueryVolumeInformationFile(self, args, handle, iosb, buf, length,
                                       info_class, *_):
        """Give the size of the volume of a file (FileFsSizeInformation): the
        host disk, in 16 KB clusters of 512-byte sectors, as on FATX."""
        f = self.open_file(handle)
        if f is None:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if info_class != 3 or length < 24:
            return self.io_status(iosb, STATUS_INVALID_PARAMETER, 0)
        usage = shutil.disk_usage(f.path)
        cluster = 16384
        self.write(buf, struct.pack("<qqII", usage.total // cluster,
                                    usage.free // cluster, cluster // 512, 512))
        return self.io_status(iosb, STATUS_SUCCESS, 24)

    def open_file(self, handle):
        """Return the OpenFile of HANDLE, or None."""
        f = self.handles.get(handle)
        return f if isinstance(f, OpenFile) else None

    def k_NtReadFile(self, args, handle, event, apc, ctx, iosb, buf, length,
                     offset):
        """Read from a file."""
        f = self.open_file(handle)
        if f is None or f.is_dir:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if offset:
            f.fobj.seek(struct.unpack("<q", self.read(offset, 8))[0])
        data = f.fobj.read(length)
        if not data and length:
            return self.io_status(iosb, STATUS_END_OF_FILE, 0)
        self.write(buf, data)
        return self.io_status(iosb, STATUS_SUCCESS, len(data))

    def k_NtWriteFile(self, args, handle, event, apc, ctx, iosb, buf, length,
                      offset):
        """Write to a file."""
        f = self.open_file(handle)
        if f is None or f.is_dir:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if offset:
            pos = struct.unpack("<q", self.read(offset, 8))[0]
            f.fobj.seek(0, 2) if pos == -1 else f.fobj.seek(pos)
        f.fobj.write(self.read(buf, length))
        f.fobj.flush()
        return self.io_status(iosb, STATUS_SUCCESS, length)

    def k_NtQueryInformationFile(self, args, handle, iosb, buf, length,
                                 info_class, *_):
        """Return the position, the size or the attributes of a file."""
        f = self.open_file(handle)
        if f is None:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if info_class == 14:  # FilePositionInformation
            data = struct.pack("<q", 0 if f.is_dir else f.fobj.tell())
        elif info_class == 34:  # FileNetworkOpenInformation
            data = self.file_info(f.path)
        elif info_class == 5:  # FileStandardInformation
            size = 0 if f.is_dir else os.path.getsize(f.path)
            data = struct.pack("<qqIBBH", xbelib.align(size, 512), size, 1,
                               0, 1 if f.is_dir else 0, 0)
        else:
            return self.io_status(iosb, STATUS_NOT_IMPLEMENTED, 0)
        self.write(buf, data[:length])
        return self.io_status(iosb, STATUS_SUCCESS, min(len(data), length))

    def k_NtSetInformationFile(self, args, handle, iosb, buf, length,
                               info_class, *_):
        """Set the position, the size, the times, the attributes or the name of
        a file, or delete it."""
        f = self.open_file(handle)
        if f is None:
            return self.io_status(iosb, STATUS_INVALID_HANDLE, 0)
        if info_class == 14:  # FilePositionInformation
            f.fobj.seek(struct.unpack("<q", self.read(buf, 8))[0])
        elif info_class == 20:  # FileEndOfFileInformation
            f.fobj.truncate(struct.unpack("<q", self.read(buf, 8))[0])
        elif info_class == 13:  # FileDispositionInformation
            if f.is_dir and os.listdir(f.path):
                return self.io_status(iosb, STATUS_DIRECTORY_NOT_EMPTY, 0)
            f.delete_on_close = bool(self.read(buf, 1)[0])
        elif info_class == 4:  # FileBasicInformation
            times = struct.unpack("<qqqq", self.read(buf, 32))
            attrs = struct.unpack("<I", self.read(buf + 32, 4))[0]
            if times[1] > 0 and times[2] > 0:
                os.utime(f.path, ((times[1] - NT_EPOCH) / 1e7,
                                  (times[2] - NT_EPOCH) / 1e7))
            if attrs:
                mode = os.stat(f.path).st_mode
                os.chmod(f.path, mode & ~0o222 if attrs & 1 else mode | 0o200)
        elif info_class == 10:  # FileRenameInformation
            _, _, name = struct.unpack("<B3sI", self.read(buf, 8))
            target = self.host_path(self.ansi_string(buf + 8))
            if target is None:
                return self.io_status(iosb, STATUS_OBJECT_PATH_NOT_FOUND, 0)
            os.replace(f.path, target)
            f.path = target
        else:
            return self.io_status(iosb, STATUS_NOT_IMPLEMENTED, 0)
        return self.io_status(iosb, STATUS_SUCCESS, 0)

    def k_NtQueryFullAttributesFile(self, args, attributes, out, *_):
        """Return the attributes of a file by its name."""
        path = self.object_path(attributes)
        if path is None or not os.path.exists(path):
            return STATUS_OBJECT_NAME_NOT_FOUND
        self.write(out, self.file_info(path)[:56])
        return STATUS_SUCCESS

    def k_NtDeleteFile(self, args, attributes, *_):
        """Delete a file by its name."""
        path = self.object_path(attributes)
        if path is None or not os.path.exists(path):
            return STATUS_OBJECT_NAME_NOT_FOUND
        if os.path.isdir(path):
            os.rmdir(path)
        else:
            os.unlink(path)
        return STATUS_SUCCESS


def main():
    """Parse the command line and run the XBE."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xbe")
    ap.add_argument("--root", help="the host directory of the disk "
                    "(default: a new temporary directory)")
    ap.add_argument("--timeout", type=float, default=60,
                    help="stop after this many seconds (default: 60)")
    args = ap.parse_args()
    with open(args.xbe, "rb") as f:
        xbe = xbelib.XbeImage(f.read())
    root = args.root or tempfile.mkdtemp(prefix="xbe-run-")
    name = os.path.splitext(os.path.basename(args.xbe))[0]
    os.makedirs(os.path.join(root, "Apps", name), exist_ok=True)
    image = "\\Device\\Harddisk0\\Partition1\\Apps\\%s\\%s" % (
        name, os.path.basename(args.xbe))
    try:
        k = Kernel(xbe, root, image, sys.stdout)
        result = k.run(args.timeout)
    except Stop as s:
        result = s
    finally:
        if not args.root:
            shutil.rmtree(root, ignore_errors=True)
    print("\nxbe-run: %s" % result, file=sys.stderr)
    sys.exit(0 if result.kind == "exit" else 1)


if __name__ == "__main__":
    main()
