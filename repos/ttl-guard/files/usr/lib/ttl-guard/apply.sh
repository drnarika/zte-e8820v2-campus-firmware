#!/bin/sh
# Idempotent iptables ruleset for campus network TTL & anti-sharing guard.
# Safe to call directly or from /etc/config/firewall include on reload.
# Note: do NOT enable 'set -u' because OpenWrt's /lib/functions.sh references unset IPKG_INSTROOT.

ACTION="${1:-apply}"

# Allow shellcheck/unit test override; pass -w 5 on real iptables to avoid xtables lock contention
IPT="${IPTABLES_BIN:-iptables}"
ipt() {
	if [ -n "${IPTABLES_BIN:-}" ]; then
		"$IPT" "$@"
	else
		"$IPT" -w 5 "$@"
	fi
}

LOCK_DIR="${TTL_GUARD_LOCK_DIR:-/tmp/ttl-guard.lock}"
acquire_lock() {
	[ -n "${IPTABLES_BIN:-}" ] && return 0
	i=0
	while ! mkdir "$LOCK_DIR" 2>/dev/null; do
		i=$((i + 1))
		if [ "$i" -ge 10 ]; then
			rmdir "$LOCK_DIR" 2>/dev/null || true
			mkdir "$LOCK_DIR" 2>/dev/null || true
			break
		fi
		sleep 1
	done
	trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT INT TERM
}

append_blocked_mac() {
	BLOCKED_WAN_MACS="${BLOCKED_WAN_MACS} $1"
}

load_uci() {
	BLOCKED_WAN_MACS="${BLOCKED_WAN_MACS:-}"
	if [ -f /lib/functions.sh ]; then
		. /lib/functions.sh
		. /lib/functions/network.sh
		config_load ttl_guard
		config_get_bool ENABLED main enabled 1
		config_get WAN_IFACE main wan_iface "wan"
		config_get OUT_TTL main out_ttl "64"
		config_get IPID_MODE main ipid_mode "inc"
		config_get_bool STRIP_TCP_TS main strip_tcp_ts 1
		config_get_bool SET_WAN_IN_TTL2 main set_wan_in_ttl2 1
		config_get_bool DROP_TTL1 main drop_ttl1 1
		config_get_bool BLOCK_QUIC main block_quic 1
		config_get_bool BLOCK_MULTICAST main block_multicast 1
		config_get_bool HIJACK_DNS main hijack_dns 1
		config_get_bool HIJACK_NTP main hijack_ntp 0
		config_get_bool BLOCK_LAN_PORTAL main block_lan_portal 0
		config_get PORTAL_IP main portal_ip ""
		config_get CONNLIMIT_PER_IP main connlimit_per_ip "0"
		BLOCKED_WAN_MACS=""
		config_list_foreach main blocked_wan_mac append_blocked_mac

		WAN_DEV=""
		network_get_device WAN_DEV "$WAN_IFACE" 2>/dev/null || true
		[ -z "$WAN_DEV" ] && WAN_DEV="$(uci -q get network."${WAN_IFACE}".device || uci -q get network."${WAN_IFACE}".ifname || echo "wan")"
	else
		ENABLED="${ENABLED:-1}"
		WAN_DEV="${WAN_DEV:-eth1}"
		OUT_TTL="${OUT_TTL:-64}"
		IPID_MODE="${IPID_MODE:-inc}"
		STRIP_TCP_TS="${STRIP_TCP_TS:-1}"
		SET_WAN_IN_TTL2="${SET_WAN_IN_TTL2:-1}"
		DROP_TTL1="${DROP_TTL1:-1}"
		BLOCK_QUIC="${BLOCK_QUIC:-1}"
		BLOCK_MULTICAST="${BLOCK_MULTICAST:-1}"
		HIJACK_DNS="${HIJACK_DNS:-1}"
		HIJACK_NTP="${HIJACK_NTP:-0}"
		BLOCK_LAN_PORTAL="${BLOCK_LAN_PORTAL:-0}"
		PORTAL_IP="${PORTAL_IP:-}"
		CONNLIMIT_PER_IP="${CONNLIMIT_PER_IP:-0}"
	fi
}

flush_rules() {
	# Unlink custom chains from built-in hooks
	ipt -t mangle -D POSTROUTING -j TTL_GUARD_POST 2>/dev/null || true
	ipt -t mangle -D PREROUTING -j TTL_GUARD_PRE 2>/dev/null || true
	ipt -t filter -D FORWARD -j TTL_GUARD_FWD 2>/dev/null || true
	ipt -t nat -D PREROUTING -j TTL_GUARD_NAT 2>/dev/null || true

	# Flush and delete custom chains
	for spec in "mangle:TTL_GUARD_POST" "mangle:TTL_GUARD_PRE" "filter:TTL_GUARD_FWD" "nat:TTL_GUARD_NAT"; do
		tbl="${spec%%:*}"
		ch="${spec##*:}"
		ipt -t "$tbl" -F "$ch" 2>/dev/null || true
		ipt -t "$tbl" -X "$ch" 2>/dev/null || true
	done
}

apply_rules() {
	flush_rules
	[ "$ENABLED" = "1" ] || return 0

	# Validate OUT_TTL numeric range (1..255)
	case "$OUT_TTL" in
		''|*[!0-9]*) OUT_TTL=64 ;;
	esac
	[ "$OUT_TTL" -ge 1 ] && [ "$OUT_TTL" -le 255 ] || OUT_TTL=64

	for spec in "mangle:TTL_GUARD_POST" "mangle:TTL_GUARD_PRE" "filter:TTL_GUARD_FWD" "nat:TTL_GUARD_NAT"; do
		tbl="${spec%%:*}"
		ch="${spec##*:}"
		ipt -t "$tbl" -N "$ch" 2>/dev/null || true
		ipt -t "$tbl" -F "$ch"
	done

	# 1. Normalize outgoing TTL on WAN to uniform host profile (64 or 128)
	ipt -t mangle -A TTL_GUARD_POST -o "$WAN_DEV" -j TTL --ttl-set "$OUT_TTL"

	# 1b. Optional IPv4 IP-ID anti-NAT-detection mark for kmod-rkp-ipid
	#     0x10/0x30 -> sequential incrementing IP-ID; 0x30/0x30 -> random IP-ID
	case "$IPID_MODE" in
		inc)
			ipt -t mangle -A TTL_GUARD_POST -o "$WAN_DEV" -j MARK --set-xmark 0x10/0x30
			;;
		random)
			ipt -t mangle -A TTL_GUARD_POST -o "$WAN_DEV" -j MARK --set-xmark 0x30/0x30
			;;
	esac

	# 1c. Optional outgoing TCP Timestamp option stripping mark (0x40/0x40) for kmod-rkp-ipid
	if [ "$STRIP_TCP_TS" = "1" ]; then
		ipt -t mangle -A TTL_GUARD_POST -o "$WAN_DEV" -p tcp -j MARK --set-xmark 0x40/0x40
	fi

	# 2. Drop TTL=1 traceroute/detection probes arriving from WAN in mangle PREROUTING
	#    (must run BEFORE TTL=2 rewrite and BEFORE ip_forward decrements TTL 2->1,
	#     so normal WAN->LAN replies pass filter FORWARD and no ICMP Time Exceeded leaks)
	if [ "$DROP_TTL1" = "1" ]; then
		ipt -t mangle -A TTL_GUARD_PRE -i "$WAN_DEV" -m ttl --ttl-eq 1 -j DROP
	fi

	# 3. Set incoming WAN packets with TTL > 1 to TTL=2 so probes cannot penetrate past LAN
	if [ "$SET_WAN_IN_TTL2" = "1" ]; then
		ipt -t mangle -A TTL_GUARD_PRE -i "$WAN_DEV" -m ttl --ttl-gt 1 -j TTL --ttl-set 2
	fi

	# 4. Block QUIC (UDP 443) forwarded to WAN
	if [ "$BLOCK_QUIC" = "1" ]; then
		ipt -t filter -A TTL_GUARD_FWD -o "$WAN_DEV" -p udp --dport 443 -j DROP
	fi

	# 5. Block common LAN multicast/broadcast service discovery leaks toward WAN
	if [ "$BLOCK_MULTICAST" = "1" ]; then
		for port in 137 138 1900 3702 5353 5355; do
			ipt -t filter -A TTL_GUARD_FWD -o "$WAN_DEV" -p udp --dport "$port" -j DROP
		done
		ipt -t filter -A TTL_GUARD_FWD -o "$WAN_DEV" -m pkttype --pkt-type multicast -j DROP
		ipt -t filter -A TTL_GUARD_FWD -o "$WAN_DEV" -m pkttype --pkt-type broadcast -j DROP
	fi

	# 6. Prevent LAN devices from directly contacting campus portal (avoid JS probe fingerprinting)
	if [ "$BLOCK_LAN_PORTAL" = "1" ] && [ -n "$PORTAL_IP" ]; then
		ipt -t filter -A TTL_GUARD_FWD -i br-lan -d "$PORTAL_IP" -j REJECT
	fi

	# 7. Optional per-LAN-IP TCP concurrency cap
	case "$CONNLIMIT_PER_IP" in
		''|*[!0-9]*) CONNLIMIT_PER_IP=0 ;;
	esac
	if [ "$CONNLIMIT_PER_IP" -gt 0 ]; then
		ipt -t filter -A TTL_GUARD_FWD -i br-lan -p tcp --syn -m connlimit --connlimit-above "$CONNLIMIT_PER_IP" --connlimit-mask 32 -j REJECT --reject-with tcp-reset
	fi

	# 7b. LAN-only device WAN blocklist (by source MAC, allows LAN access while blocking WAN)
	# shellcheck disable=SC2086
	for mac in $BLOCKED_WAN_MACS; do
		if printf '%s\n' "$mac" | grep -qE '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'; then
			ipt -t filter -A TTL_GUARD_FWD -i br-lan -o "$WAN_DEV" -m mac --mac-source "$mac" -j REJECT --reject-with icmp-admin-prohibited
		fi
	done

	# 8. Hijack LAN DNS (53) & optional NTP (123) to router local resolver
	if [ "$HIJACK_DNS" = "1" ]; then
		ipt -t nat -A TTL_GUARD_NAT -i br-lan -p udp --dport 53 -j REDIRECT --to-ports 53
		ipt -t nat -A TTL_GUARD_NAT -i br-lan -p tcp --dport 53 -j REDIRECT --to-ports 53
	fi
	if [ "$HIJACK_NTP" = "1" ]; then
		ipt -t nat -A TTL_GUARD_NAT -i br-lan -p udp --dport 123 -j REDIRECT --to-ports 123
	fi

	# Hook custom chains at head of built-in chains
	ipt -t mangle -I POSTROUTING 1 -j TTL_GUARD_POST
	ipt -t mangle -I PREROUTING 1 -j TTL_GUARD_PRE
	ipt -t filter -I FORWARD 1 -j TTL_GUARD_FWD
	ipt -t nat -I PREROUTING 1 -j TTL_GUARD_NAT
}

acquire_lock
load_uci
case "$ACTION" in
	flush|stop)
		flush_rules
		;;
	apply|start|reload|*)
		apply_rules
		;;
esac
