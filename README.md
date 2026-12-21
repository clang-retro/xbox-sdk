# xbox-sdk

[![built with clang-retro](https://clang-retro.github.io/assets/brand/badges/built-with.svg)](https://clang-retro.github.io/)

The Xbox SDK lets you make programs for the original Xbox (2001) with
clang from [clang-retro/llvm](https://github.com/clang-retro/llvm). The
programs are XBE files. The SDK has a C library
([picolibc](https://github.com/clang-retro/picolibc) on the Xbox
kernel), the interface to all of the kernel exports, a tool that makes
XBE files, and a kernel model that runs XBE files in tests. We wrote all
of the files. The SDK does not use the Microsoft XDK, and you can
redistribute all of the files of this repository.

## Quick start

Build the sysroot ([Building the sysroot](docs/building.md)), put
`cfg/xbox.cfg` next to clang, then:

```sh
clang --config=xbox.cfg -O2 hello.c -o hello.exe
python3 tools/pe2xbe.py hello.exe -o default.xbe
python3 tools/xbe-run.py default.xbe      # run it without an Xbox
```

Copy `default.xbe` to an Xbox that runs unsigned programs, or open it in
an emulator.

To start a CMake project, use the [CMake template](https://github.com/clang-retro/cmake-template):

```sh
cmake -B build -DCLANG_RETRO_TARGET=xbox
cmake --build build
```

Refer to [Start a CMake project](docs/cmake.md).

## Documentation

- [Using the SDK](docs/using.md)
- [The kernel interface](docs/kernel.md)
- [The XBE format and pe2xbe](docs/xbe.md)
- [Tests and the kernel model](docs/testing.md)
- [Building the sysroot](docs/building.md)
- [Not there yet](docs/status.md)
- [Contributing](CONTRIBUTING.md)

## License

The SDK is under the Apache License v2.0 with LLVM Exceptions, the
license of the LLVM Project. Refer to [LICENSE](LICENSE) and
[docs/license.md](docs/license.md).
