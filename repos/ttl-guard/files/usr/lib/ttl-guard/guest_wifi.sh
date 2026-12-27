#!/bin/sh
# Idempotent Guest Wi-Fi isolation configurator (192.168.10.0/24 -> WAN only, blocked from LAN).
# Safe to run on routers with or without wireless radios (e.g. QEMU Malta).

[ -f /lib/functions.sh ] || exit 0
. /lib/functions.sh

config_load ttl_guard
config_get_bool ENABLED guest_wifi enabled 0
config_get SSID guest_wifi ssid "Campus-Guest"
config_get KEY guest_wifi key "12345678"
config_get_bool ISOLATE guest_wifi isolate 1
config_get RADIO guest_wifi radio "radio0"

# Ensure guest network, DHCP pool, and isolated firewall zone exist
uci set network.guest=interface
uci set network.guest.proto='static'
uci set network.guest.ipaddr='192.168.10.1'
uci set network.guest.netmask='255.255.255.0'
uci set network.guest.type='bridge'
uci set network.guest.auto="$( [ "$ENABLED" = "1" ] && echo 1 || echo 0 )"
uci commit network

uci set dhcp.guest=dhcp
uci set dhcp.guest.interface='guest'
uci set dhcp.guest.start='50'
uci set dhcp.guest.limit='100'
uci set dhcp.guest.leasetime='2h'
uci set dhcp.guest.ignore="$( [ "$ENABLED" = "1" ] && echo 0 || echo 1 )"
uci commit dhcp

uci set firewall.guest_zone=zone
uci set firewall.guest_zone.name='guest'
uci set firewall.guest_zone.input='REJECT'
uci set firewall.guest_zone.output='ACCEPT'
uci set firewall.guest_zone.forward='REJECT'
uci -q delete firewall.guest_zone.network || true
uci add_list firewall.guest_zone.network='guest'

uci set firewall.guest_wan=forwarding
uci set firewall.guest_wan.src='guest'
uci set firewall.guest_wan.dest='wan'

uci set firewall.guest_dhcp=rule
uci set firewall.guest_dhcp.name='Allow-Guest-DHCP'
uci set firewall.guest_dhcp.src='guest'
uci set firewall.guest_dhcp.proto='udp'
uci set firewall.guest_dhcp.dest_port='67-68'
uci set firewall.guest_dhcp.target='ACCEPT'

uci set firewall.guest_dns=rule
uci set firewall.guest_dns.name='Allow-Guest-DNS'
uci set firewall.guest_dns.src='guest'
uci set firewall.guest_dns.proto='tcp udp'
uci set firewall.guest_dns.dest_port='53'
uci set firewall.guest_dns.target='ACCEPT'

uci set firewall.guest_block_lan=rule
uci set firewall.guest_block_lan.name='Block-Guest-to-LAN'
uci set firewall.guest_block_lan.src='guest'
uci set firewall.guest_block_lan.dest='lan'
uci set firewall.guest_block_lan.proto='all'
uci set firewall.guest_block_lan.target='REJECT'
uci commit firewall

# Configure wireless AP only if target radio exists
if uci -q get "wireless.${RADIO}" >/dev/null 2>&1; then
	uci set wireless.guest_ap=wifi-iface
	uci set wireless.guest_ap.device="$RADIO"
	uci set wireless.guest_ap.network='guest'
	uci set wireless.guest_ap.mode='ap'
	uci set wireless.guest_ap.ssid="${SSID:-Campus-Guest}"
	uci set wireless.guest_ap.isolate="$ISOLATE"
	# MT7603/MT7612 on Linux 5.4: enforce WPA2-PSK (AES) & disable 802.11w
	if [ -n "$KEY" ] && [ "${#KEY}" -ge 8 ]; then
		uci set wireless.guest_ap.encryption='psk2+ccmp'
		uci set wireless.guest_ap.key="$KEY"
	else
		uci set wireless.guest_ap.encryption='none'
		uci -q delete wireless.guest_ap.key || true
	fi
	uci set wireless.guest_ap.ieee80211w='0'
	uci set wireless.guest_ap.disabled="$( [ "$ENABLED" = "1" ] && echo 0 || echo 1 )"
	uci commit wireless
	command -v wifi >/dev/null 2>&1 && wifi reload "$RADIO" >/dev/null 2>&1 || true
fi

/etc/init.d/network reload >/dev/null 2>&1 || true
/etc/init.d/dnsmasq reload >/dev/null 2>&1 || true
/etc/init.d/firewall reload >/dev/null 2>&1 || true
