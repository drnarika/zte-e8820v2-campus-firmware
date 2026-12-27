#!/bin/sh
# WAN terminal spoofing helper: consumer OUI MAC generation + DHCP hostname masking.
# Usage: spoof.sh randmac [intel|apple|xiaomi|samsung|realtek|auto] | apply

ACTION="${1:-apply}"

rand_byte() {
	if command -v hexdump >/dev/null 2>&1; then
		hexdump -n 1 -e '1/1 "%02X"' /dev/urandom 2>/dev/null
	elif command -v od >/dev/null 2>&1; then
		od -An -N1 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n' | tr 'a-f' 'A-F'
	else
		awk 'BEGIN{srand(); printf "%02X", int(rand()*256)}'
	fi
}

gen_mac() {
	vendor="${1:-auto}"
	if [ "$vendor" = "auto" ]; then
		hex_idx="$(rand_byte)"
		idx=$((0x${hex_idx:-00} % 5))
		case "$idx" in
			0) vendor="intel" ;;
			1) vendor="apple" ;;
			2) vendor="xiaomi" ;;
			3) vendor="samsung" ;;
			*) vendor="realtek" ;;
		esac
	fi

	case "$vendor" in
		intel)   oui="A4:34:D9" ;;
		apple)   oui="F0:18:98" ;;
		xiaomi)  oui="50:EC:50" ;;
		samsung) oui="8C:F5:A3" ;;
		realtek) oui="00:E0:4C" ;;
		*)       oui="A4:34:D9" ;;
	esac

	b4="$(rand_byte)"
	b5="$(rand_byte)"
	b6="$(rand_byte)"
	[ -z "$b4" ] && b4="1A"
	[ -z "$b5" ] && b5="2B"
	[ -z "$b6" ] && b6="3C"
	printf '%s:%s:%s:%s\n' "$oui" "$b4" "$b5" "$b6"
}

is_valid_mac() {
	echo "$1" | grep -qE '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'
}

apply_spoof() {
	[ -f /lib/functions.sh ] || return 0
	. /lib/functions.sh
	config_load ttl_guard
	config_get_bool ENABLED spoof enabled 1
	config_get WAN_IFACE main wan_iface "wan"
	config_get WAN_HOST spoof wan_hostname "DESKTOP-E8820A"
	config_get WAN_MAC spoof wan_mac ""

	if [ "$ENABLED" = "1" ]; then
		# Sanitize hostname to RFC-1123 subset
		SAFE_HOST="$(printf '%s' "$WAN_HOST" | tr -cd 'A-Za-z0-9-')"
		[ -n "$SAFE_HOST" ] && uci set "network.${WAN_IFACE}.hostname=${SAFE_HOST}"
		if [ -n "$WAN_MAC" ] && is_valid_mac "$WAN_MAC"; then
			uci set "network.${WAN_IFACE}.macaddr=${WAN_MAC}"
		elif [ -z "$WAN_MAC" ]; then
			uci -q delete "network.${WAN_IFACE}.macaddr" || true
		fi
	else
		uci -q delete "network.${WAN_IFACE}.hostname" || true
		uci -q delete "network.${WAN_IFACE}.macaddr" || true
	fi
	uci commit network

	# Reload WAN interface only if already up (avoid breaking offline boot)
	if command -v ifstatus >/dev/null 2>&1; then
		if ifstatus "$WAN_IFACE" 2>/dev/null | grep -q '"up": true'; then
			ifup "$WAN_IFACE" >/dev/null 2>&1 || true
		fi
	fi
}

case "$ACTION" in
	randmac)
		gen_mac "${2:-auto}"
		;;
	apply|*)
		apply_spoof
		;;
esac
