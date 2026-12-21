# Using the SDK

## What you need

- clang, lld and the LLVM tools from
  [clang-retro/llvm](https://github.com/clang-retro/llvm).
- The `i686-xbox` sysroot. [Building the sysroot](building.md) tells how
  to make it.
- Python 3, for `pe2xbe.py`. `xbe-run.py` also needs the `unicorn`
  module (`pip install unicorn`).

## Compile and link

Put `cfg/xbox.cfg` in the `bin` directory of the toolchain, and put the
sysroot in `i686-xbox` next to `bin`. The config file reads the sysroot
from `<CFGDIR>/../i686-xbox`. Then compile and link as usual:

```sh
clang --config=xbox.cfg -O2 -c game.c
clang --config=xbox.cfg game.o -o game.exe
```

The config file does these steps:

- It sets the target `i686-pc-windows-gnu` and the CPU `pentium3`. The
  Xbox CPU is a Pentium III class CPU with SSE.
- It defines `_XBOX`. clang also defines `_WIN32`, because the program
  uses the Windows calling conventions and the COFF object format.
- It links `libc.a`, `libm.a`, `libclang_rt.builtins.a` and
  `libxboxkrnl.a`, with no other start files.
- It links the program at the base address 0x10000, with no relocations,
  with the entry point `__xbox_start` of the C library, and with a stack
  of 256 KB. To change the stack size, add `-Wl,--stack,SIZE`.

The result is a PE program. The Xbox cannot run it as it is.

## Make the XBE

```sh
python3 tools/pe2xbe.py game.exe -o default.xbe -t "My Game"
```

`pe2xbe.py` makes an XBE from the PE program. The dashboard shows the
title that you give with `-t`. Use `--title-id` to set the title ID. The
kernel uses the title ID to find the saved games of the title. Use
`--debug` to make an XBE for a debug kernel (a development kit).
[The XBE format and pe2xbe](xbe.md) tells more.

## Run the XBE

- **Without an Xbox.** `python3 tools/xbe-run.py default.xbe` runs the
  program in a model of the kernel. [Tests](testing.md) tells what the
  model can do.
- **On an emulator.** Open the XBE in an Xbox emulator, for example
  xemu. The emulator needs BIOS and EEPROM files from your own Xbox. The
  SDK does not have them.
- **On an Xbox.** Copy the XBE to the hard disk of an Xbox that runs
  unsigned programs (with a modified BIOS or dashboard), for example to
  `E:\Apps\Game\default.xbe`. The SDK does not sign the XBE: a retail
  Xbox with the original BIOS does not run it.

## The program environment

The C library starts the program as follows:

1. The kernel loads the XBE and calls `__xbox_start` on a small stack.
2. `__xbox_start` makes the main thread, with the stack size of the XBE
   header.
3. The main thread makes the drive letters `D:` and `E:`, runs the
   constructors, and calls `main`.
4. When `main` returns, or the program calls `exit`, the C library
   closes the files and goes back to the dashboard.

The drive letters are as follows:

| Drive | Kernel object | What it is |
| --- | --- | --- |
| `D:` | the directory of the XBE | the files of the program |
| `E:` | `\Device\Harddisk0\Partition1` | the data partition of the disk |

A path can use `/` or `\`, and `.` and `..`. A path that has no drive
letter is relative to the current directory, which is `D:\` at the start.
A path that starts with `\Device\` or `\??\` goes to the kernel as it is.

The standard output and the standard error go to `DbgPrint`. A debugger,
an emulator log or `xbe-run.py` shows this output. To show the output in
a different place, define this function in your program:

```c
void __xbox_console_write(const char *text, size_t length);
```

The standard input has no data: a read gets the end of the file.

## C++

The sysroot has libc++, libc++abi and libunwind. Use `clang++` with the
same config file. The config file gives `-stdlib=libc++` and links the
C++ libraries. C++26 (`-std=c++2c`) is available:

```sh
clang++ --config=xbox.cfg -std=c++2c -O2 game.cpp -o game.exe
python3 tools/pe2xbe.py game.exe -o default.xbe
```

These parts of C++ operate: the containers and algorithms, `std::format`,
ranges, coroutines, exceptions, RTTI, iostreams on the standard streams
and on files, `<filesystem>` (paths such as `E:\\save\\game.dat`),
`std::chrono::system_clock`, `std::chrono::steady_clock`, and the thread
library (`std::thread`, `std::jthread`, the mutexes, condition variables,
futures, atomic waits, latches, barriers and `thread_local`). The Xbox
has one processor: `std::thread::hardware_concurrency()` is 1.
`std::random_device` is not there, because the Xbox has no source of
random data. Seed a generator such as `std::mt19937` from
`std::chrono::steady_clock` or from player input.

## Call the kernel

Include `<xboxkrnl/xboxkrnl.h>` to call the kernel directly. It declares
all of the kernel exports. [The kernel interface](kernel.md) tells more.

```c
#include <xboxkrnl/xboxkrnl.h>

LARGE_INTEGER now;
KeQuerySystemTime(&now);
DbgPrint("Kernel build %u\n", XboxKrnlVersion.Build);
```
