#!/usr/bin/env python3
"""
Loop 2 hard-budget verifier for ZTE E8820 V2 firmware image & MIPS32 ELF binaries.
"""
import argparse
import glob
import os
import subprocess
import sys

MAX_IMAGE_BYTES = int(10.5 * 1024 * 1024)  # 10.5 MiB hard cap for 15.69 MiB firmware partition


def check_elf(path: str) -> None:
    if not os.path.exists(path):
        raise AssertionError(f"Expected binary missing: {path}")
    out = subprocess.check_output(["readelf", "-h", path], text=True)
    if "MIPS" not in out or "little endian" not in out.lower() or "ELF32" not in out:
        raise AssertionError(f"Wrong ELF architecture for {path}:\n{out}")
    dyn = subprocess.check_output(["readelf", "-d", path], text=True)
    needed = []
    for line in dyn.splitlines():
        if "(NEEDED)" in line and "[" in line:
            needed.append(line.split("[", 1)[1].split("]", 1)[0])
    print(f"[budget] ELF OK: {os.path.basename(path)} ({os.path.getsize(path)} B) NEEDED={needed}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin-dir", required=True, help="OpenWrt bin/targets/ramips/mt7621 directory")
    ap.add_argument("--rootfs-dir", default="", help="Optional build_dir target rootfs directory")
    ap.add_argument("--max-mb", type=float, default=10.5)
    args = ap.parse_args()

    matches = glob.glob(os.path.join(args.bin_dir, "*zte_e8820v2*sysupgrade.bin"))
    if not matches:
        print(f"FAIL: No zte_e8820v2 sysupgrade.bin found in {args.bin_dir}", file=sys.stderr)
        return 1

    img = matches[0]
    size = os.path.getsize(img)
    size_mb = size / (1024 * 1024)
    limit = int(args.max_mb * 1024 * 1024)
    print(f"[budget] Found image: {img} ({size} bytes = {size_mb:.2f} MiB, limit={args.max_mb:.2f} MiB)")
    if size > limit:
        print(f"FAIL: Image {size_mb:.2f} MiB exceeds hard cap {args.max_mb:.2f} MiB!", file=sys.stderr)
        return 1

    if args.rootfs_dir and os.path.isdir(args.rootfs_dir):
        check_elf(os.path.join(args.rootfs_dir, "usr", "sbin", "eportal-authd"))
        check_elf(os.path.join(args.rootfs_dir, "usr", "bin", "ua2f"))
        for req in [
            "usr/lib/ttl-guard/apply.sh",
            "usr/lib/ttl-guard/spoof.sh",
            "usr/lib/ttl-guard/guest_wifi.sh",
            "usr/lib/ttl-guard/watchdog.sh",
            "usr/lib/ttl-guard/diag_export.sh",
            "lib/upgrade/keep.d/campus-guard",
            "etc/init.d/ttl-guard",
            "etc/init.d/eportal-authd",
            "usr/lib/lua/luci/controller/campus_guard.lua",
            "usr/lib/lua/luci/model/cbi/campus_guard/ops.lua",
            "usr/bin/wg",
            "usr/sbin/smartdns",
            "usr/sbin/nlbwmon",
            "usr/sbin/ksmbd.mountd",
            "usr/bin/etherwake",
            "usr/bin/ttyd",
        ]:
            full = os.path.join(args.rootfs_dir, req)
            if not os.path.exists(full):
                print(f"FAIL: Required file missing in rootfs: {req}", file=sys.stderr)
                return 1
        print("[budget] Rootfs layout & ELF verification PASSED")

    print("[budget] Loop 2 hard-budget verification PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
