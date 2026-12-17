# The XBE format and pe2xbe

An XBE is the program format of the Xbox. `tools/pe2xbe.py` makes an XBE
from a PE program that clang and lld link with `xbox.cfg`.
`tools/xbeinfo.py` shows the headers of an XBE and checks the section
digests. Both tools use `tools/xbelib.py`. The format is as
[xboxdevwiki.net](https://xboxdevwiki.net/Xbe) records it.

## What pe2xbe does

1. It reads the PE program. The program must be an i386 PE32 program at
   the base address 0x10000.
2. It makes sure that the program imports only from `xboxkrnl.exe`, and
   only by ordinal.
3. It writes the XBE headers at the start of the file. The kernel loads
   them at 0x10000:
   - the image header (0x178 bytes),
   - the certificate (0x1D0 bytes),
   - a section header for each section,
   - the section names and the shared page counters,
   - one library version entry (`CLANGRTO`, version 0),
   - the file name of the XBE, in 8-bit and in UTF-16 text.
4. It writes the data of each section at a 4 KB boundary of the file.
   The section keeps the address that it has in the PE program. The
   headers must fit before the first section. With the default section
   alignment of 4 KB, they fit for up to about 50 sections.
5. It calculates the SHA-1 digest of each section.

pe2xbe keeps out the sections that the PE program marks as discardable,
for example `.reloc`.

## The header values

| Field | Value |
| --- | --- |
| Entry point | The PE entry point, encoded with the XOR key of the kernel type. |
| Kernel thunk table | The import address table of `xboxkrnl.exe`, encoded with the XOR key. |
| Stack size | The stack reserve of the PE program (`-Wl,--stack`). |
| TLS | The TLS directory of the PE program, if it has one. |
| Initialization flags | 0. |
| Signature | 256 zero bytes. The XBE is not signed. |

The XOR keys are these:

| Kernel | Entry point key | Kernel thunk key |
| --- | --- | --- |
| Retail (default) | 0xA8FC57AB | 0x5B6D40B6 |
| Debug (`--debug`) | 0x94859D4B | 0xEFB1F152 |

## The certificate values

| Field | Value | Option |
| --- | --- | --- |
| Title name | The name of the output file without its extension. | `-t` |
| Title ID | `CR` and 16 bits of the CRC-32 of the title name. | `--title-id` |
| Version | 1 | `--version` |
| Allowed media | 0xC00000FF: all media types, also hard disk and non-secure mode. | |
| Game region | 0x80000007: all regions and manufacturing. | |
| Game ratings | 0xFFFFFFFF | |
| Keys | Zero. | |

## Section flags

Each section has the flag "preload". A section that the PE program
marks as writable gets the flag "writable". Other sections get "head
page read-only" and "tail page read-only". A section that the PE program
marks as executable gets the flag "executable".

## Reproducible output

The time stamp of the headers is the current time. Use `--timestamp 0`
(or another number) to make the same XBE each time from the same PE
program.
