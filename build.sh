#!/usr/bin/env bash
# Run from the root of a synced OrangeFox 12.1 checkout.
# Usage: build.sh [ROM input directory | LOS archive | --recovery-only]
set -eo pipefail
dt=device/itel/S666LN
common=device/transsion/mt6789-common
rev=804853ae03f48e9446a7409552f02c7a3933a445
mark=$rev-bsg
base=${1:-"$HOME/rs4-ofox-base.tar.gz"}
[[ -f build/envsetup.sh && -f bootable/recovery/Android.mk && -f "$dt/BoardConfig.mk" ]] ||
    { echo "Run from the synced OrangeFox root"; exit 1; }
if [[ "$base" == --recovery-only ]]; then
    echo "RS4: building the flashable ZIP with the committed DTB, fstab and driver"
    rs4_python=$(type -P python3)
    "$rs4_python" -c 'import lz4.block' || { echo "Install python3-lz4 first"; exit 1; }
elif [[ -d "$base" ]]; then
    # envsetup may prepend AOSP's Python, which lacks the user's lz4 module.
    rs4_python=$(type -P python3)
    "$rs4_python" "$dt/pack_evo.py" --prepare "$base"
else
    python3 "$dt/pack.py" "$base"
fi

python3 "$dt/patch_source.py"

# Export a pinned common tree without its X6837-specific setup hooks.
if [[ ! -e "$common" ]]; then
    mkdir -p device/transsion
    rs4_tmp=$(mktemp -d "$PWD/device/transsion/.rs4.XXXXXXXX")
    trap 'rm -rf -- "$rs4_tmp"' EXIT
    tmp=$rs4_tmp
    git init -q "$tmp/src"
    git -C "$tmp/src" fetch --depth=1 https://github.com/ofaaa008/twrp_device_transsion_mt6789-common.git "$rev"
    mkdir "$tmp/tree"
    git -C "$tmp/src" archive "$rev" common.mk BoardConfigCommon.mk bootctrl mtk_plpath_utils recovery system.prop |
        tar -xf - -C "$tmp/tree"
    # Keep the common tree's version and patch level overrides. Trustonic KeyMint
    # can reject keys from a newer ROM when recovery reports Android 12 / 2022-04.
    sed -i '/^ALLOW_MISSING_DEPENDENCIES/d' "$tmp/tree/BoardConfigCommon.mk"
    sed -i '/^\/dev\/block\/by-name\/tranfs/d' "$tmp/tree/recovery/root/system/etc/recovery.fstab"
    cp "$dt/prebuilt/fstab.mt6789" "$tmp/tree/recovery/root/first_stage_ramdisk/"
    # Kernel 6.12 has no MediaTek UFS query ioctl, so switch the preloader over ufs-bsg.
    cp "$dt/bootctrl/boot_region_control.cpp" "$tmp/tree/bootctrl/"
    echo "$mark" > "$tmp/tree/.rs4-base"
    mv -T "$tmp/tree" "$common"
    rm -rf -- "$rs4_tmp"
    trap - EXIT
fi
[[ -f "$common/.rs4-base" && $(cat "$common/.rs4-base") == "$mark" ]] ||
    { echo "Unexpected common tree: $common; refusing to overwrite"; exit 1; }
cmp "$dt/prebuilt/fstab.mt6789" "$common/recovery/root/first_stage_ramdisk/fstab.mt6789" ||
    { echo "Existing common tree has a different fstab"; exit 1; }
if [[ ! -d external/gflags ]]; then
    git clone --depth=1 -b android-12.1.0_r4 https://android.googlesource.com/platform/external/gflags external/gflags
fi

# Do not inherit OUT/OUT_DIR from an interactive lunch in the caller's shell.
# OrangeFox's envsetup treats OUT as OUT_DIR, which nests the product output twice.
unset OUT OUT_DIR ANDROID_PRODUCT_OUT ANDROID_HOST_OUT ANDROID_BUILD_TOP \
      TARGET_PRODUCT TARGET_DEVICE TARGET_BUILD_VARIANT TARGET_BUILD_TYPE

# Android envsetup and lunch probe optional tools and can return nonzero internally.
set +e
set +o pipefail
stage=envsetup
trap 'echo "RS4: stopped during $stage (status $?)" >&2' EXIT
echo "RS4: loading build/envsetup.sh"
source build/envsetup.sh
setup_status=$?
for fn in lunch m; do
    declare -F "$fn" >/dev/null || { echo "Missing $fn (envsetup status $setup_status)"; exit 1; }
done
if (( setup_status != 0 )); then
    echo "RS4: envsetup returned $setup_status; lunch and m available"
fi
source device/itel/S666LN/vendorsetup.sh || exit 1
stage=lunch
echo "RS4: lunch twrp_S666LN-userdebug"
lunch twrp_S666LN-userdebug || exit 1
[[ "$TARGET_PRODUCT" == twrp_S666LN && -n "$ANDROID_PRODUCT_OUT" ]] ||
    { echo "Invalid lunch result: $TARGET_PRODUCT / $ANDROID_PRODUCT_OUT"; exit 1; }
out=$ANDROID_PRODUCT_OUT
[[ "$out" == "$ANDROID_BUILD_TOP/out/target/product/S666LN" ]] ||
    { echo "Unexpected product output: $out (expected $ANDROID_BUILD_TOP/out/target/product/S666LN)"; exit 1; }
stage=vendorbootimage
echo "RS4: building vendorbootimage in $out"
m -j"${RS4_JOBS:-8}" vendorbootimage || exit 1
stage=pack
set -eo pipefail
avbtool=${ANDROID_HOST_OUT:-$PWD/out/host/linux-x86}/bin/avbtool
[[ -x "$avbtool" ]] || avbtool=external/avb/avbtool.py
if [[ "$base" == --recovery-only ]]; then
    echo "RS4: raw recovery input, do not flash: $out/vendor_boot.img"
    zip=$out/OrangeFox-R12.0-S666LN-$(date +%Y%m%d-%H%M).zip
    "$rs4_python" device/itel/S666LN/make_zip.py "$out/vendor_boot.img" \
        device/itel/S666LN/prebuilt/mcDrvModule.ko "$zip"
    echo "RS4: flash this ZIP from recovery: $zip"
    # One fastboot image per ROM base. Each fits only the kernel in its name.
    for rom in device/itel/S666LN/prebuilt/vendor_boot-*.img; do
        [[ -f "$rom" ]] || continue
        name=${rom##*/vendor_boot-}
        rm -f "$out/OrangeFox-R12.0-S666LN-$name"
        "$rs4_python" device/itel/S666LN/pack_evo.py "$rom" "$out/vendor_boot.img" "$avbtool" \
            "$out/OrangeFox-R12.0-S666LN-$name"
    done
elif [[ -d "$base" ]]; then
    module=()
    [[ ! -f "$base/mcDrvModule.ko" ]] || module=(--module "$base/mcDrvModule.ko")
    "$rs4_python" device/itel/S666LN/pack_evo.py \
        "$base/vendor_boot.img" "$out/vendor_boot.img" "$avbtool" \
        "$out/OrangeFox-S666LN-6.12-${BASHPID}-vendor_boot.img" "${module[@]}"
else
    python3 device/itel/S666LN/pack.py "$base" "$out/vendor_boot.img" "$avbtool"
fi
trap - EXIT
