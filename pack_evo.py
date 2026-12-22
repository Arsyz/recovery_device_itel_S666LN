"""Build an offline RS4 recovery test image from the December 22 Evolution X build."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import lz4.block
from pack import LZ4, SIZE, check, combine, parse

PLATFORM = "d39a8d37a68a38deb34133e0acd618a2a93417c5e2057aec35e2253ddd5a89ab"
MODULE = "1a954a5e166ba2a188ef36d916c9f0e465960d8d5614537fbf3469ae2ab4e164"
FOX = "eafa3387ac82a23a8a83ae77a308bb85c9b10e13556796248fab2af521f63482"
EVO = {
    "1746dfae973ca9022847d8089aa70457355f3b87f976af31992531c361b04cb9",
    "3d717d18657d817ab53bc79b74dd64da218941dccf3a57b5067f62df9863248b",
}
BLOCK = 8 << 20
DEP = "lib/modules/modules.dep"
LOAD = "lib/modules/modules.load.recovery"
DRIVER = "lib/modules/mcDrvModule.ko"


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


def overlay(platform, recovery, module):
    files = {n: d for n, _, d in entries(unpack(platform)) if n in (LOAD, DEP, DRIVER)}
    check(set(files) == {LOAD, DEP}, "Unexpected platform module layout")
    files[DRIVER] = module
    files[DEP] = files[DEP].rstrip(b"\n") + b"\n/lib/modules/mcDrvModule.ko:\n"
    files[LOAD] = files[LOAD].rstrip(b"\n") + b"\nmcDrvModule.ko\n"
    extra = (DRIVER, DEP, LOAD)
    archive = unpack(recovery)
    listing, sums = "ramdisk-files.txt", "ramdisk-files.sha256sum"
    original = {n: d for n, _, d in entries(archive) if n in (listing, sums, "init.tee.rc")}
    files["init.tee.rc"] = original["init.tee.rc"].replace(b" --sfs-reformat ", b" ")
    files[listing] = original[listing].rstrip(b"\n") + b"\n" + b"".join(
        n.encode() + b"\n" for n in extra)
    checksums = original[sums].splitlines()
    for n in ("init.tee.rc", listing):
        suffix = b"  ./" + n.encode()
        check(sum(line.endswith(suffix) for line in checksums) == 1, "Missing hash entry")
        checksums = [line for line in checksums if not line.endswith(suffix)]
    checksums.extend(f"{digest(d)}  ./{n}".encode() for n, d in files.items())
    files[sums] = b"\n".join(checksums) + b"\n"
    raw = bytearray()
    for name, header, data in entries(archive):
        check(name not in extra, "Conflicting recovery module files")
        if name in files:
            data = files[name]
            header = header[:54] + b"%08x" % len(data) + header[62:]
        if name == "TRAILER!!!":
            for i, path in enumerate(extra):
                raw.extend(add_file(path, files[path], 0x70000000+i))
        raw.extend(header)
        raw.extend(data)
        raw.extend(bytes(-len(data) % 4))
    raw.extend(bytes(-len(raw) % 512))
    packed = compress(raw)
    actual = {n: d for n, _, d in entries(unpack(packed)) if n in files or n == "prop.default"}
    check(b"ro.adb.secure=1" in actual.pop("prop.default").splitlines(), "ADB security mismatch")
    check(actual == files and b"--sfs-reformat" not in actual["init.tee.rc"], "Overlay mismatch")
    return packed


def prepare(folder):
    evo = (folder / "vendor_boot.img").read_bytes()
    check(digest(evo) in EVO, "Wrong Evolution X image")
    check(digest((folder / "mcDrvModule.ko").read_bytes()) == MODULE, "Wrong Trustonic driver")
    parts, dtb, _, _ = parse(evo)
    fstab, = [d for n, _, d in entries(unpack(parts[1]))
              if n == "first_stage_ramdisk/system/etc/fstab.mt6789"]
    dest = Path(__file__).resolve().parent / "prebuilt"
    dest.mkdir(exist_ok=True)
    (dest / "dtb.img").write_bytes(dtb)
    (dest / "fstab.mt6789").write_bytes(fstab)
    print("RS4: verified Evolution X platform and Trustonic driver; prepared DTB and fstab")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--prepare":
        return prepare(Path(sys.argv[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-build", action="store_true",
                        help="Use the local OrangeFox build instead of the pinned test image")
    for arg in ("evo", "fox", "module", "avbtool", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    check(not args.output.exists(), "Refusing to overwrite output")
    evo, fox, module = (p.read_bytes() for p in (args.evo, args.fox, args.module))
    check(digest(evo) in EVO, "Wrong Evolution X input")
    if args.from_build:
        check(digest(fox) != FOX, "Stale OrangeFox test image")
    else:
        check(digest(fox) == FOX, "Wrong OrangeFox input")
    check(digest(module) == MODULE, "Expected Evolution X g28977ba33abb mcDrvModule.ko")
    parts, dtb, _, _ = parse(evo)
    old, old_dtb, _, _ = parse(fox)
    check(digest(parts[1]) == PLATFORM and old_dtb == dtb, "Platform or DTB mismatch")
    if args.from_build:
        names = {n for n, _, _ in entries(unpack(old[2]))}
        check({"twres/ui.xml", "system/etc/fox.cfg", "init.tee.rc"} <= names,
              "Expected an OrangeFox recovery fragment")
    recovery = overlay(parts[1], old[2], module)
    tool = ([sys.executable] if args.avbtool.suffix == ".py" else []) + [str(args.avbtool)]
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        path = Path(tmp) / "vendor_boot.img"
        path.write_bytes(combine(evo, recovery))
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
