"""Combine an RS4 kernel 6.12 or 6.18 ROM vendor_boot with a built OrangeFox recovery."""
import argparse
import base64
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import lz4.block
from pack import LZ4, SIZE, check, combine, parse

KERNELS = (b"6.12.", b"6.18.")
BLOCK = 8 << 20
DEP = "lib/modules/modules.dep"
LOAD = "lib/modules/modules.load.recovery"
DRIVER = "lib/modules/mcDrvModule.ko"
ADB_KEYS = "adb_keys"
POLICY = "sepolicy"
SUMS = "ramdisk-files.sha256sum"
DENY_UNKNOWN, ALLOW_UNKNOWN = 2, 4


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(data):
    check(data.startswith(LZ4), "Expected legacy LZ4")
    pos = 4
    raw = bytearray()
    while pos < len(data):
        size, = struct.unpack_from("<I", data, pos)
        pos += 4
        check(0 < size <= len(data) - pos, "Truncated LZ4 block")
        raw.extend(lz4.block.decompress(data[pos:pos+size], uncompressed_size=BLOCK))
        pos += size
    return bytes(raw)


def compress(data):
    result = bytearray(LZ4)
    for pos in range(0, len(data), BLOCK):
        chunk = lz4.block.compress(data[pos:pos+BLOCK], mode="high_compression",
                                   compression=9, store_size=False)
        result.extend(struct.pack("<I", len(chunk)))
        result.extend(chunk)
    return bytes(result)


def entries(raw):
    pos = 0
    while True:
        header = raw[pos:pos+110]
        check(header.startswith(b"070701"), "Expected newc archive")
        size = int(header[54:62], 16)
        count = int(header[94:102], 16)
        name = raw[pos+110:pos+109+count].decode()
        start = (pos + 110 + count + 3) & ~3
        yield name, raw[pos:start], raw[start:start+size]
        pos = (start + size + 3) & ~3
        if name == "TRAILER!!!":
            check(not any(raw[pos:]), "Unexpected second archive")
            return


def add_file(name, data, ino):
    path = name.encode() + b"\0"
    fields = (ino, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(path), 0)
    header = b"070701" + b"".join(b"%08x" % x for x in fields) + path
    return header + bytes(-len(header) % 4) + data + bytes(-len(data) % 4)


def vermagic(module):
    found = re.search(rb"vermagic=([^\0]+)", module)
    check(found, "Kernel module without vermagic")
    return found[1]


def platform_files(platform):
    """Return the platform files after checking that every module is from one kernel build."""
    files = {n: d for n, _, d in entries(unpack(platform))}
    magics = {vermagic(d) for n, d in files.items() if n.endswith(".ko")}
    check(len(magics) == 1, "Expected one kernel release in the platform fragment")
    magic, = magics
    check(magic.startswith(KERNELS), f"Not a kernel 6.12 or 6.18 ROM: {magic.decode()}")
    return files, magic


def allow_unknown(policy):
    """Allow permissions that the Android 12 policy does not define.

    Kernel 6.18 checks system:firmware_load. The policy predates it, so the
    kernel denied the touch firmware. SELinux stays enforcing.
    """
    magic, size = struct.unpack_from("<II", policy)
    check(magic == 0xf97cff8c and policy[8:8+size] == b"SE Linux", "Unexpected SELinux policy")
    config, = struct.unpack_from("<I", policy, 12+size)
    config = config & ~DENY_UNKNOWN | ALLOW_UNKNOWN
    return policy[:12+size] + struct.pack("<I", config) + policy[16+size:]


def patch_policy(recovery):
    archive = unpack(recovery)
    files = {n: d for n, _, d in entries(archive)}
    new = {POLICY: allow_unknown(files[POLICY])}
    if SUMS in files:
        old, now = (digest(x).encode() for x in (files[POLICY], new[POLICY]))
        new[SUMS] = files[SUMS].replace(old, now)
    raw = bytearray()
    for name, header, data in entries(archive):
        data = new.get(name, data)
        check(int(header[54:62], 16) == len(data), "File size changed")
        raw.extend(header + data + bytes(-len(data) % 4))
    raw.extend(bytes(-len(raw) % 512))
    packed = compress(raw)
    check({n: d for n, _, d in entries(unpack(packed))} == {**files, **new}, "Recovery mismatch")
    return packed


def adb_key(path):
    """Read one ADB public key, refusing private keys and anything else."""
    line = path.read_text().strip()
    check("PRIVATE" not in line and len(line.splitlines()) == 1, "Expected an adbkey.pub file")
    blob = base64.b64decode(line.split()[0], validate=True)
    check(len(blob) == 524 and blob[:4] == struct.pack("<I", 64), "Not an ADB RSA-2048 key")
    # The trailing comment holds the computer and user name. ADB does not need it.
    return line.split()[0].encode() + b" rs4\n"


def overlay(platform, recovery, module, key=None):
    files, magic = platform_files(platform)
    check(LOAD in files and DEP in files, "Unexpected platform module layout")
    archive = unpack(recovery)
    original = {n: d for n, _, d in entries(archive)}
    props = original["prop.default"].splitlines()
    check(b"ro.adb.secure=1" in props, "ADB security mismatch")
    check(b"ro.build.version.security_patch=2099-12-31" in props,
          "Recovery patch level is older than the ROM")
    check(ADB_KEYS not in original, "The recovery input holds an ADB key")
    extra = {}
    if DRIVER in files:
        check(b"mcDrvModule.ko" in files[LOAD].split(), "Trustonic driver is not loaded")
    else:
        check(module, "This ROM needs mcDrvModule.ko from its vendor_dlkm")
        check(vermagic(module) == magic, "Trustonic driver is from another kernel")
        extra = {
            DRIVER: module,
            DEP: files[DEP].rstrip(b"\n") + b"\n/lib/modules/mcDrvModule.ko:\n",
            LOAD: files[LOAD].rstrip(b"\n") + b"\nmcDrvModule.ko\n",
        }
    if key:
        extra[ADB_KEYS] = key
    if not extra:
        return recovery
    check(not set(extra) & set(original), "Recovery already contains a file to add")
    listing, sums = "ramdisk-files.txt", SUMS
    new = dict(extra)
    if listing in original:
        new[listing] = original[listing].rstrip(b"\n") + b"\n" + b"".join(
            n.encode() + b"\n" for n in extra)
    if sums in original:
        lines = [x for x in original[sums].splitlines()
                 if not x.endswith(b"  ./" + listing.encode())]
        lines.extend(f"{digest(d)}  ./{n}".encode() for n, d in new.items())
        new[sums] = b"\n".join(lines) + b"\n"
    raw = bytearray()
    for name, header, data in entries(archive):
        if name in new:
            data = new[name]
            header = header[:54] + b"%08x" % len(data) + header[62:]
        if name == "TRAILER!!!":
            for i, (path, body) in enumerate(extra.items()):
                raw.extend(add_file(path, body, 0x70000000+i))
        raw.extend(header)
        raw.extend(data)
        raw.extend(bytes(-len(data) % 4))
    raw.extend(bytes(-len(raw) % 512))
    packed = compress(raw)
    actual = {n: d for n, _, d in entries(unpack(packed))}
    check(actual == {**original, **new}, "Overlay mismatch")
    return packed


def prepare(folder):
    parts, dtb, _, _ = parse((folder / "vendor_boot.img").read_bytes())
    files, magic = platform_files(parts[1])
    dest = Path(__file__).resolve().parent / "prebuilt"
    dest.mkdir(exist_ok=True)
    (dest / "dtb.img").write_bytes(dtb)
    (dest / "fstab.mt6789").write_bytes(files["first_stage_ramdisk/system/etc/fstab.mt6789"])
    print("RS4: prepared DTB and fstab for", magic.decode())


def write_base(rom, output):
    """Keep only what an OrangeFox image needs from a ROM vendor_boot.

    The ROM's recovery is dropped, so the file is small enough for Git.
    """
    image = rom.read_bytes()
    parts, dtb, _, _ = parse(image)
    files, magic = platform_files(parts[1])
    check(DRIVER in files and b"mcDrvModule.ko" in files[LOAD].split(),
          "The ROM vendor_boot does not load mcDrvModule.ko")
    check(release(output) == magic.split(b"-")[0].decode(), f"Wrong file name for {magic.decode()}")
    base = combine(image, LZ4)
    check(parse(base)[:2] == ({1: parts[1], 2: LZ4}, dtb), "Base mismatch")
    with output.open("xb") as out:
        out.write(base)
    print(magic.decode(), len(base), output)


def release(path):
    """vendor_boot-A17-6.18.70.img -> 6.18.70"""
    found = re.fullmatch(r"vendor_boot-A\d+-(\d+\.\d+\.\d+)\.img", path.name)
    check(found, "Expected a name like vendor_boot-A17-6.18.70.img")
    return found[1]


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--base":
        return write_base(Path(sys.argv[2]), Path(sys.argv[3]))
    if len(sys.argv) == 3 and sys.argv[1] == "--prepare":
        return prepare(Path(sys.argv[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="vendor_boot.img of the installed ROM")
    parser.add_argument("fox", type=Path, help="raw vendor_boot.img from the OrangeFox build")
    parser.add_argument("avbtool", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--module", type=Path, help="mcDrvModule.ko from the ROM vendor_dlkm")
    parser.add_argument("--adb-key", type=Path, help="adbkey.pub of the computer to authorize")
    args = parser.parse_args()
    check(not args.output.exists(), "Refusing to overwrite output")
    rom, fox = args.rom.read_bytes(), args.fox.read_bytes()
    module = args.module.read_bytes() if args.module else None
    parts, dtb, _, _ = parse(rom)
    old, _, _, _ = parse(fox)
    names = {n for n, _, _ in entries(unpack(old[2]))}
    check({"twres/ui.xml", "system/etc/fox.cfg", "init.tee.rc"} <= names,
          "Expected an OrangeFox recovery fragment")
    recovery = overlay(parts[1], patch_policy(old[2]), module,
                       adb_key(args.adb_key) if args.adb_key else None)
    tool = ([sys.executable] if args.avbtool.suffix == ".py" else []) + [str(args.avbtool)]
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        path = Path(tmp) / "vendor_boot.img"
        path.write_bytes(combine(rom, recovery))
        subprocess.run(tool + ["add_hash_footer", "--image", str(path), "--partition_name",
                       "vendor_boot", "--partition_size", str(SIZE), "--hash_algorithm", "sha256",
                       "--salt", digest(path.read_bytes())], check=True)
        subprocess.run(tool + ["verify_image", "--image", str(path)], check=True)
        image = path.read_bytes()
        final, result_dtb, _, _ = parse(image)
        check(len(image) == SIZE and result_dtb == dtb and final == {1: parts[1], 2: recovery},
              "Final fragment verification failed")
        path.rename(args.output)
    print(digest(image), args.output)
    print("Offline test only. Installed vbmeta and runtime SELinux state are unverified.")


if __name__ == "__main__":
    main()
