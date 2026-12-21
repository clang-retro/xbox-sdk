# Building the sysroot

`build-sysroot.sh` makes the `i686-xbox` sysroot.

## What you need

- The clang-retro toolchain (clang, lld, `llvm-ar`, `llvm-dlltool`).
- A checkout of [clang-retro/picolibc](https://github.com/clang-retro/picolibc)
  with `libos/xbox`.
- A checkout of [clang-retro/llvm](https://github.com/clang-retro/llvm).
  The script uses its `compiler-rt`, `runtimes`, `libcxx`, `libcxxabi`,
  `libunwind`, `llvm/cmake` and `cmake` directories.
- meson, ninja and CMake.

## Build

```sh
BIN=/path/to/toolchain/bin LLVM_SRC=/path/to/llvm \
PICOLIBC_SRC=/path/to/picolibc ./build-sysroot.sh /path/to/toolchain/i686-xbox
cp cfg/xbox.cfg /path/to/toolchain/bin/
```

`WORK` sets the build directory (default: `./build-xbox`).

## What the sysroot has

| Path | What it is |
| --- | --- |
| `include/` | The picolibc headers, `xboxkrnl/` and the libc++ headers (`c++/v1/`). |
| `lib/libc.a`, `lib/libm.a` | picolibc, with the Xbox layer (`libos/xbox`). |
| `lib/libclang_rt.builtins.a` | The compiler-rt builtins. |
| `lib/libxboxkrnl.a` | The import library of the kernel. |
| `lib/libc++.a`, `lib/libc++abi.a`, `lib/libunwind.a` | The C++ libraries (`scripts/build-cxx.sh`). |
| `share/xbox-sdk/tools/` | `pe2xbe.py`, `xbeinfo.py`, `xbe-run.py` and their modules. |
| `share/licenses/` | The licenses of the SDK, picolibc, compiler-rt and libc++. |

All of the files can be redistributed.

## The C++ libraries

`scripts/build-cxx.sh` builds libc++, libc++abi and libunwind with
picolibc as the C library. The build defines `_XBOX`. With `_XBOX`,
libc++ does not use the Win32 API, because the kernel does not have it.
`std::random_device` is not in the libraries, because the kernel and the
Pentium III have no source of random data.

Threads use the C11 `<threads.h>` of picolibc
(`LIBCXX_HAS_C11_THREAD_API`), which uses kernel threads, mutants and
events. `thread_local` variables use emulated TLS (`-femulated-tls`).
libunwind locks its cache of unwind entries with a spin lock
(`_LIBUNWIND_USE_C11_THREADS`).

`<filesystem>` uses the POSIX file and directory functions of picolibc,
with `char` paths and drive letters, as on DOS.
`std::chrono::steady_clock` uses `clock_gettime(CLOCK_MONOTONIC)`.

Exceptions use DWARF unwind tables (`.eh_frame`). libunwind is built as
for bare metal. lld gives the start and the end of the `.eh_frame`
section in the symbols `__eh_frame_start` and `__eh_frame_end`. pe2xbe
keeps the section in the XBE.

## The picolibc build

The script builds picolibc with `scripts/cross-clang-i686-xbox.txt` and
these options: `-Dos-xbox=true`, `-Dsingle-thread=false` and
`-Dthread-local-storage=true`. The C library locks its shared data with
kernel mutants. `errno` and the other per-thread data of the C library
use emulated TLS (`-femulated-tls` in the cross file).
