# Image for the JetKVM

This is the [image for the Luckfox PicoKVM](../luckfox-picokvm/README.md) with another name, so that the owner of a JetKVM finds it. The
files are the same, byte for byte: the boot loader finds out which of the two boards it is on.

    ./build-image.sh out/rv1106/inputs jetkvm

This writes `out/gluur-jetkvm-VERSION.img`. The other page describes the [inputs](../luckfox-picokvm/README.md#inputs), the
[features](../luckfox-picokvm/README.md#features), the storage, the layout and the tests.

It works on the JetKVM with a card slot: the picture in 19 sizes up to 1920 x 1080, the keyboard, the network and the touch screen. Nobody
tried it on the original JetKVM, which has eMMC and no card slot.
