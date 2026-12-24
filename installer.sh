#!/system/bin/sh
# Install OrangeFox into the vendor_boot of the installed RS4 kernel 6.12 ROM.
# Only the recovery fragment changes. The ROM modules and DTB are kept as is.
OUTFD=$2
ZIP=$3
RECOVERY_SHA256=@RECOVERY@
MAGISKBOOT_SHA256=@MAGISKBOOT@
DEP=lib/modules/modules.dep
LOAD=lib/modules/modules.load.recovery
DRIVER=lib/modules/mcDrvModule.ko
mounted=

ui() {
    if [ -e "/proc/self/fd/$OUTFD" ]; then
        echo "ui_print $1" >> "/proc/self/fd/$OUTFD"
        echo "ui_print" >> "/proc/self/fd/$OUTFD"
    else
        echo "$1"
    fi
}

cleanup() {
    cd /
    [ -n "$mounted" ] && umount "$mounted"
    [ -n "$work" ] && rm -rf "$work"
}

fail() {
    ui "ERROR: $1"
    [ -n "$written" ] || ui "vendor_boot was not changed."
    cleanup
    exit 1
}

sum() { set -- $(sha256sum "$1"); echo "$1"; }
vermagic() { grep -a -o 'vermagic=[^ ]*' "$1" | head -n 1; }

ui "OrangeFox 12.1 for itel RS4, kernel 6.12"
work=$(mktemp -d "${RS4_TMP:-/tmp}/rs4fox.XXXXXX") || { work=; fail "No temporary folder"; }
cd "$work" || fail "No temporary folder"

device=
for p in ro.product.device ro.product.vendor.device ro.build.product; do
    [ "$(getprop $p)" = S666LN ] && device=1
done
[ -n "$device" ] || fail "This is not an S666LN"
slot=$(getprop ro.boot.slot_suffix)
case "$slot" in _a|_b) ;; *) fail "Unknown slot";; esac
# RS4_TARGET lets the whole script run against a copy of the partition.
target=${RS4_TARGET:-/dev/block/by-name/vendor_boot$slot}
[ -e "$target" ] || fail "vendor_boot$slot not found"
ui "Slot: $slot"

unzip -o "$ZIP" magiskboot recovery.lz4 -d "$work" >/dev/null || fail "Cannot read the ZIP"
[ "$(sum magiskboot)" = "$MAGISKBOOT_SHA256" ] || fail "Damaged ZIP"
[ "$(sum recovery.lz4)" = "$RECOVERY_SHA256" ] || fail "Damaged ZIP"
chmod 755 magiskboot
mb=$work/magiskboot

ui "Reading the installed vendor_boot"
cat "$target" > old.img || fail "Cannot read vendor_boot"
size=$(stat -c %s old.img)
[ "$size" = 67108864 ] || fail "Unexpected vendor_boot size"
mkdir old new || fail "No space"
cd old
"$mb" unpack -n ../old.img >/dev/null 2>&1 || fail "Unknown vendor_boot format"
for f in vendor_ramdisk_.cpio vendor_ramdisk_recovery.cpio dtb ramdisk_table; do
    [ -s $f ] || fail "Unexpected vendor_boot layout"
done
cd ..

"$mb" decompress old/vendor_ramdisk_.cpio platform.cpio >/dev/null 2>&1 || fail "Cannot read the ROM modules"
"$mb" cpio platform.cpio "extract $DEP dep" "extract $LOAD load" "extract lib/modules/sc8548.ko sample.ko" >/dev/null 2>&1
[ -s dep ] && [ -s load ] && [ -s sample.ko ] || fail "Unexpected ROM module layout"
kernel=$(vermagic sample.ko)
case "$kernel" in vermagic=6.12.*) ;; *) fail "This ROM does not use kernel 6.12";; esac
ui "ROM kernel: ${kernel#vermagic=}"

"$mb" decompress recovery.lz4 recovery.cpio >/dev/null 2>&1 || fail "Cannot unpack OrangeFox"
if "$mb" cpio platform.cpio "exists $DRIVER" >/dev/null 2>&1; then
    grep -q mcDrvModule load || fail "The ROM does not load its Trustonic driver"
else
    # Decryption needs the ROM's own Trustonic driver.
    for f in /vendor_dlkm/lib/modules /vendor/lib/modules; do
        [ -s driver.ko ] || cat $f/mcDrvModule.ko > driver.ko 2>/dev/null
    done
    if [ ! -s driver.ko ] && [ -e "/dev/block/mapper/vendor_dlkm$slot" ]; then
        mkdir dlkm
        for t in erofs ext4; do
            [ -n "$mounted" ] || { mount -t $t -o ro "/dev/block/mapper/vendor_dlkm$slot" dlkm 2>/dev/null && mounted=$work/dlkm; }
        done
        cat dlkm/lib/modules/mcDrvModule.ko > driver.ko 2>/dev/null
    fi
    if [ "$(vermagic driver.ko)" != "$kernel" ]; then
        # An earlier OrangeFox install may still hold the matching driver.
        rm -f driver.ko
        "$mb" decompress old/vendor_ramdisk_recovery.cpio oldrec.cpio >/dev/null 2>&1
        "$mb" cpio oldrec.cpio "extract $DRIVER driver.ko" >/dev/null 2>&1
        rm -f oldrec.cpio
    fi
    [ -s driver.ko ] || fail "Trustonic driver not found in the ROM"
    [ "$(vermagic driver.ko)" = "$kernel" ] || fail "Trustonic driver is from another kernel"
    echo "/lib/modules/mcDrvModule.ko:" >> dep
    echo "mcDrvModule.ko" >> load
    "$mb" cpio recovery.cpio "add 0644 $DRIVER driver.ko" "add 0644 $DEP dep" "add 0644 $LOAD load" >/dev/null 2>&1 || fail "Cannot add the Trustonic driver"
fi

ui "Building the new vendor_boot"
"$mb" compress=lz4_legacy recovery.cpio fox.lz4 >/dev/null 2>&1 || fail "Cannot compress OrangeFox"
rm -f platform.cpio recovery.cpio recovery.lz4
platform=$(sum old/vendor_ramdisk_.cpio); dtb=$(sum old/dtb); fox=$(sum fox.lz4)
mv fox.lz4 old/vendor_ramdisk_recovery.cpio
cd old
"$mb" repack -n ../old.img ../new.img >/dev/null 2>&1 || fail "Cannot build vendor_boot"
cd ../new
[ "$(stat -c %s ../new.img)" = "$size" ] || fail "New image has the wrong size"
"$mb" unpack -n ../new.img >/dev/null 2>&1 || fail "New image is not readable"
[ "$(sum vendor_ramdisk_.cpio)" = "$platform" ] || fail "ROM modules changed"
[ "$(sum dtb)" = "$dtb" ] || fail "DTB changed"
[ "$(sum vendor_ramdisk_recovery.cpio)" = "$fox" ] || fail "OrangeFox changed"
cd ..

backup=${RS4_BACKUP:-/data/media/0/OrangeFox-backup}
name=$backup/vendor_boot$slot-$(date +%Y%m%d-%H%M%S).img
if { [ -n "$RS4_BACKUP" ] || grep -q ' /data ' /proc/mounts; } && mkdir -p "$backup" 2>/dev/null &&
        cat old.img > "$name" 2>/dev/null && [ "$(sum "$name")" = "$(sum old.img)" ]; then
    ui "Backup: $name"
else
    rm -f "$name" 2>/dev/null
    ui "WARNING: storage is locked, no backup was saved."
    ui "Your ROM ZIP holds the original vendor_boot."
fi

ui "Writing vendor_boot$slot"
want=$(sum new.img)
written=1
[ -b "$target" ] && blockdev --setrw "$target" 2>/dev/null
dd if=new.img of="$target" bs=1048576 conv=notrunc 2>/dev/null
sync
[ -b "$target" ] && blockdev --flushbufs "$target" 2>/dev/null
if [ "$(sum "$target")" != "$want" ]; then
    ui "Write failed, restoring the old vendor_boot"
    dd if=old.img of="$target" bs=1048576 conv=notrunc 2>/dev/null
    sync
    [ "$(sum "$target")" = "$(sum old.img)" ] && fail "Old vendor_boot restored" || fail "Restore failed. Do not reboot, flash vendor_boot by fastboot"
fi
cleanup
ui "Done. Reboot to recovery to open OrangeFox."
exit 0
