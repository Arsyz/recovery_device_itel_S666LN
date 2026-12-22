#!/usr/bin/env python3
"""Combine the RS4 LOS platform fragment and a built OrangeFox recovery."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile

BASE = "16358c92050aa6d5887dc315e80f378bb3f8e5a7acb0d39c4b93be05d828cada"
SIZE = 64 * 1024 * 1024
LZ4 = bytes.fromhex("02214c18")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def align(n):
    return (n + 4095) & ~4095


def parse(image):
    check(image[:16] == struct.pack("<8sII", b"VNDRBOOT", 4, 4096),
          "Expected vendor_boot v4, 4K pages")
    size, = struct.unpack_from("<I", image, 24)
    header, dtb_size = struct.unpack_from("<II", image, 2096)
    table, count, stride, config = struct.unpack_from("<4I", image, 2112)
    check(header == 2128 and stride == 108 and table == count * stride,
          "Invalid ramdisk table")
    dtb = 4096 + align(size)
    start = dtb + align(dtb_size)
    check(start + align(table) + config <= len(image), "Truncated image")
    parts = {}
    for i in range(count):
        length, offset, kind = struct.unpack_from("<III", image, start + stride*i)
        check(offset + length <= size and kind not in parts, "Unexpected fragment")
        parts[kind] = image[4096+offset:4096+offset+length]
    check(parts.get(2, b"").startswith(LZ4), "Missing LZ4 recovery fragment")
    return parts, image[dtb:dtb+dtb_size], image[start:start+table], config


def combine(base, recovery):
    parts, dtb, table, config = parse(base)
    check(set(parts) == {1, 2} and not config, "Unexpected LOS base")
    header = bytearray(base[:4096])
    entries = bytearray(table)
    ramdisk = parts[1] + recovery
    struct.pack_into("<I", header, 24, len(ramdisk))
    struct.pack_into("<II", entries, 108, len(recovery), len(parts[1]))
    result = b"".join(bytes(x).ljust(align(len(x)), b"\0")
                      for x in (header, ramdisk, dtb, entries))
    check(len(result) <= SIZE - 69632, "Image too large for vendor_boot + AVB")
    return result


def main(archive, built=None, avb=None):
    with tarfile.open(archive, "r:gz") as src:
        base = src.extractfile("rs4-ofox-base/images/vendor_boot.img").read()
        check(hashlib.sha256(base).hexdigest() == BASE, "Expected RS4 build 21cd1ea6b")
        fstab = src.extractfile("rs4-ofox-base/configs/fstab.mt6789").read()
    parts, dtb, _, _ = parse(base)
    if not built:
        folder = Path(__file__).resolve().parent / "prebuilt"
        folder.mkdir(exist_ok=True)
        (folder / "dtb.img").write_bytes(dtb)
        (folder / "fstab.mt6789").write_bytes(fstab)
        print("RS4 21cd1ea6b: verified vendor_boot, prepared DTB and fstab")
        return
    new, new_dtb, _, _ = parse(Path(built).read_bytes())
    check(new_dtb == dtb and new[2] != parts[2], "Wrong DTB or unchanged recovery")
    target = Path(built).with_name("OrangeFox-S666LN-21cd1ea6b-vendor_boot.img")
    tool = [sys.executable, avb] if avb.endswith(".py") else [avb]
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        path = Path(tmp) / "vendor_boot.img"
        path.write_bytes(combine(base, new[2]))
        subprocess.run(tool + ["add_hash_footer", "--image", str(path),
                       "--partition_name", "vendor_boot", "--partition_size", str(SIZE),
                       "--hash_algorithm", "sha256"], check=True)
        data = path.read_bytes()
        final, result_dtb, _, _ = parse(data)
        check(len(data) == SIZE and data[-64:-60] == b"AVBf" and result_dtb == dtb
              and final == {1: parts[1], 2: new[2]}, "Final image verification failed")
        path.replace(target)
    print(hashlib.sha256(data).hexdigest(), target)
    print("Test image only. The existing LOS vbmeta has not been updated.")


if __name__ == "__main__":
    main(*sys.argv[1:])
