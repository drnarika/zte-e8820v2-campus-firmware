module("luci.controller.campus_guard", package.seeall)

function index()
	entry({"admin", "services", "campus_guard"}, alias("admin", "services", "campus_guard", "status"), _("Campus Guard"), 40).dependent = false
	entry({"admin", "services", "campus_guard", "status"}, template("campus_guard/status"), _("Status"), 10).leaf = true
	entry({"admin", "services", "campus_guard", "auth"}, cbi("campus_guard/auth"), _("Ruijie Auth"), 20).leaf = true
	entry({"admin", "services", "campus_guard", "anti_detect"}, cbi("campus_guard/anti_detect"), _("TTL & UA Guard"), 30).leaf = true
	entry({"admin", "services", "campus_guard", "ops"}, cbi("campus_guard/ops"), _("Spoof & Ops"), 40).leaf = true

	entry({"admin", "services", "campus_guard", "api_status"}, call("api_status")).leaf = true
	entry({"admin", "services", "campus_guard", "api_relogin"}, call("api_relogin")).leaf = true
	entry({"admin", "services", "campus_guard", "api_logout"}, call("api_logout")).leaf = true
	entry({"admin", "services", "campus_guard", "api_diag_export"}, call("api_diag_export")).leaf = true
	entry({"admin", "services", "campus_guard", "api_randmac"}, call("api_randmac")).leaf = true
end

function api_status()
	local fs = require "nixio.fs"
	local sys = require "luci.sys"
	local json = require "luci.jsonc"
	local http = require "luci.http"

	local auth_status = { state = "STOPPED", message = "daemon not running", wan_ip = "", portal_url = "", retry_count = 0 }
	local raw = fs.readfile("/var/run/eportal-authd.status")
	if raw and #raw > 0 then
		local parsed = json.parse(raw)
		if type(parsed) == "table" then
			auth_status = parsed
		end
	end

	local auth_running = (sys.call("pidof eportal-authd >/dev/null 2>&1") == 0)
	local ua2f_running = (sys.call("pidof ua2f >/dev/null 2>&1") == 0)
	local ttl_active = (sys.call("iptables -w 2 -t mangle -L TTL_GUARD_POST >/dev/null 2>&1") == 0)
	local ipid_loaded = (fs.stat("/sys/module/rkp_ipid") ~= nil)
	local tcp_ts_strip = ipid_loaded and (sys.call("iptables -w 2 -t mangle -L TTL_GUARD_POST -n 2>/dev/null | grep -qE 'MARK (or|xset) 0x40'") == 0)
	local ttyd_running = (sys.call("pidof ttyd >/dev/null 2>&1") == 0)
	local usbwan_ip = sys.exec("ifstatus usbwan 2>/dev/null | jsonfilter -e '@[\"ipv4-address\"][0].address' 2>/dev/null"):gsub("%s+", "")
	local mem_avail = sys.exec("awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo 2>/dev/null"):gsub("%s+", "")
	local logs = sys.exec("logread -e 'eportal-authd|ua2f|ttl-guard|campus-watchdog|rkp-ipid' 2>/dev/null | tail -n 20")

	http.prepare_content("application/json")
	http.write_json({
		auth_running = auth_running,
		auth = auth_status,
		ua2f_running = ua2f_running,
		ttl_active = ttl_active,
		ipid_loaded = ipid_loaded,
		tcp_ts_strip = tcp_ts_strip,
		ttyd_running = ttyd_running,
		usbwan_ip = usbwan_ip,
		mem_avail_mb = tonumber(mem_avail) or 0,
		logs = logs or ""
	})
end

function api_relogin()
	local sys = require "luci.sys"
	local http = require "luci.http"

	if sys.call("pidof eportal-authd >/dev/null 2>&1") == 0 then
		sys.call("killall -USR1 eportal-authd >/dev/null 2>&1")
	else
		sys.call("/etc/init.d/eportal-authd restart >/dev/null 2>&1")
	end

	http.prepare_content("application/json")
	http.write_json({ ok = true })
end

function api_logout()
	local sys = require "luci.sys"
	local http = require "luci.http"

	sys.call("/usr/sbin/eportal-authd --config /var/etc/eportal-authd.conf --logout >/dev/null 2>&1")
	http.prepare_content("application/json")
	http.write_json({ ok = true })
end

function api_diag_export()
	local sys = require "luci.sys"
	local http = require "luci.http"

	local report = sys.exec("/usr/lib/ttl-guard/diag_export.sh 2>&1") or ""
	http.header("Content-Disposition", 'attachment; filename="campus-guard-diag.txt"')
	http.prepare_content("text/plain; charset=utf-8")
	http.write(report)
end

function api_randmac()
	local sys = require "luci.sys"
	local http = require "luci.http"

	local vendor = http.formvalue("vendor") or "auto"
	if not vendor:match("^[a-z]+$") then
		vendor = "auto"
	end
	local mac = sys.exec("/usr/lib/ttl-guard/spoof.sh randmac " .. vendor .. " 2>/dev/null"):gsub("%s+", "")
	http.prepare_content("application/json")
	http.write_json({ mac = mac })
end
