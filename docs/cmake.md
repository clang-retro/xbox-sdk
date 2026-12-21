# Start a CMake project

The [clang-retro CMake template](https://github.com/clang-retro/cmake-template) is a blank project. You give it the name of the platform, and it builds a program for that platform.

## Make the project

1. On GitHub, open [cmake-template](https://github.com/clang-retro/cmake-template) and click **Use this template**. Or copy the repository.

2. Install clang-retro. Build the sysroot and copy `cfg/xbox.cfg` to the `bin` directory of clang. Refer to [Building](building.md).

3. Build:

    ```sh
    cmake -B build -DCLANG_RETRO_TARGET=xbox
    cmake --build build
    ```

Then make the Xbox program: `python3 tools/pe2xbe.py build/hello.exe -o default.xbe`.

## Platform names

Give one of these names to `CLANG_RETRO_TARGET`:

| Name |
| --- |
| `xbox` |

The template has the [list of all names](https://github.com/clang-retro/cmake-template/blob/main/docs/targets.md).

You can also write the name on the `CLANG_RETRO_TARGET` line of `CMakeLists.txt`. To change the platform, use a new build directory.

## A project that you have

Copy `cmake/clang-retro.cmake` from the template into your project. Then:

```sh
cmake -B build -DCMAKE_TOOLCHAIN_FILE=cmake/clang-retro.cmake -DCLANG_RETRO_TARGET=xbox
```

[How the template works](https://github.com/clang-retro/cmake-template/blob/main/docs/usage.md) tells what the toolchain file does and which settings it has.
