# OrangeFox 12.1 bring-up for itel RS4 (S666LN)

## Kernel 6.12 ROMs

GitHub Actions (`.github/workflows/ofox.yml`) builds the recovery fragment on
every push to `fox_12.1` and uploads it as `ofox-raw`. That image is an input
for packing. Do not flash it or an installer ZIP: neither contains the modules
of the installed ROM.

Combine it with the `vendor_boot.img` of the exact ROM build that is installed,
and `mcDrvModule.ko` from the same ROM's `vendor_dlkm` (`lib/modules/`):

```bash
python3 pack_evo.py vendor_boot.img RAW-DO-NOT-FLASH-vendor_boot.img \
    /path/to/avbtool.py OrangeFox.img --module mcDrvModule.ko
```

Recovery cannot show the ADB authorization prompt. Add `--adb-key adbkey.pub` to
authorize one computer. That gives it root ADB in recovery, so do not publish
an image packed with a personal key.

The packer needs the Python `lz4` package. It keeps the ROM's platform
fragment and DTB, rejects ROMs that are not on kernel 6.12, rejects a Trustonic
driver from another kernel, and requires authenticated ADB.

To make a ZIP that can be shared, run:

```bash
python3 make_zip.py RAW-DO-NOT-FLASH-vendor_boot.img OrangeFox.zip
```

The ZIP reads the installed `vendor_boot` of the active slot, replaces only its
recovery fragment and adds the Trustonic driver of that ROM. It stops without
writing on other devices, other kernels, or an unknown layout. After installing
a ROM, reboot before flashing the ZIP so the active slot is the new one. A ROM
update replaces OrangeFox, so flash the ZIP again afterwards.

To compile and pack on a server, put both files in one directory:

```bash
python3 device/itel/S666LN/prepare_server.py
bash device/itel/S666LN/build.sh "$HOME/rs4-ofox-input"
```

Recovery reports version 99.87.36 and patch level 2099-12-31, as OrangeFox
R11.3 did when it decrypted this phone. Keep a backup before the first
decryption test, since KeyMint may upgrade keys to that patch level.

The panel is 720x1612. `OF_SCREEN_H=2400` uses the 1080-wide theme canvas;
expect `Scaling theme width 0.666667x and height 0.671667x` in recovery.log.

The AVB footer is unsigned and the installed vbmeta is not updated.

## Original LineageOS build

Run in a fresh shell after syncing OrangeFox 12.1, with the original
`~/rs4-ofox-base.tar.gz` from the LOS 24 beta2 common kernel build `21cd1ea6b`.

```bash
cd ~/ofox
git clone --depth=1 -b fox_12.1 https://github.com/Arsyz/device_itel_S666LN.git device/itel/S666LN
set -o pipefail
bash device/itel/S666LN/build.sh 2>&1 | tee ~/build-ofox.log
```

Set `RS4_JOBS` to change the default of 8. The script prepares the common
tree before envsetup. It accepts the backup archive path as its first argument.
The raw build output and any installer ZIP are intermediate artifacts.
Only `OrangeFox-S666LN-21cd1ea6b-vendor_boot.img` in the product output
combines the original LOS platform ramdisk and DTB with the new recovery.
Keep the matching boot, dtbo, and module partitions. The hash footer does
not update the installed vbmeta or authorize the new image. Verify the
image, recovery security settings, bootloader access and rollback path before
any device test. No flashing is performed.

Product configuration adapted from KimelaZX/recovery_device_itel_S666LN
at `6d2e1f5a76b1c861ef099d69da7546089c9fdba0`. Common MT6789 files from
ofaaa008/twrp_device_transsion_mt6789-common are fetched at the revision
in `build.sh`. No 5.10 modules are imported.
