# Tests and the kernel model

## The kernel model

`tools/xbe-run.py` runs an XBE without an Xbox and without an emulator.
It needs Python 3 and the `unicorn` module (`pip install unicorn`). It
uses no Microsoft files.

```sh
python3 tools/xbe-run.py [--root DIR] [--timeout SECONDS] program.xbe
```

The model does these steps:

1. It loads the XBE headers and sections at their addresses, as the
   kernel does.
2. It writes an address in each entry of the kernel thunk table. A
   function import gets the address of a stub. A variable import gets
   the address of a variable of the model.
3. It runs the x86 code of the program on Unicorn, with SSE on.
4. When the program calls a stub, the model reads the arguments from the
   stack (and from ECX and EDX for `fastcall`), does the call, and
   returns as the calling convention of the export tells.

`kernel/xboxkrnl.spec` gives the calling convention and the argument
size of each export. The model does these kernel calls:

- `DbgPrint` (to the standard output), `HalReturnToFirmware` (the end),
  `KeBugCheck`, `DbgBreakPoint`.
- Memory: `NtAllocateVirtualMemory`, `NtFreeVirtualMemory`,
  `MmQueryStatistics`, `MmAllocateContiguousMemory(Ex)`,
  `ExAllocatePool(WithTag)` and the functions that free them.
- Files: `NtCreateFile`, `NtOpenFile`, `NtReadFile`, `NtWriteFile`,
  `NtClose`, `NtQueryInformationFile`, `NtSetInformationFile`,
  `NtQueryFullAttributesFile`, `NtDeleteFile`, `NtQueryDirectoryFile`,
  `NtQueryVolumeInformationFile`, `IoCreateSymbolicLink` and
  `IoDeleteSymbolicLink`.
- Time: `KeQuerySystemTime`, `KeQueryPerformanceCounter`,
  `KeQueryPerformanceFrequency`, `KeQueryInterruptTime`,
  `KeDelayExecutionThread`, `RtlTimeToTimeFields`.
- Threads: `PsCreateSystemThread(Ex)`, `PsTerminateSystemThread`,
  `KeGetCurrentThread`, `NtYieldExecution`, and the `Interlocked`
  functions. The threads run one at a time. A thread runs until it waits
  or ends. The stack of a thread that ended is used again.
- Synchronization: `NtCreateEvent`, `NtSetEvent`, `NtClearEvent`,
  `NtCreateMutant`, `NtReleaseMutant`, and `NtWaitForSingleObject(Ex)`
  on a thread, an event or a mutant, with a time limit. When all threads
  wait, the clock goes on to the first time limit.

A call to another export stops the program with the name of the export.
Set the environment variable `XBE_RUN_TRACE=1` to see each kernel call.

The disk of the model is the directory `DIR` (default: a new temporary
directory). `\Device\Harddisk0\Partition1` is `DIR`, and the program
runs from `DIR\Apps\NAME`. The names are not case-sensitive.

The model has no graphics, sound, controllers or network. The clock of
the model moves only when the program waits, so that the results are
the same each time.

The exit status of `xbe-run.py` is 0 when the program goes back to the
dashboard. It is 1 when the program stops on an error, for example a bad
memory access.

## The tests

`tests/run-tests.sh` builds `tests/libc-test.c` at `-O0`, `-O2` and
`-Os`, `tests/cxx26.cpp`, `tests/files.cpp` and `tests/threads.cpp` at
`-O0` and `-O2`, and the examples. It makes XBEs of them, checks them with `xbeinfo.py`, and
runs them in the model.

```sh
CC=/path/to/bin/clang CFG=/path/to/bin/xbox.cfg sh tests/run-tests.sh
```

`libc-test.c` checks the formatted output, 64-bit division, `libm`,
`setjmp`, the heap, `qsort`, files and directories, paths, the time
functions, a kernel thread and a wait for it.

`cxx26.cpp` is a C++26 test (`-std=c++2c`). It checks pack indexing,
placeholder variables, `= delete` with a reason, `constexpr` placement
`new`, `std::format`, the ranges views (`zip`, `enumerate`, `concat`,
`cartesian_product`, `chunk_by`), coroutines, exceptions through
coroutines and through frames with destructors, RTTI, `std::flat_map`,
`std::expected`, `std::mdspan`, saturation arithmetic and
`std::function_ref`.

`files.cpp` checks `<filesystem>` and `<fstream>`: it makes, reads,
copies and lists files and directories, reads the file size and the
current directory, makes absolute paths and removes a directory tree.

`threads.cpp` checks threads, `thread_local`, mutexes, condition
variables with and without a time limit, `std::async` and futures (also
with an exception), atomic waits, latches, barriers, `std::jthread`,
`std::call_once` and `std::shared_mutex`.

## The check workflow

The workflow `.github/workflows/check.yml` does these steps for each
pull request and each push to `main`:

1. It checks the shell and Python syntax.
2. It makes the generated files again and compares them with the files
   in the repository.
3. It installs the nightly clang-retro toolchain, builds the sysroot
   from clang-retro/picolibc and the compiler-rt of clang-retro/llvm, and
   runs `tests/run-tests.sh`.
