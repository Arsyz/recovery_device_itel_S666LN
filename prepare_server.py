"""Prepare a dedicated OrangeFox 12.1 checkout for RS4 on a shared host."""
from pathlib import Path
import re
import subprocess
import tempfile


def prepare(root, work):
    env = (root / "build/envsetup.sh").resolve(strict=True)
    # Newer vendor trees make this a link to OrangeFox_vendor.sh.
    vendor = (root / "vendor/recovery/OrangeFox_A12.sh").resolve(strict=True)
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(work)):
        raise ValueError("Use an absolute scratch path without shell metacharacters")
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    if work.is_symlink() or work.stat().st_uid != Path.home().stat().st_uid:
        raise ValueError("Unexpected scratch directory owner or symlink")
    work.chmod(0o700)
    changes = {}
    for path, var in ((env, "$DEVICE"), (vendor, "$FOX_DEVICE")):
        text = path.read_text()
        text = text.replace("/tmp/" + var, f"{work}/{var}")
        if f"{work}/{var}/fox_env.sh" not in text:
            raise ValueError(f"Unexpected OrangeFox environment path in {path}")
        if path == vendor:
            for name in ("fox_build_000tmp.txt", "Fox_000_tmp", "VBOOT_stuff",
                         "fox_build_tmp", "oFox00.tmp", "fox_zip_tmp"):
                text = text.replace("/tmp/" + name, f"{work}/{name}")
            marker = ": # S666LN: pack the platform fragment after compilation"
            if marker not in text:
                text, count = re.subn(r"(?m)^(\s*)process_reference_vendor_boot_image\s+"
                                      r"\$INSTALLED_RECOVERYIMAGE_TARGET\s*$",
                                      lambda m: m[1] + marker, text)
                if count != 1:
                    raise ValueError("Unexpected OrangeFox vendor_boot packaging hook")
        with tempfile.NamedTemporaryFile(mode="w", suffix=".sh") as check:
            check.write(text)
            check.flush()
            subprocess.run(["bash", "-n", check.name], check=True)
        changes[path] = text
    for path, text in changes.items():
        if text != path.read_text():
            path.write_text(text)
        print("RS4: prepared", path)


if __name__ == "__main__":
    prepare(Path.cwd(), Path.home() / ".rs4-fox-build")
