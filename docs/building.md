# Building the sysroot

`build-sysroot.sh` makes the `i686-xbox` sysroot.

## What you need

- The clang-retro toolchain (clang, lld, `llvm-ar`, `llvm-dlltool`).
- A checkout of [clang-retro/picolibc](https://github.com/clang-retro/picolibc)
  with `libos/xbox`.
- A checkout of [clang-retro/llvm](https://github.com/clang-retro/llvm).
  The script uses only its `compiler-rt` and `cmake` directories.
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
| `include/` | The picolibc headers and `xboxkrnl/`. |
| `lib/libc.a`, `lib/libm.a` | picolibc, with the Xbox layer (`libos/xbox`). |
| `lib/libclang_rt.builtins.a` | The compiler-rt builtins. |
| `lib/libxboxkrnl.a` | The import library of the kernel. |
| `share/xbox-sdk/tools/` | `pe2xbe.py`, `xbeinfo.py`, `xbe-run.py` and their modules. |
| `share/licenses/` | The licenses of the SDK, picolibc and compiler-rt. |

All of the files can be redistributed.

## The picolibc build

The script builds picolibc with `scripts/cross-clang-i686-xbox.txt` and
these options: `-Dos-xbox=true`, `-Dsingle-thread=true` and
`-Dthread-local-storage=false`. The C library is for one thread at a
time: [Not there yet](status.md) tells more.
