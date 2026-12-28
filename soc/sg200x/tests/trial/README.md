# First starts on a test card

`VARIANT=trial` makes a kernel for the first starts on a card without a serial line,
where nobody is near to pull the plug. It is only for tests, never for a release.

    VARIANT=trial WORK=/some/folder soc/build.sh sg200x all
    VARIANT=trial WORK=/some/folder soc/test.sh sg200x

The watchdog is that of the normal kernel, see [SG200x](../../README.md#watchdog). This one does more:

- A serious fault, or a program that hangs in the kernel for 2 minutes, stops the kernel and restarts the card after 10 seconds.
- All messages stay in memory.

What this cannot help with: a fault before Linux, in FSBL, OpenSBI or U-Boot. They run
without a watchdog.

## The log

All messages stay in the last megabyte of memory, from address `0x8ff00000`:

| Address | What |
|---|---|
| `0x8ff00000`, 2 × 128 KB | The last messages before a crash |
| `0x8ff40000`, 256 KB | All messages of the last start |
| `0x8ffff000`, 4 KB | The newest messages from the first lines of the kernel until the serial port starts, also before pstore runs |

Linux has 254 of the 256 MB. The last two are for the second processor core, and we start
nothing on it. U-Boot and the other boot stages stay below them. `trial mark` and
`trial check` find out if the memory keeps its content when the chip restarts.

`pkg/trial` is a small program for the card. It runs on Linux 5.10 too, as root:

    trial mark        # fill the last megabyte with a pattern, then restart
    trial check       # is the pattern still there?
    trial watchdog    # start the watchdog and never feed it: the card restarts
    trial log         # what the last trial kernel said

With Linux 7.3, the log of the start before is also in `/sys/fs/pstore`.

## Order

1. With Linux 5.10: `trial mark`, restart, `trial check`.
2. With Linux 5.10: `trial mark`, then `trial watchdog`. The card must restart after
   86 seconds. Then `trial check`.
3. Only if the watchdog restarts the card: start the trial kernel once.
4. If the card comes back with Linux 5.10: `trial log`, before the next trial start.

Linux 5.10 must not have its own watchdog driver loaded in step 2, or that one feeds it.
