local sys = require "luci.sys"

m = Map("eportal_auth", translate("Ruijie ePortal Auto-Login"),
	translate("Automatic login and keepalive daemon for Ruijie ePortal campus networks."))

s = m:section(NamedSection, "main", "eportal", translate("Account & Portal Settings"))
s.anonymous = false
s.addremove = false

o = s:option(Flag, "enabled", translate("Enable Auto-Login"))
o.rmempty = false

o = s:option(Value, "username", translate("Username / Student ID"))
o.rmempty = true

o = s:option(Value, "password", translate("Password"))
o.password = true
o.rmempty = true

o = s:option(Value, "service", translate("ISP / Service Name"),
	translate("Match your portal's service name (leave empty if default service is used)."))
o.rmempty = true

o = s:option(Value, "portal_url", translate("Portal Base URL (Optional)"),
	translate("Auto-detected from captive redirect if left blank, e.g. http://10.0.0.1"))
o.rmempty = true

o = s:option(Value, "probe_url", translate("Connectivity Probe URL"))
o.default = "http://connect.rom.miui.com/generate_204"
o.rmempty = false

o = s:option(Value, "user_agent", translate("Spoofed User-Agent"),
	translate("Keep consistent with your UA Guard profile."))
o.default = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

o = s:option(ListValue, "encrypt_mode", translate("Password RSA Encryption"))
o:value("auto", translate("Auto (Detect from pageInfo)"))
o:value("always", translate("Always RSA-1024"))
o:value("never", translate("Plaintext (No encryption)"))
o.default = "auto"

o = s:option(Flag, "double_encode", translate("Double URL-Encode Form Fields"),
	translate("Required by Ruijie login_bch.js portals."))
o.default = "1"
o.rmempty = false

o = s:option(Value, "check_interval", translate("Keepalive Interval (seconds)"))
o.datatype = "range(10,600)"
o.default = "45"

function m.on_after_commit(self)
	sys.call("/etc/init.d/eportal-authd restart >/dev/null 2>&1")
end

return m
