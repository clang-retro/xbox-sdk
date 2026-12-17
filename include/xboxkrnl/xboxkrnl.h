/* SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */
/* Copyright (c) 2026 clang-retro contributors */
/*
 * The interface of the Xbox kernel (xboxkrnl.exe): its types and all of
 * its exports. Programs import the exports by ordinal through
 * libxboxkrnl.a. The XBE loader of the kernel writes their addresses into
 * the kernel thunk table when it loads the program.
 */
#ifndef XBOXKRNL_XBOXKRNL_H
#define XBOXKRNL_XBOXKRNL_H

#include <xboxkrnl/types.h>
#include <xboxkrnl/exports.h>

#endif /* XBOXKRNL_XBOXKRNL_H */
