# The kernel interface

The Xbox has no Win32 API. A program calls the kernel (`xboxkrnl.exe`)
directly. The kernel has 366 exports in retail kernels, and five more in
debug kernels. A program imports them by ordinal, not by name.

## The files

| File | What it is |
| --- | --- |
| `kernel/xboxkrnl.spec` | The list of the exports: the ordinal, the calling convention and the C declaration of each export. This is the one source of the interface. |
| `tools/gen-xboxkrnl.py` | It writes `include/xboxkrnl/exports.h` and `kernel/xboxkrnl.def` from the spec. |
| `include/xboxkrnl/types.h` | The types, structures and constants. |
| `include/xboxkrnl/exports.h` | The declarations of the exports. Do not edit it. |
| `include/xboxkrnl/xboxkrnl.h` | Include this file. It includes the other two. |
| `kernel/xboxkrnl.def` | The import library definition. `build-sysroot.sh` makes `libxboxkrnl.a` from it with `llvm-dlltool`. Do not edit it. |

To change the interface, edit `kernel/xboxkrnl.spec`, then run:

```sh
python3 tools/gen-xboxkrnl.py
```

The check workflow makes the files again and compares them with the
files in the repository.

## The spec format

Each line has an ordinal, a kind and a declaration:

```
190 stdcall  NTSTATUS NtCreateFile(PHANDLE FileHandle, ...)
53  fastcall LONG InterlockedIncrement(volatile LONG *Addend)
8   cdecl    ULONG DbgPrint(PCSZ Format, ...)
156 data     volatile ULONG KeTickCount
```

The kind is `stdcall`, `fastcall` or `cdecl` for a function, and `data`
for a variable. The generator calculates the size of the arguments from
the types: `LARGE_INTEGER`, `ULARGE_INTEGER`, `LONGLONG` and `ULONGLONG`
use 8 bytes, and all other types use 4 bytes. The import library uses
the decorated names that clang makes, for example `_NtCreateFile@36` and
`@InterlockedIncrement@4`. Thus a declaration with the wrong arguments
does not link.

## Where the data comes from

The ordinals and the names come from the export table that
[xboxdevwiki.net](https://xboxdevwiki.net/Kernel) records. The
declarations use the Windows NT names and types of the same functions,
with the changes of the Xbox:

- Object names are 8-bit strings (`OBJECT_STRING`), not `UNICODE_STRING`.
- The calls have no process handle (for example `NtAllocateVirtualMemory`).
- `OBJECT_ATTRIBUTES` has three fields.
- Directory entries have 8-bit names.

We compared the argument sizes of all 371 exports with the list of
[nxdk](https://github.com/XboxDev/nxdk) (CC0-1.0). All of them agree.

## How the imports work

The import library makes the linker put an import table for
`xboxkrnl.exe` in the PE program. Each entry of its import address table
(IAT) is `0x80000000 | ordinal`. `pe2xbe.py` puts the address of this IAT
in the XBE header as the kernel thunk table. When the kernel loads the
XBE, it writes the address of each export in its entry. A call through
`__declspec(dllimport)` then goes to the kernel.

## Structures

`types.h` gives the full layout of the structures that a program
allocates itself: events, semaphores, mutants, timers, DPCs, APCs,
queues, critical sections, read and write locks, strings, object
attributes, the I/O status block and the file information records.
Structures that only the kernel allocates (threads, IRPs, device and
file objects) are incomplete types. Use them through pointers.
