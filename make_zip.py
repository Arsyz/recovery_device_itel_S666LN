"""Make a flashable OrangeFox ZIP that adapts to the installed RS4 kernel 6.12 or 6.18 ROM."""
import argparse
from pathlib import Path
import zipfile

from pack import check, parse
from pack_evo import ADB_KEYS, digest, entries, patch_policy, unpack, vermagic

BINARY = "META-INF/com/google/android/update-binary"
SCRIPT = "META-INF/com/google/android/updater-script"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fox", type=Path, help="raw vendor_boot.img from the OrangeFox build")
    parser.add_argument("module", type=Path,
                        help="mcDrvModule.ko used when the ROM's own copy cannot be read")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(not args.output.exists(), "Refusing to overwrite output")
    recovery = patch_policy(parse(args.fox.read_bytes())[0][2])
    files = {n: d for n, _, d in entries(unpack(recovery))}
    check({"twres/ui.xml", "system/etc/fox.cfg", "init.tee.rc"} <= set(files),
          "Expected an OrangeFox recovery fragment")
    check(ADB_KEYS not in files, "Refusing to publish an ADB key")
    props = files["prop.default"].splitlines()
    check(b"ro.adb.secure=1" in props, "ADB security mismatch")
    check(b"ro.build.version.security_patch=2099-12-31" in props, "Old patch level")
    module = args.module.read_bytes()
    check(vermagic(module).startswith(b"6.12.") and b"android16-7" in vermagic(module),
          "Expected a kernel 6.12 android16-7 Trustonic driver")
    tool = files["sbin/magiskboot"]
    script = (Path(__file__).resolve().parent / "recovery/root/system/bin/rs4-fox").read_text(encoding="ascii")
    for mark, data in (("@RECOVERY@", recovery), ("@MAGISKBOOT@", tool)):
        check(script.count(mark) == 1, "Unexpected installer template")
        script = script.replace(mark, digest(data))
    with zipfile.ZipFile(args.output, "x") as out:
        for name, data in ((BINARY, script.encode()), (SCRIPT, b"#RS4\n"),
                           ("magiskboot", tool), ("mcDrvModule.ko", module),
                           ("recovery.lz4", recovery)):
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o100755 << 16
            info.compress_type = zipfile.ZIP_STORED if name == "recovery.lz4" else zipfile.ZIP_DEFLATED
            out.writestr(info, data)
    print(digest(args.output.read_bytes()), args.output)


if __name__ == "__main__":
    main()
