local sys = require "luci.sys"

m = Map("ttl_guard", translate("TTL & Anti-Detection Guard"),
	translate("Unified TTL normalization, anti-probe rules, and cleartext HTTP User-Agent rewriting (UA2F)."))

s = m:section(NamedSection, "main", "ttl_guard", translate("TTL & Firewall Hardening"))
s.anonymous = false
s.addremove = false

o = s:option(Flag, "enabled", translate("Enable TTL Guard"))
o.rmempty = false

o = s:option(ListValue, "out_ttl", translate("Outgoing WAN TTL"))
o:value("64", "64 (Linux / Android / macOS)")
o:value("128", "128 (Windows)")
o.default = "64"

o = s:option(ListValue, "ipid_mode", translate("IPv4 IP-ID Anti-Detection (rkp-ipid)"))
o:value("inc", translate("Sequential Incrementing (Recommended)"))
o:value("random", translate("Random IP-ID (Higher CPU)"))
o:value("off", translate("Disabled"))
o.default = "inc"

o = s:option(Flag, "strip_tcp_ts", translate("Strip Outgoing TCP Timestamp Option (Anti-Clock-Skew)"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "set_wan_in_ttl2", translate("Set WAN Incoming TTL to 2"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "drop_ttl1", translate("Drop Incoming TTL=1 Probes"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "block_quic", translate("Block QUIC (UDP 443)"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "block_multicast", translate("Block Multicast/Broadcast Leaks"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "hijack_dns", translate("Hijack LAN DNS (Port 53) to Router"))
o.default = "1"
o.rmempty = false

o = s:option(Flag, "hijack_ntp", translate("Hijack LAN NTP (Port 123) to Router"))
o.default = "0"
o.rmempty = false

o = s:option(Flag, "block_lan_portal", translate("Block LAN Direct Access to Portal IP"))
o.default = "0"
o.rmempty = false

o = s:option(Value, "portal_ip", translate("Portal IP to Isolate"))
o.datatype = "ip4addr"
o.rmempty = true

o = s:option(Value, "connlimit_per_ip", translate("Per-Device TCP Connection Limit (0 = off)"))
o.datatype = "uinteger"
o.default = "0"

function m.on_after_commit(self)
	sys.call("/etc/init.d/ttl-guard reload >/dev/null 2>&1")
end

-- Second map on same page for UA2F
m2 = Map("ua2f", translate("HTTP User-Agent Rewriting (UA2F)"))

s2 = m2:section(NamedSection, "enabled", "ua2f", translate("UA2F Service"))
s2.anonymous = false
s2.addremove = false

o = s2:option(Flag, "enabled", translate("Enable UA2F"))
o.rmempty = false

s3 = m2:section(NamedSection, "firewall", "ua2f", translate("UA2F Firewall Scope"))
s3.anonymous = false
s3.addremove = false

o = s3:option(Flag, "handle_fw", translate("Manage Firewall Rules Automatically"))
o.default = "1"
o.rmempty = false

o = s3:option(Flag, "handle_tls", translate("Inspect Port 443 (Not recommended on 64MB)"))
o.default = "0"
o.rmempty = false

o = s3:option(Flag, "handle_intranet", translate("Rewrite Intranet HTTP Traffic"))
o.default = "1"
o.rmempty = false

function m2.on_after_commit(self)
	sys.call("/etc/init.d/ua2f restart >/dev/null 2>&1")
end

return m, m2
