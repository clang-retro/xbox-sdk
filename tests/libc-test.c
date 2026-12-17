/* SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */
/* Copyright (c) 2026 clang-retro contributors */
/*
 * Checks of the C library and of the kernel calls on the Xbox. Each check
 * prints "ok NAME" or "FAIL NAME"; the last line is "done N failures".
 * tests/run-tests.sh runs it in tools/xbe-run.py.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <xboxkrnl/xboxkrnl.h>

static int failures;

/* Print the result of the check NAME. */
static void
check(int ok, const char *name)
{
    printf("%s %s\n", ok ? "ok" : "FAIL", name);
    if (!ok)
        failures++;
}

/* Compare two ints, for qsort. */
static int
cmp_int(const void *a, const void *b)
{
    return *(const int *)a - *(const int *)b;
}

static volatile LONG thread_value;

/* The start routine of the thread check. */
static VOID NTAPI
thread_start(PVOID context)
{
    LARGE_INTEGER delay = { .QuadPart = -10000 }; /* 1 ms */
    KeDelayExecutionThread(KernelMode, FALSE, &delay);
    InterlockedExchange(&thread_value, (LONG)(uintptr_t)context);
    PsTerminateSystemThread(STATUS_SUCCESS);
}

/* Check the formatted output, with 64-bit and floating-point values. */
static void
test_printf(void)
{
    char buf[128];
    snprintf(buf, sizeof(buf), "%d %u %x %lld %.3f %e %s %c %5.2s|", -42, 42u, 0xbeefu,
             -1234567890123LL, 3.14159, 1e10, "str", 'z', "abc");
    check(!strcmp(buf, "-42 42 beef -1234567890123 3.142 1.000000e+10 str z    ab|"), "snprintf");
    long long q = 1234567890123LL;
    check(q / 1000 == 1234567890LL && q % 1000 == 123, "64-bit division");
    check(fabs(sqrt(2.0) - 1.41421356) < 1e-6 && fabs(sinf(0.5f) - 0.4794255f) < 1e-6f,
          "libm");
}

/* Check the heap. */
static void
test_heap(void)
{
    char *small = malloc(16);
    char *big = malloc(4 << 20);
    check(small && big, "malloc");
    if (big) {
        memset(big, 0x5a, 4 << 20);
        check(big[(4 << 20) - 1] == 0x5a, "large block");
    }
    small = realloc(small, 100000);
    check(small != NULL, "realloc");
    free(small);
    free(big);
    int v[] = { 5, 3, 9, 1, 7 };
    qsort(v, 5, sizeof(int), cmp_int);
    check(v[0] == 1 && v[4] == 9, "qsort");
}

/* Check the files and the directories. */
static void
test_files(void)
{
    check(mkdir("E:\\clang-retro", 0777) == 0, "mkdir");
    FILE *f = fopen("E:/clang-retro/a.txt", "w");
    check(f != NULL, "fopen w");
    if (f) {
        fprintf(f, "line 1\n");
        fclose(f);
    }
    f = fopen("E:/clang-retro/a.txt", "a");
    if (f) {
        fprintf(f, "line 2\n");
        fclose(f);
    }
    struct stat st;
    check(stat("E:\\clang-retro\\a.txt", &st) == 0 && st.st_size == 14 && S_ISREG(st.st_mode),
          "stat");
    int fd = open("E:/clang-retro/a.txt", O_RDONLY);
    char buf[32] = "";
    check(fd >= 0 && lseek(fd, 7, SEEK_SET) == 7 && read(fd, buf, 6) == 6 &&
              !memcmp(buf, "line 2", 6),
          "lseek and read");
    check(fd >= 0 && lseek(fd, 0, SEEK_END) == 14, "lseek end");
    close(fd);
    check(rename("E:/clang-retro/a.txt", "E:/clang-retro/b.txt") == 0, "rename");
    check(stat("E:/clang-retro/a.txt", &st) == -1 && errno == ENOENT, "ENOENT");
    check(chdir("E:\\clang-retro") == 0 && stat("b.txt", &st) == 0, "chdir");
    check(getcwd(buf, sizeof(buf)) && !strcmp(buf, "E:\\clang-retro"), "getcwd");
    check(stat("..\\clang-retro\\.\\b.txt", &st) == 0, "relative path");
    check(unlink("b.txt") == 0, "unlink");
    chdir("D:\\");
    check(rmdir("E:/clang-retro") == 0, "rmdir");
    f = fopen("D:\\here.txt", "w");
    check(f != NULL, "write to D:");
    if (f)
        fclose(f);
}

/* Check the time functions. */
static void
test_time(void)
{
    time_t t = time(NULL);
    check(t > 1500000000, "time");
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    struct timespec ten_ms = { 0, 10000000 };
    nanosleep(&ten_ms, NULL);
    clock_gettime(CLOCK_MONOTONIC, &b);
    long long ns = (b.tv_sec - a.tv_sec) * 1000000000LL + (b.tv_nsec - a.tv_nsec);
    check(ns >= 10000000, "nanosleep");
}

/* Check a kernel thread and a wait for it. */
static void
test_thread(void)
{
    HANDLE   thread;
    NTSTATUS s = PsCreateSystemThreadEx(&thread, 0, 65536, 0, NULL, thread_start, (PVOID)1234,
                                        FALSE, FALSE, NULL);
    check(NT_SUCCESS(s), "PsCreateSystemThreadEx");
    if (NT_SUCCESS(s)) {
        check(NT_SUCCESS(NtWaitForSingleObject(thread, FALSE, NULL)) && thread_value == 1234,
              "thread and wait");
        NtClose(thread);
    }
}

int
main(void)
{
    jmp_buf jb;
    volatile int jumped = 0;
    if (setjmp(jb) == 0) {
        jumped = 1;
        longjmp(jb, 1);
    }
    check(jumped == 1, "setjmp");
    test_printf();
    test_heap();
    test_files();
    test_time();
    test_thread();
    printf("done %d failures\n", failures);
    return failures != 0;
}
