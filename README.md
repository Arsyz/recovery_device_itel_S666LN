# OrangeFox 12.1 bring-up for itel RS4 (S666LN)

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
