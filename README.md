# OrangeFox 12.1 bring-up for itel RS4 (S666LN)

## Evolution X 12.5 (2026-12-22) recovery test

For a fresh build, use a clean OrangeFox 12.1 checkout with this branch
at `device/itel/S666LN`. Install the Python `lz4` package and place the
matching Evolution X `vendor_boot.img` and `mcDrvModule.ko` in one directory.

```bash
cd ~/ofox
python3 device/itel/S666LN/prepare_server.py
set -o pipefail
bash device/itel/S666LN/build.sh "$HOME/rs4-evo-ofox" 2>&1 | tee ~/build-ofox-evo.log
```

The helper edits the local build envsetup and OrangeFox vendor scripts in
this dedicated checkout. It isolates temporary build files under
`~/.rs4-fox-build` and skips the upstream reference image repack. Run it
before sourcing envsetup. Do not share the environment dump or run two
builds concurrently under one account.

The directory argument selects Evolution X. The build verifies the inputs,
prepares the DTB and fstab, compiles OrangeFox and packs the recovery fragment
automatically. The last SHA-256 line identifies the output. The installer ZIP
and raw `vendor_boot.img` do not include the final overlay.

The panel is 720x1612. `OF_SCREEN_H=2400` uses the 1080-wide theme canvas.
Check `Scaling theme` in the recovery log for the R11.3 reference values
of 0.666667 horizontally and 0.671667 vertically.

### Offline reproduction with the original recovery fragment

`pack_evo.py` is a separate offline repack for the pinned RS4 build. Use the
Evolution X `vendor_boot.img` and `mcDrvModule.ko` from its EROFS
`vendor_dlkm.img` (`lib/modules/`), plus the tested LOS-based OrangeFox
image with SHA-256 prefix `eafa3387`. Requires Python 3, `lz4` (Python
package), and AOSP avbtool.

```bash
python3 pack_evo.py vendor_boot.img OrangeFox-S666LN-21cd1ea6b-vendor_boot.img \
    mcDrvModule.ko /path/to/avbtool.py OrangeFox-S666LN-EvoX-TEE-test.img
```

The recovery fragment overlays the platform's module dependency and recovery
load lists. Normal boot keeps the original platform fragment. The test removes
`--sfs-reformat` from the Trustonic service and retains ADB authentication.
The AVB footer is unsigned. Check installed vbmeta compatibility separately.
Runtime module loading, SELinux enforcing, decryption and ADB remain unverified.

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
