#!/usr/bin/env bash
set -euo pipefail

# Assemble ImmortalWrt 21.02.7 build tree with ZTE E8820V2 DTS and Monorepo local feed.
# Usage: scripts/assemble_build_tree.sh <target: e8820v2|malta> [workdir]

TARGET="${1:-e8820v2}"
MONOREPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKDIR="${2:-$MONOREPO_DIR/upstream/immortalwrt}"

# shellcheck disable=SC1091
source "$MONOREPO_DIR/repos/immortalwrt-base/upstream.lock"

echo "[assemble] target=$TARGET monorepo=$MONOREPO_DIR workdir=$WORKDIR"

if [ ! -d "$WORKDIR/.git" ]; then
    mkdir -p "$(dirname "$WORKDIR")"
    git clone --depth 1 --branch "$UPSTREAM_TAG" "$UPSTREAM_REPO" "$WORKDIR"
fi

cd "$WORKDIR"

# 1. Inject ZTE E8820V2 DTS and target makefile definition idempotently
cp -f "$MONOREPO_DIR/repos/immortalwrt-base/dts/mt7621_zte_e8820v2.dts" \
    "$WORKDIR/target/linux/ramips/dts/mt7621_zte_e8820v2.dts"

if ! grep -q "define Device/zte_e8820v2" "$WORKDIR/target/linux/ramips/image/mt7621.mk"; then
    python3 - "$WORKDIR/target/linux/ramips/image/mt7621.mk" << 'PYEOF'
import sys
p = sys.argv[1]
with open(p, "r", encoding="utf-8") as f:
    src = f.read()
anchor = "TARGET_DEVICES += zte_e8820s\n"
block = """
define Device/zte_e8820v2
  $(Device/dsa-migration)
  $(Device/uimage-lzma-loader)
  IMAGE_SIZE := 16064k
  DEVICE_VENDOR := ZTE
  DEVICE_MODEL := E8820V2
  DEVICE_PACKAGES := kmod-mt7603 kmod-mt76x2 kmod-usb3 \\
\tkmod-usb-ledtrig-usbport
endef
TARGET_DEVICES += zte_e8820v2
"""
assert anchor in src, "Anchor TARGET_DEVICES += zte_e8820s not found!"
src = src.replace(anchor, anchor + block, 1)
with open(p, "w", encoding="utf-8") as f:
    f.write(src)
print("[assemble] injected Device/zte_e8820v2 into mt7621.mk")
PYEOF
fi

# 2. Register Monorepo repos/ as a local OpenWrt feed
cp -f "$WORKDIR/feeds.conf.default" "$WORKDIR/feeds.conf"
if ! grep -q "src-link campus " "$WORKDIR/feeds.conf"; then
    echo "src-link campus $MONOREPO_DIR/repos" >> "$WORKDIR/feeds.conf"
fi

./scripts/feeds update -a
./scripts/feeds install -a
# Ensure Monorepo's repos/ua2f takes precedence over upstream feeds/packages/net/ua2f
./scripts/feeds uninstall ua2f 2>/dev/null || true
rm -rf "$WORKDIR/feeds/packages/net/ua2f"
./scripts/feeds install -p campus -f ua2f ttl-guard eportal-authd rkp-ipid luci-app-campus-guard

# 3. Copy default uci-defaults and hotplug overlay files
rm -rf "$WORKDIR/files"
cp -r "$MONOREPO_DIR/repos/immortalwrt-base/files" "$WORKDIR/files"
chmod +x "$WORKDIR/files/etc/uci-defaults/"* 2>/dev/null || true
chmod +x "$WORKDIR/files/etc/hotplug.d/net/"* 2>/dev/null || true

# 4. Apply target defconfig
if [ "$TARGET" = "e8820v2" ]; then
    cp -f "$MONOREPO_DIR/repos/immortalwrt-base/configs/e8820v2_min.config" "$WORKDIR/.config"
elif [ "$TARGET" = "malta" ]; then
    cp -f "$MONOREPO_DIR/repos/immortalwrt-base/configs/malta_qemu64.config" "$WORKDIR/.config"
else
    echo "Unsupported target: $TARGET" >&2
    exit 1
fi

make defconfig
echo "[assemble] build tree ready for $TARGET"
