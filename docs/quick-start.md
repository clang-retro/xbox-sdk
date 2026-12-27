# Quick start

1. Build the sysroot. Refer to [Building the sysroot](building.md).
2. Put `cfg/xbox.cfg` in the directory of clang.
3. Compile the program and make the XBE file:

    ```sh
    clang --config=xbox.cfg -O2 hello.c -o hello.exe
    python3 tools/pe2xbe.py hello.exe -o default.xbe
    ```

4. Run the program without an Xbox, in the kernel model:

    ```sh
    python3 tools/xbe-run.py default.xbe
    ```

5. Copy `default.xbe` to an Xbox that runs unsigned programs, or open it
   in an emulator.

To start a CMake project, use the
[CMake template](https://github.com/clang-retro/cmake-template):

```sh
cmake -B build -DCLANG_RETRO_TARGET=xbox
cmake --build build
```

Refer to [Start a CMake project](cmake.md).
