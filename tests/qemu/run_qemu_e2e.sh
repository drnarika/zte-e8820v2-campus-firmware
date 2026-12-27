#!/usr/bin/env bash
set -euo pipefail

# Loop 3: Boot ImmortalWrt 21.02.7 malta/le (mipsel_24kc, Linux 5.4) in QEMU with STRICT 64MB RAM
# and dual virtual NICs (LAN in isolated netns + WAN on host tap) to run full E2E verification.
#
# Usage: sudo tests/qemu/run_qemu_e2e.sh <malta_bin_dir>

BIN_DIR="${1:?Usage: run_qemu_e2e.sh <bin/targets/malta/le>}"
MONOREPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

KERNEL="$(find "$BIN_DIR" -maxdepth 1 -type f -name '*malta-le-vmlinux.elf' | head -n1)"
ROOTFS_GZ="$(find "$BIN_DIR" -maxdepth 1 -type f \( -name '*malta-le-rootfs-ext4.img.gz' -o -name '*malta-le-rootfs-ext4.img' \) | head -n1)"

if [ -z "$KERNEL" ] || [ -z "$ROOTFS_GZ" ]; then
    echo "FAIL: malta-le kernel or ext4 rootfs not found in $BIN_DIR" >&2
    ls -la "$BIN_DIR" >&2 || true
    exit 1
fi

TMPDIR="$(mktemp -d /tmp/e8820v2_qemu.XXXXXX)"
MOCK_PID=""
QEMU_PID=""

cleanup() {
    local rc=$?
    set +e
    if [ "$rc" -ne 0 ]; then
        echo "=== [qemu-e2e] DEBUG: mock.log ===" >&2
        tail -n 40 "$TMPDIR/mock.log" >&2 || true
        echo "=== [qemu-e2e] DEBUG: qemu.log ===" >&2
        tail -n 40 "$TMPDIR/qemu.log" >&2 || true
    fi
    [ -n "$QEMU_PID" ] && kill "$QEMU_PID" 2>/dev/null
    [ -n "$MOCK_PID" ] && kill "$MOCK_PID" 2>/dev/null
    ip netns del lan_client 2>/dev/null || true
    ip link del br_lan 2>/dev/null || true
    ip link del tap_lan 2>/dev/null || true
    ip link del tap_wan 2>/dev/null || true
    rm -rf "$TMPDIR"
    exit "$rc"
}
trap cleanup EXIT

ROOTFS="$TMPDIR/rootfs.ext4"
if [[ "$ROOTFS_GZ" == *.gz ]]; then
    gunzip -c "$ROOTFS_GZ" > "$ROOTFS"
else
    cp "$ROOTFS_GZ" "$ROOTFS"
fi
echo "[qemu-e2e] Kernel: $KERNEL"
echo "[qemu-e2e] RootFS: $(ls -lh "$ROOTFS") | $(file -b "$ROOTFS")"

# 1. Create isolated LAN netns (192.168.1.50) <-> br_lan <-> tap_lan (QEMU eth0 = 192.168.1.1)
ip link del br_lan 2>/dev/null || true
ip link del tap_lan 2>/dev/null || true
ip link del tap_wan 2>/dev/null || true
ip netns del lan_client 2>/dev/null || true

ip link add br_lan type bridge
ip link set br_lan up
ip tuntap add dev tap_lan mode tap
ip link set tap_lan master br_lan up

ip netns add lan_client
ip link add veth_lan_host type veth peer name veth_lan_ns
ip link set veth_lan_host master br_lan up
ip link set veth_lan_ns netns lan_client
ip netns exec lan_client ip link set lo up
ip netns exec lan_client ip addr add 192.168.1.50/24 dev veth_lan_ns
ip netns exec lan_client ip link set veth_lan_ns up
ip netns exec lan_client ip route add default via 192.168.1.1

# 2. Create WAN tap (host 198.51.100.1/24 <-> QEMU eth1 = 198.51.100.10/24)
ip tuntap add dev tap_wan mode tap
ip addr add 198.51.100.1/24 dev tap_wan
ip link set tap_wan up

# 3. Start Mock Ruijie ePortal + HTTP echo server on WAN host IP (198.51.100.1:18080)
python3 "$MONOREPO_DIR/tests/mock_eportal_server.py" \
    --host 198.51.100.1 --port 18080 --public-host 198.51.100.1 \
    --user 202500000001 --password "TestPass!2026" --service "电信" \
    >"$TMPDIR/mock.log" 2>&1 &
MOCK_PID=$!

# 4. Boot QEMU mipsel with STRICT 64MB RAM, exposing serial over TCP localhost:4444
qemu-system-mipsel \
    -M malta -cpu 24Kc -m 64 -nographic -vga none \
    -kernel "$KERNEL" \
    -drive "file=$ROOTFS,format=raw,if=ide" \
    -append "root=/dev/sda rootwait console=ttyS0,115200" \
    -serial "tcp:127.0.0.1:4444,server,nowait" \
    -netdev "tap,id=netlan,ifname=tap_lan,script=no,downscript=no" \
    -device "pcnet,netdev=netlan,mac=52:54:00:12:34:01,romfile=" \
    -netdev "tap,id=netwan,ifname=tap_wan,script=no,downscript=no" \
    -device "pcnet,netdev=netwan,mac=52:54:00:12:34:02,romfile=" \
    >"$TMPDIR/qemu.log" 2>&1 &
QEMU_PID=$!

echo "[qemu-e2e] Started QEMU (PID=$QEMU_PID, -m 64) and Mock ePortal (PID=$MOCK_PID)"
python3 "$MONOREPO_DIR/tests/qemu/verify_qemu_e2e.py" \
    --serial-port 4444 \
    --wan-ip 198.51.100.1 \
    --wan-port 18080 \
    --wan-dev tap_wan \
    --lan-ns lan_client \
    --tmpdir "$TMPDIR"
