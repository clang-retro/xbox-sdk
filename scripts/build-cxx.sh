#!/bin/sh
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
#
# Add libc++, libc++abi and libunwind to the i686-xbox sysroot that
# build-sysroot.sh made. The libraries are static and use picolibc as the C
# library.
#
#   BIN=... LLVM_SRC=... scripts/build-cxx.sh SYSROOT
#
#   BIN       directory with clang, llvm-ar, llvm-ranlib and llvm-nm
#   LLVM_SRC  clang-retro/llvm checkout (runtimes, libcxx, libcxxabi and
#             libunwind)
#   WORK      build directory (default: ./build-xbox-cxx)
#
# The Xbox kernel has no Win32 API. With _XBOX defined, libc++ uses only
# the C library: <filesystem> and steady_clock operate through picolibc,
# with char paths as on DOS. Threads use the C11 <threads.h> of picolibc,
# on kernel threads, mutants and events. thread_local variables use
# emulated TLS (-femulated-tls), which picolibc gives. libunwind locks its
# cache with a spin lock (_LIBUNWIND_USE_C11_THREADS).
#
# Exceptions use DWARF unwind tables. libunwind is built as for bare metal:
# the linker gives the bounds of the .eh_frame section (__eh_frame_start and
# __eh_frame_end), because the kernel has no list of the loaded modules.
set -e
sysroot=${1:?usage: build-cxx.sh SYSROOT}
: "${BIN:?set BIN}" "${LLVM_SRC:?set LLVM_SRC}"
WORK=${WORK:-$PWD/build-xbox-cxx}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd) sysroot=$(cd "$sysroot" && pwd)
target=i686-pc-windows-gnu
flags="-march=pentium3 --sysroot=$sysroot -D_XBOX -fno-auto-import -femulated-tls"

# CMake's system is Generic, because there is no Win32 API. The libraries
# can't be linked into test programs before the sysroot has them, so CMake
# only compiles its checks. clang turns sized deallocation off for MinGW,
# but libc++'s memory_resource.cpp calls the sized aligned operator delete.
cmake -G Ninja -S "$LLVM_SRC/runtimes" -B "$WORK" -Wno-dev \
  -DLLVM_ENABLE_RUNTIMES="libunwind;libcxxabi;libcxx" \
  -DCMAKE_SYSTEM_NAME=Generic -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$sysroot" \
  -DCMAKE_C_COMPILER="$BIN/clang" -DCMAKE_CXX_COMPILER="$BIN/clang++" \
  -DCMAKE_ASM_COMPILER="$BIN/clang" \
  -DCMAKE_C_COMPILER_TARGET=$target -DCMAKE_CXX_COMPILER_TARGET=$target \
  -DCMAKE_ASM_COMPILER_TARGET=$target \
  -DCMAKE_C_FLAGS="$flags" -DCMAKE_CXX_FLAGS="$flags -fsized-deallocation -D_LIBUNWIND_USE_C11_THREADS" \
  -DCMAKE_ASM_FLAGS="$flags" \
  -DCMAKE_C_COMPILER_WORKS=TRUE -DCMAKE_CXX_COMPILER_WORKS=TRUE \
  -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
  -DCMAKE_AR="$BIN/llvm-ar" -DCMAKE_RANLIB="$BIN/llvm-ranlib" \
  -DCMAKE_NM="$BIN/llvm-nm" \
  -DRUNTIMES_USE_LIBC=picolibc \
  -DLIBUNWIND_USE_COMPILER_RT=ON -DLIBUNWIND_ENABLE_SHARED=OFF \
  -DLIBUNWIND_IS_BAREMETAL=ON \
  -DLIBCXXABI_USE_COMPILER_RT=ON -DLIBCXXABI_USE_LLVM_UNWINDER=ON \
  -DLIBCXXABI_ENABLE_SHARED=OFF -DLIBCXXABI_ENABLE_THREADS=ON \
  -DLIBCXXABI_HAS_CXA_THREAD_ATEXIT_IMPL=ON \
  -DLIBCXXABI_BAREMETAL=ON -DLIBCXXABI_LIBDIR_SUFFIX="" \
  -DLIBCXX_USE_COMPILER_RT=ON -DLIBCXX_ENABLE_SHARED=OFF \
  -DLIBCXX_ENABLE_THREADS=ON -DLIBCXX_HAS_C11_THREAD_API=ON \
  -DLIBCXX_ENABLE_RANDOM_DEVICE=OFF \
  -DLIBCXX_CXX_ABI=libcxxabi -DLIBCXX_ENABLE_STATIC_ABI_LIBRARY=ON \
  -DLIBCXX_LIBDIR_SUFFIX="" \
  -DLIBCXX_INCLUDE_TESTS=OFF -DLIBCXX_INCLUDE_BENCHMARKS=OFF \
  -DLIBCXX_INSTALL_MODULES=OFF -DLIBCXX_ENABLE_ABI_LINKER_SCRIPT=OFF \
  >"$WORK/cmake.log" 2>&1 || { tail -20 "$WORK/cmake.log"; exit 1; }
ninja -C "$WORK" >"$WORK/build.log" 2>&1 ||
  { grep -E 'error|FAILED' "$WORK/build.log" | head -20; exit 1; }
ninja -C "$WORK" install >/dev/null

mkdir -p "$sysroot/share/licenses"
cp "$LLVM_SRC/libcxx/LICENSE.TXT" "$sysroot/share/licenses/libcxx-LICENSE.TXT"
echo "libc++ installed in $sysroot"
