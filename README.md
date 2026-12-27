# xbox-sdk

[![built with clang-retro](https://clang-retro.github.io/assets/brand/badges/built-with.svg)](https://clang-retro.github.io/)

The Xbox SDK lets you make programs for the original Xbox (2001) with
clang from [clang-retro/llvm](https://github.com/clang-retro/llvm). The
SDK has a C library, the interface to all of the kernel exports, a tool
that makes XBE files, and a kernel model that runs XBE files in tests.
We wrote all of the files. The SDK does not use the Microsoft XDK, and
you can redistribute all of the files.

## Get started

- [Quick start](docs/quick-start.md)
- [Start a CMake project](docs/cmake.md).
- [Build the sysroot](docs/building.md)

## Documentation

- [Using the SDK](docs/using.md)
- [The kernel interface](docs/kernel.md)
- [The XBE format and pe2xbe](docs/xbe.md)
- [Tests and the kernel model](docs/testing.md)
- [Not done yet](docs/status.md)
- [Contributing](CONTRIBUTING.md)

## License

The SDK is under the Apache License v2.0 with LLVM Exceptions, the
license of the LLVM Project. Refer to [LICENSE](LICENSE) and [docs/license.md](docs/license.md).
