#!/bin/sh
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
#
# Build the i686-xbox sysroot: picolibc with its Xbox layer, the
# compiler-rt builtins, the Xbox kernel headers, the kernel import
# library (libxboxkrnl.a) and the C++ libraries (libc++, libc++abi and
# libunwind), all for the Pentium III of the Xbox.
#
#   BIN=... LLVM_SRC=... PICOLIBC_SRC=... ./build-sysroot.sh OUT
#
#   BIN           directory with clang, llvm-ar, llvm-dlltool and the other
#                 LLVM tools
#   LLVM_SRC      clang-retro/llvm checkout (compiler-rt and the C++
#                 libraries)
#   PICOLIBC_SRC  clang-retro/picolibc checkout
#   WORK          build directory (default: ./build-xbox)
#
# OUT gets include/ (picolibc, xboxkrnl/ and c++/v1/), lib/libc.a,
# lib/libm.a, lib/libclang_rt.builtins.a, lib/libxboxkrnl.a, lib/libc++.a,
# lib/libc++abi.a, lib/libunwind.a, share/xbox-sdk/ (the XBE tools) and
# share/licenses/. Everything in it can be redistributed.
set -e
out=${1:?usage: build-sysroot.sh OUT}
: "${BIN:?set BIN}" "${LLVM_SRC:?set LLVM_SRC}" "${PICOLIBC_SRC:?set PICOLIBC_SRC}"
here=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$PWD/build-xbox}
mkdir -p "$out/include" "$out/lib" "$WORK"
out=$(cd "$out" && pwd) WORK=$(cd "$WORK" && pwd)
PATH=$BIN:$PATH
export PATH
target=i686-pc-windows-gnu
cpu=pentium3

# picolibc, with its Xbox layer (libos/xbox) in libc.a.
rm -rf "$WORK/picolibc" "$WORK/picolibc-install"
meson setup "$WORK/picolibc" "$PICOLIBC_SRC" \
  --cross-file "$PICOLIBC_SRC/scripts/cross-clang-i686-xbox.txt" \
  -Dc_std=c11 -Dos-xbox=true -Dinitfini-array=false -Dmultilib=false \
  -Dpicocrt=false -Dsemihost=false -Dtests=false -Dposix-console=true \
  -Dsingle-thread=false -Dthread-local-storage=true \
  -Dthread-local-storage-api=false -Dspecsdir=none \
  -Dmb-capable=true -Dio-long-long=true -Dio-pos-args=true \
  --prefix="$WORK/picolibc-install" >"$WORK/picolibc.log" 2>&1 ||
  { tail -20 "$WORK/picolibc.log"; exit 1; }
ninja -C "$WORK/picolibc" install >>"$WORK/picolibc.log" 2>&1 ||
  { grep -E 'error|FAILED' "$WORK/picolibc.log" | head -20; exit 1; }
cp -R "$WORK/picolibc-install/include/." "$out/include/"
cp "$WORK/picolibc-install/lib/libc.a" "$WORK/picolibc-install/lib/libm.a" \
  "$out/lib/"

# compiler-rt builtins: 64-bit division, the stack probe (__chkstk_ms) and
# the other helpers that clang calls.
cmake -G Ninja -S "$LLVM_SRC/compiler-rt/lib/builtins" -B "$WORK/builtins" \
  -DCMAKE_SYSTEM_NAME=Windows -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER="$BIN/clang" -DCMAKE_ASM_COMPILER="$BIN/clang" \
  -DCMAKE_C_COMPILER_TARGET=$target -DCMAKE_ASM_COMPILER_TARGET=$target \
  -DCMAKE_C_FLAGS="-march=$cpu --sysroot=$out" \
  -DCMAKE_ASM_FLAGS="-march=$cpu --sysroot=$out" \
  -DCMAKE_AR="$BIN/llvm-ar" -DCMAKE_RANLIB="$BIN/llvm-ranlib" \
  -DCMAKE_NM="$BIN/llvm-nm" \
  -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
  -DCOMPILER_RT_DEFAULT_TARGET_ONLY=ON -DCOMPILER_RT_OS_DIR=xbox \
  -DCOMPILER_RT_BAREMETAL_BUILD=ON \
  -DLLVM_CMAKE_DIR="$BIN/../lib/cmake/llvm" >"$WORK/builtins.log" 2>&1 ||
  { tail -20 "$WORK/builtins.log"; exit 1; }
ninja -C "$WORK/builtins" >>"$WORK/builtins.log" 2>&1 ||
  { grep -E 'error|FAILED' "$WORK/builtins.log" | head -20; exit 1; }
cp "$(find "$WORK/builtins/lib" -name 'libclang_rt.builtins*.a' | head -n 1)" \
  "$out/lib/libclang_rt.builtins.a"

# The kernel headers and the import library, from kernel/xboxkrnl.spec.
cp -R "$here/include/." "$out/include/"
llvm-dlltool -m i386 -d "$here/kernel/xboxkrnl.def" -l "$out/lib/libxboxkrnl.a"

# The C++ libraries.
WORK=$WORK/cxx sh "$here/scripts/build-cxx.sh" "$out"

# The XBE tools: pe2xbe.py, xbeinfo.py and xbe-run.py, with their modules
# and the export list.
mkdir -p "$out/share/xbox-sdk/tools" "$out/share/xbox-sdk/kernel"
for f in pe2xbe.py xbeinfo.py xbe-run.py xbelib.py kernelspec.py; do
  cp "$here/tools/$f" "$out/share/xbox-sdk/tools/"
done
cp "$here/kernel/xboxkrnl.spec" "$out/share/xbox-sdk/kernel/"

# The licences.
mkdir -p "$out/share/licenses"
cp "$here/LICENSE" "$out/share/licenses/xbox-sdk-LICENSE"
cp "$PICOLIBC_SRC/COPYING.picolibc" "$out/share/licenses/picolibc-COPYING"
cp "$LLVM_SRC/compiler-rt/LICENSE.TXT" "$out/share/licenses/compiler-rt-LICENSE"
echo "sysroot written to $out"
