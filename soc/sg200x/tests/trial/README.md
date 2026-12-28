# First starts on a test card

`VARIANT=trial` makes a kernel for the first starts on a card without a serial line,
where nobody is near to pull the plug. It is only for tests, never for a release.

    VARIANT=trial WORK=/some/folder soc/build.sh sg200x all
    VARIANT=trial WORK=/some/folder soc/test.sh sg200x

The watchdog is that of the normal kernel, see [SG200x](../../README.md#watchdog). This one does more:

- A serious fault, or a program that hangs in the kernel for 2 minutes, stops the kernel and restarts the card after 10 seconds.
- All messages stay in memory, whatever `loglevel` says, and also those before pstore starts.

What this cannot help with: a fault before Linux, in FSBL, OpenSBI or U-Boot. They run
without a watchdog.

## The log

All messages stay near the end of memory, from address `0x8ff00000`:

| Address | What |
|---|---|
| `0x8ff00000`, 2 × 128 KB | The last messages before a crash |
| `0x8ff40000`, 256 KB | All messages of the last start |
| `0x8ff80000`, 4 KB | The newest messages from the first lines of the kernel until the serial port starts, also before pstore runs |

Linux has 254 of the 256 MB. The last two are for the second processor core, and we start
nothing on it. Something else may use the end of them, so the
log stays below `0x8ff81000`.

Memory mostly keeps its content over a restart. On a NanoKVM PCIe, one of several restarts lost
2 KB at `0x1c800` of each 128 KB, and another one a word at `0x8fffff00`. So the headers of the
log are at the start of each 128 KB. The error correction of pstore is off: it repairs a few bytes
in a block, not a hole of 2 KB. `trial mark` and
`trial check` find out if the memory keeps its content when the chip restarts.

`pkg/trial` is a small program for the card. It runs on Linux 5.10 too, as root:

    trial mark        # fill the last megabyte with a pattern, then restart
    trial check       # is the pattern still there? Shows the addresses where it is not
    trial watchdog    # start the watchdog and never feed it: the card restarts after 86 seconds
    trial watchdog N  # the same after 2^(16 + N) steps of 25 MHz: 10 is 2.7 seconds, 0 is 2.6 milliseconds
    trial log         # what the last trial kernel said

With Linux 7.3, the log of the start before is also in `/sys/fs/pstore`.

## Order

1. With Linux 5.10: `trial mark`, restart, `trial check`.
2. With Linux 5.10: `trial mark`, then `trial watchdog`. The card must restart after
   86 seconds. Then `trial check`.
3. With Linux 5.10: `sync`, then `trial watchdog 10`, and once more with `trial watchdog 0`.
   The way to Linux takes longer than that. So if the card comes back, the restart has
   stopped the watchdog. If not, it restarts for ever, until somebody pulls the plug.
   Linux 7.3 restarts with the time of `0`.
4. Only if the card came back each time: start the trial kernel once.
5. If the card comes back with Linux 5.10: `trial log`, before the next trial start.

In steps 2 and 3, nothing else may feed the watchdog. In our images with Linux 5.10,
`gluur-card guard` does so every 5 seconds: `pkill -STOP -f '[g]luur-card guard'` first. Without
the brackets, it also stops a shell that has these words in its own command, as over SSH.
