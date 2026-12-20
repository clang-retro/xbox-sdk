# Not there yet

These parts are not in the SDK at this time:

- **Graphics.** There is no library for the display or the NV2A GPU.
  A program can call `AvSetDisplayMode` and write to the GPU registers
  itself.
- **Sound, controllers and network.** There are no libraries for the
  audio processor, the USB controllers or the network adapter.
- **Threads in the C library.** picolibc is built for one thread. A
  program can make kernel threads with `PsCreateSystemThreadEx`, but two
  threads must not call the C library at the same time. There is no
  thread-local storage.
- **C++ threads.** libc++ has no `std::thread` and no `std::mutex`.
  Refer to [Using the SDK](using.md).
- **Random device.** libc++ has no `std::random_device`, because the
  kernel has no source of random data.
- **Links.** The FATX file system has no links. `link` and `symlink`
  set `ENOSYS`.
- **One step to an XBE.** clang makes a PE program, and `pe2xbe.py`
  makes the XBE. A clang driver for the Xbox will do both steps.
- **Signatures.** The XBE is not signed. A retail Xbox with the original
  BIOS does not run it.
- **Tests on hardware.** The tests run in the kernel model. They do not
  run on an Xbox or in an emulator.
