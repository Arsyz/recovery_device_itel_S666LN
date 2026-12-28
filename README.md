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
fragment and DTB, rejects ROMs that are not on kernel 6.12 or 6.18, rejects a Trustonic
driver from another kernel, and requires authenticated ADB.

### Fastboot image for one ROM kernel

The build also makes `OrangeFox-R12.0-S666LN-A17-6.18.70.img` for each
`prebuilt/vendor_boot-A17-6.18.70.img`. Create that base from the ROM build:

```bash
python3 pack_evo.py --base vendor_boot.img prebuilt/vendor_boot-A17-6.18.70.img
```

The image holds the modules of that kernel, so it fits only ROMs with the same
Android version and the same prebuilt kernel. Replace the base whenever the
kernel or the ROM's `vendor_boot` files change. Use the ZIP for other ROMs.

### Flashable ZIP

`build.sh --recovery-only` also writes `OrangeFox-R12.0-S666LN-*.zip`:

```bash
python3 device/itel/S666LN/prepare_server.py
bash device/itel/S666LN/build.sh --recovery-only
```

To make it from an existing raw image:

```bash
python3 make_zip.py RAW-DO-NOT-FLASH-vendor_boot.img prebuilt/mcDrvModule.ko OrangeFox.zip
```

The ZIP reads the `vendor_boot` of the slot that boots next, replaces only its
recovery fragment and adds the Trustonic driver. It prefers the driver of the
installed ROM. Otherwise it uses one with the same KMI (`android16-7`). It stops
without writing on other devices, other kernels, or an unknown layout.

Kernel 6.18 ROMs must list `mcDrvModule.ko` in `vendor_boot.modules.load.recovery`.
Then OrangeFox always uses the driver built with the ROM's kernel.
`make_zip.py` also lets the recovery SELinux policy accept permissions it
does not define. Without that, kernel 6.18 cannot load the touch firmware.

`recovery/root/system/bin/rs4-fox` holds that logic for both the ZIP and
"Flash current OrangeFox". `patch_source.py` points the menu and the reflash
after a ROM install to it, because stock OrangeFox copies the whole
`vendor_boot`, including the kernel modules of the other ROM. The running
recovery is kept in `/dev/rs4-fox.lz4`.

`prebuilt/mcDrvModule.ko` was built from the 6.12.119 kernel tree at
https://github.com/Arsyz/android_kernel_itel_S666LN-6.12 (GPL-2.0).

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
git clone --depth=1 -b fox_12.1 https://github.com/Arsyz/recovery_device_itel_S666LN.git device/itel/S666LN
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
