#!/bin/sh
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
# Copyright (c) 2026 clang-retro contributors
#
# Build the examples and the tests, make XBEs of them, and run them in
# tools/xbe-run.py, a model of the Xbox kernel on an emulated CPU
# (pip install unicorn).
#
#   CC=.../bin/clang CFG=.../xbox.cfg tests/run-tests.sh [OUT]
#
# CC is clang from the clang-retro toolchain. The C++26, file system and
# thread tests use clang++ next to it. CFG is the xbox.cfg config
# file next to it, or another one with the sysroot in its --sysroot line.
# OUT (default ./tests-out) gets the programs and their output.
set -e
here=$(cd "$(dirname "$0")/.." && pwd)
CC=${CC:-clang}
CFG=${CFG:-xbox.cfg}
out=${1:-$PWD/tests-out}
mkdir -p "$out"
out=$(cd "$out" && pwd)
fail=0

# Print a line for a check that passed.
ok() { echo "ok   $*"; }
# Print a line for a check that failed and record the failure.
bad() { echo "FAIL $*"; fail=1; }

# Build $1.c (or $1.cpp, with clang++) as $2.xbe with the options in $3.
build() {
  src=$here/$1.c cc=$CC
  [ -f "$here/$1.cpp" ] && src=$here/$1.cpp cc=${CC%clang}clang++
  if $cc --config="$CFG" $3 -Wall -Wextra -Werror "$src" -o "$out/$2.exe" &&
     python3 "$here/tools/pe2xbe.py" "$out/$2.exe" -o "$out/$2.xbe" &&
     python3 "$here/tools/xbeinfo.py" "$out/$2.xbe" >"$out/$2.info"; then
    ok "build $2"
  else
    bad "build $2"
  fi
}

# Run $1.xbe; its output must have the line $2.
run() {
  if python3 "$here/tools/xbe-run.py" --timeout 120 "$out/$1.xbe" >"$out/$1.out" 2>"$out/$1.err" &&
     grep -qx "$2" "$out/$1.out"; then
    ok "run $1"
  else
    bad "run $1"
    cat "$out/$1.out" "$out/$1.err"
  fi
}

for opt in -O0 -O2 -Os; do
  build tests/libc-test "libc-test$opt" "$opt"
  run "libc-test$opt" "done 0 failures"
done
for opt in -O0 -O2; do
  build tests/cxx26 "cxx26$opt" "$opt -std=c++2c"
  run "cxx26$opt" "cxx26: ALL PASSED (0 failures)"
  build tests/files "files$opt" "$opt -std=c++2c"
  run "files$opt" "files: ALL PASSED (0 failures)"
  build tests/threads "threads$opt" "$opt -std=c++2c"
  run "threads$opt" "threads: ALL PASSED (0 failures)"
done
build examples/hello hello -Os
run hello "Hello, world!"
build examples/sysinfo sysinfo -Os
run sysinfo "Kernel 1.0.5838.1"

[ $fail = 0 ] && echo "all tests passed" || echo "some tests failed"
exit $fail
