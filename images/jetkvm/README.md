# Image for the JetKVM

The complete system of the [image for the Luckfox PicoKVM](../picokvm/README.md), which has the same chip. Only the device tree and the
name of the board are different.

> [!WARNING]
> **This was not tried on a JetKVM yet.** The [image for the PicoKVM](../picokvm/README.md) says what is
> missing in this repository. That holds for this image too.

    ./build-image.sh out/rv1106/inputs jetkvm

This writes `out/gluur-jetkvm-VERSION.img`. The [inputs](../picokvm/README.md#inputs), the storage, the layout and the tests are the same
as for the other image; its page describes them. So are the [features](../picokvm/README.md#features).
