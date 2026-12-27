local sys = require "luci.sys"
local fs = require "nixio.fs"
local uci = require "luci.model.uci".cursor()

m = Map("ttl_guard", translate("Terminal Spoofing, Guest Wi-Fi & 64MB Ops"),
	translate("Mask router identity on campus DHCP, manage isolated Guest Wi-Fi, and keep 64MB RAM healthy."))

-- 1. WAN Terminal Spoofing
s1 = m:section(NamedSection, "spoof", "spoof", translate("WAN Terminal Spoofing"))
s1.anonymous = false
s1.addremove = false

o = s1:option(Flag, "enabled", translate("Enable WAN Hostname / MAC Spoofing"))
o.default = "1"
o.rmempty = false

o = s1:option(Value, "wan_hostname", translate("Spoofed WAN DHCP Hostname"))
o.default = "DESKTOP-E8820A"
o.placeholder = "DESKTOP-E8820A"
o.description = translate("Avoid exposing ImmortalWrt/OpenWrt to campus DHCP servers (e.g. DESKTOP-7K3A9M, iPhone, Mi-14).")

o = s1:option(Value, "wan_mac", translate("WAN MAC Clone (Leave empty for factory MAC)"))
o.datatype = "macaddr"
o.placeholder = "A4:34:D9:12:34:56"
o.rmempty = true

btn = s1:option(Button, "_gen_mac", translate("Generate Consumer OUI MAC"))
btn.inputtitle = translate("Generate & Fill Random MAC")
btn.inputstyle = "apply"
btn.write = function(self, section)
	local mac = sys.exec("/usr/lib/ttl-guard/spoof.sh randmac auto 2>/dev/null"):gsub("%s+", "")
	if mac and mac:match("^%x%x:%x%x:%x%x:%x%x:%x%x:%x%x$") then
		uci:set("ttl_guard", "spoof", "wan_mac", mac)
		uci:commit("ttl_guard")
		sys.call("/usr/lib/ttl-guard/spoof.sh apply >/dev/null 2>&1")
	end
end

-- 2. Isolated Guest Wi-Fi
s2 = m:section(NamedSection, "guest_wifi", "guest_wifi", translate("Isolated Guest Wi-Fi (192.168.10.0/24)"))
s2.anonymous = false
s2.addremove = false

o = s2:option(Flag, "enabled", translate("Enable Guest Wi-Fi"))
o.default = "0"
o.rmempty = false

o = s2:option(Value, "ssid", translate("Guest SSID"))
o.default = "Campus-Guest"
o.rmempty = false

o = s2:option(Value, "key", translate("Guest Wi-Fi Password (WPA2-PSK AES, >= 8 chars)"))
o.password = true
o.default = "12345678"
o.rmempty = true

o = s2:option(Flag, "isolate", translate("Enable Wireless Client Isolation"))
o.default = "1"
o.rmempty = false

o = s2:option(ListValue, "radio", translate("Wireless Radio"))
o:value("radio0", "radio0 (2.4GHz)")
o:value("radio1", "radio1 (5GHz)")
o.default = "radio0"

-- 3. 64MB RAM Watchdog & Scheduled Idle Reboot
s3 = m:section(NamedSection, "watchdog", "watchdog", translate("64MB RAM Watchdog & Scheduled Idle Reboot"))
s3.anonymous = false
s3.addremove = false

o = s3:option(Flag, "enabled", translate("Enable Low-Memory Watchdog (Every 10 min via cron)"))
o.default = "1"
o.rmempty = false

o = s3:option(Value, "min_free_mb", translate("Cache-Drop Threshold (MB)"))
o.datatype = "uinteger"
o.default = "8"

o = s3:option(Value, "critical_free_mb", translate("Critical Daemon-Recycle Threshold (MB)"))
o.datatype = "uinteger"
o.default = "5"

o = s3:option(Flag, "auto_reboot_enabled", translate("Enable Weekly Scheduled Idle Reboot"))
o.default = "0"
o.rmempty = false

o = s3:option(ListValue, "auto_reboot_weekday", translate("Reboot Weekday"))
o:value("0", translate("Sunday"))
o:value("1", translate("Monday"))
o:value("2", translate("Tuesday"))
o:value("3", translate("Wednesday"))
o:value("4", translate("Thursday"))
o:value("5", translate("Friday"))
o:value("6", translate("Saturday"))
o.default = "3"

o = s3:option(Value, "auto_reboot_hour", translate("Reboot Hour (0-23)"))
o.datatype = "range(0,23)"
o.default = "4"

-- 4. LAN-Only Devices (Block WAN Access by MAC)
s4 = m:section(NamedSection, "main", "ttl_guard", translate("LAN-Only Devices (Block WAN Access)"))
s4.anonymous = false
s4.addremove = false

o = s4:option(DynamicList, "blocked_wan_mac", translate("Blocked Device MAC Addresses"))
o.datatype = "macaddr"
o.placeholder = "AA:BB:CC:DD:EE:FF"
o.description = translate("Selected LAN devices can still communicate inside LAN (e.g. printer/IoT) while their WAN internet access is blocked.")

local seen = {}
local leases = fs.readfile("/tmp/dhcp.leases")
if leases then
	for line in leases:gmatch("[^\r\n]+") do
		local _, mac, ip, host = line:match("^(%S+)%s+(%S+)%s+(%S+)%s+(%S+)")
		if mac and not seen[mac:upper()] then
			seen[mac:upper()] = true
			o:value(mac:upper(), string.format("%s (%s - %s)", mac:upper(), ip or "", host or "*"))
		end
	end
end

function m.on_after_commit(self)
	sys.call("/etc/init.d/ttl-guard reload >/dev/null 2>&1")
	sys.call("/usr/lib/ttl-guard/spoof.sh apply >/dev/null 2>&1")
	sys.call("/usr/lib/ttl-guard/guest_wifi.sh >/dev/null 2>&1")
	sys.call("/usr/lib/ttl-guard/watchdog.sh sync-cron >/dev/null 2>&1")
end

return m
