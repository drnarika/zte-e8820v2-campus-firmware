#!/usr/bin/env python3
"""
Extract 64KB MT7603/MT7612 EEPROM (Factory) image from ZTE E8820 V2 16MB stock dump (whole.bin).
"""
import argparse
import sys

EXPECTED_SIZE = 16 * 1024 * 1024


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract 64KB eeprom.bin from ZTE E8820V2 whole.bin")
    ap.add_argument("whole_bin", help="Path to 16MB stock programmer dump (whole.bin)")
    ap.add_argument("-o", "--output", default="eeprom.bin", help="Output 64KB eeprom.bin path")
    ap.add_argument("--alt-offset", action="store_true", help="Use alternate 0x36F000/0x36F800 offsets")
    args = ap.parse_args()

    with open(args.whole_bin, "rb") as f:
        whole = f.read()

    if len(whole) != EXPECTED_SIZE:
        print(f"ERROR: expected {EXPECTED_SIZE} bytes (16 MiB), got {len(whole)} bytes", file=sys.stderr)
        return 1

    off_24 = 0x36F000 if args.alt_offset else 0x2F000
    off_5g = 0x36F800 if args.alt_offset else 0x2F800

    ee24 = whole[off_24 : off_24 + 0x400]
    ee5g = whole[off_5g : off_5g + 0x400]

    print(f"2.4G header (@0x{off_24:X}): {ee24[:4].hex()} (expected 0376...)")
    print(f"5G   header (@0x{off_5g:X}): {ee5g[:4].hex()} (expected 6276...)")

    if ee24[:2] != b"\x03\x76" or ee5g[:2] != b"\x62\x76":
        print("WARNING: EEPROM magic bytes did not match 0376 / 6276! Try --alt-offset or inspect dump.", file=sys.stderr)
        return 2

    mac_lan = whole[0x20014:0x2001A]
    mac_5g = whole[0x20024:0x2002A]
    print(f"Extracted 2.4G/LAN MAC: {mac_lan.hex(':')}")
    print(f"Extracted 5G       MAC: {mac_5g.hex(':')}")

    eeprom = bytearray(b"\xff" * 65536)
    eeprom[0x0000 : 0x0000 + len(ee24)] = ee24
    eeprom[0x8000 : 0x8000 + len(ee5g)] = ee5g
    # Place standard MT7621 factory MAC at 0xE000 (matches DTS &gmac0)
    eeprom[0xE000:0xE006] = mac_lan

    with open(args.output, "wb") as f:
        f.write(eeprom)
    print(f"SUCCESS: wrote 65536 bytes to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
