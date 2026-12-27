#!/bin/sh
# Privacy-redacted diagnostic bundle generator for ZTE E8820 V2 Campus Firmware.
# Strips passwords, student IDs, session hex tokens (userIndex), and private keys.

redact() {
	sed -E \
		-e 's/(password|passwd|secret|key|PrivateKey)([[:space:]]*[:=][[:space:]]*)[^[:space:]"'\'',;}]+/\1\2[REDACTED]/gi' \
		-e 's/(username|userId)([[:space:]]*[:=][[:space:]]*)[^[:space:]"'\'',;}]+/\1\2[REDACTED]/gi' \
		-e 's/[0-9a-fA-F]{48,}/[HEX_TOKEN_REDACTED]/g'
}

echo "================================================================"
echo " ZTE E8820 V2 Campus Guard - Redacted Diagnostic Report"
echo " Generated: $(date -Iseconds 2>/dev/null || date)"
echo "================================================================"

echo ""
echo "--- [1] System & Release ---"
uname -a
uptime
[ -f /etc/openwrt_release ] && cat /etc/openwrt_release

echo ""
echo "--- [2] Memory, ZRAM & Flash ---"
free -m 2>/dev/null || true
head -n 10 /proc/meminfo 2>/dev/null || true
cat /proc/swaps 2>/dev/null || true
df -h 2>/dev/null || true

echo ""
echo "--- [3] Key Kernel Modules ---"
lsmod 2>/dev/null | grep -E 'rkp_ipid|wireguard|sch_cake|ksmbd|rndis|cdc_ncm|ext4|exfat|zram|nfnetlink_queue' || echo "(none matched)"

echo ""
echo "--- [4] Key Services ---"
for svc in eportal-authd ua2f dnsmasq smartdns nlbwmon ksmbd.mountd ttyd uhttpd dropbear crond; do
	pids="$(pidof "$svc" 2>/dev/null || true)"
	printf '  %-16s : %s\n' "$svc" "${pids:-stopped}"
done
echo "  tcp_timestamps   : $(cat /proc/sys/net/ipv4/tcp_timestamps 2>/dev/null || echo unknown)"

echo ""
echo "--- [5] IPv4 Addresses & Routes ---"
ip -4 -o addr show 2>/dev/null || true
ip route show 2>/dev/null || true

echo ""
echo "--- [6] Campus Guard Firewall Counters ---"
for spec in "mangle:TTL_GUARD_POST" "mangle:TTL_GUARD_PRE" "mangle:ua2f" "filter:TTL_GUARD_FWD" "nat:TTL_GUARD_NAT"; do
	tbl="${spec%%:*}"
	ch="${spec##*:}"
	echo "[table=$tbl chain=$ch]"
	iptables -w 2 -t "$tbl" -L "$ch" -v -n 2>/dev/null || echo "  (not present)"
done

echo ""
echo "--- [7] eportal-authd Status (Redacted) ---"
if [ -f /var/run/eportal-authd.status ]; then
	redact < /var/run/eportal-authd.status
	echo ""
else
	echo "(no status file)"
fi

echo ""
echo "--- [8] UCI Summary (ttl_guard & ua2f, Redacted) ---"
uci show ttl_guard 2>/dev/null | redact || true
uci show ua2f 2>/dev/null | redact || true

echo ""
echo "--- [9] Recent Logs (Campus Guard / Watchdog, Redacted) ---"
logread 2>/dev/null | grep -E 'eportal-authd|ua2f|ttl-guard|campus-watchdog|rkp-ipid|oom' | tail -n 50 | redact || true

echo ""
echo "--- [10] Kernel dmesg Tail & OOM Check ---"
echo "OOM matches: $(dmesg 2>/dev/null | grep -ciE 'out of memory|oom-killer|invoked oom' || true)"
dmesg 2>/dev/null | tail -n 40 | redact || true
