/* SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */
/* Copyright (c) 2026 clang-retro contributors */
/*
 * Show information from the Xbox kernel: its version, the memory and the
 * time. The program calls the kernel directly through <xboxkrnl/xboxkrnl.h>.
 */
#include <stdio.h>
#include <xboxkrnl/xboxkrnl.h>

int
main(void)
{
    printf("Kernel %u.%u.%u.%u\n", XboxKrnlVersion.Major, XboxKrnlVersion.Minor,
           XboxKrnlVersion.Build, XboxKrnlVersion.Qfe);

    MM_STATISTICS mm = { .Length = sizeof(mm) };
    if (NT_SUCCESS(MmQueryStatistics(&mm)))
        printf("Memory: %lu MB, %lu KB free\n", mm.TotalPhysicalPages / 256,
               mm.AvailablePages * 4);

    LARGE_INTEGER now;
    TIME_FIELDS   tf;
    KeQuerySystemTime(&now);
    RtlTimeToTimeFields(&now, &tf);
    printf("Time: %04d-%02d-%02d %02d:%02d:%02d UTC\n", tf.Year, tf.Month, tf.Day,
           tf.Hour, tf.Minute, tf.Second);
    printf("Started from: %.*s\n", XeImageFileName.Length, XeImageFileName.Buffer);
    return 0;
}
