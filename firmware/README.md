# Firmware

Every firmware file that the images need, so that everybody can make the same ones. The builder takes them from here, and checks them with
`SHA256SUMS`. There is one folder for each chip. The licence
of this repository does **not** cover these files.

| File | What | From | Licence | SHA-256 |
|---|---|---|---|---|
| `sg2002/fip.bin` | Boot loader of the NanoKVM: first stage, OpenSBI and U-Boot. Every program in it is built from source | Built from [`soc/sg200x/boot`](../soc/sg200x/boot/README.md) | GPL-2.0-or-later, BSD-2-Clause and others, [`LICENSE.fip.bin`](sg2002/LICENSE.fip.bin) | `2a4277b542cb9d9b1ce684d1d99ba7d8d3fb458db7d9dfa648ab0797f650d0a4` |
| `sg2002/fw_vcodec/coda980.bin` | H.264 encoder of the NanoKVM. **Ours**, open | Source in [`soc/sg200x/firmware/coda980`](../soc/sg200x/firmware/coda980), revision 9 | BSD-3-Clause, [`LICENSE.coda980`](sg2002/LICENSE.coda980) | `21635a0d643c1d7c2403303e9446db92ae3750ee3e9188306d436ac95e304397` |
| `sg2002/fw_vcodec/monet.bin` | H.265 encoder of the NanoKVM. Closed. Gluur itself uses H.264 | [scpcom/sophgo-ramdisk](https://github.com/scpcom/sophgo-ramdisk/tree/a4dd5c346c3368fbd0fefc577a680942e9e4e294/rootfs/common_musl_riscv64/usr/share/fw_vcodec) | — | `90b5f8f7925369255af6349c3bb89cb1c28219b879186257460693dc66ab3457` |
| `sg2002/lib-firmware/aic8800_sdio/` | Wi-Fi and Bluetooth on NanoKVM boards with an AIC8800 chip, 59 files. Closed | [lxowalle/aic8800-sdio-firmware](https://github.com/lxowalle/aic8800-sdio-firmware/tree/c56f910044cc854d6c553bcb9a644f3bca5a4c38) | — | [`SHA256SUMS`](sg2002/SHA256SUMS) |
| `sg2002/lib-firmware/rtl_bt/` | Bluetooth on NanoKVM boards with an RTL8733BS chip, 2 files. Closed. Its Wi-Fi firmware is inside the driver | [radxa/rtkbt](https://github.com/radxa/rtkbt/tree/72ef9b75374fdde945e0a19f6aba68e13d4d426d/rtkbt-firmware/lib/firmware/rtl_bt) | — | [`SHA256SUMS`](sg2002/SHA256SUMS) |
| `rv1106/rv1106_ddr_924MHz_v1.16.bin` | Sets up the memory of the JetKVM and PicoKVM at the start. Closed; we know of no open version | [rockchip-linux/rkbin](https://github.com/rockchip-linux/rkbin/tree/3e288fe814e059dd06833495f845cab04ac20a5c/bin/rv11) | [`LICENSE.rockchip`](rv1106/LICENSE.rockchip): copying and passing on is allowed; no reverse engineering | `edd25584df4b84c692b054528fd277db34ac64337676defcad84461e720fe276` |
| `rv1106/gluur-usb.bin` | For installing over USB: runs in the memory of the JetKVM and PicoKVM while an image is written, and shows that on the display. It is not in an image. Every program in it is built from source | Built from [`soc/rv1106/boot`](../soc/rv1106/boot/README.md#installing-over-usb), where it is `usb.bin` | GPL-2.0-or-later, [`LICENSE.GPL-2.0`](../soc/LICENSE.GPL-2.0) | `c46c4bdc2999612a864e10b8123a3ca70d5ef21bdca5b94f837a01c6a23ab0e7` |
| `rv1106/rv1106_usbplug_v1.09.bin` | The same from Rockchip, which we used before. Closed | the same | the same | `d427508fa445285a8ce96071a68244f08e42db8ea370dfa62a3319a127ba33ef` |

The closed files are unchanged. They belong to their makers.
