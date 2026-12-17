/* SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */
/* Copyright (c) 2026 clang-retro contributors */
/*
 * Hello, world for the Xbox. The output goes to DbgPrint: a debugger, an
 * emulator log or tools/xbe-run.py shows it.
 *
 *   clang --config=xbox.cfg -Os hello.c -o hello.exe
 *   python3 pe2xbe.py hello.exe -o default.xbe
 */
#include <stdio.h>

int
main(void)
{
    printf("Hello, world!\n");
    return 0;
}
