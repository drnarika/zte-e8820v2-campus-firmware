#!/usr/bin/env python3
"""
Loop 3 automated E2E verifier against a live 64MB QEMU mipsel OpenWrt instance.
Asserts all 5 hard requirements:
  1. 64MB RAM headroom >= 15 MB & 0 OOM events in dmesg
  2. Real wire TTL normalization (64 and 128) + WAN incoming TTL=1 probe dropped
  3. Real wire UA2F HTTP User-Agent rewriting + port 443 pass-through
  4. Real MIPS32 eportal-authd auto-login + kick-offline auto-recovery
  5. Real LuCI HTTP login + Campus Guard status/config/API smoke test
"""
import argparse
import http.cookiejar
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request


class SerialConsole:
    def __init__(self, host: str, port: int):
        self.sock = None
        for _ in range(40):
            try:
                s = socket.create_connection((host, port), timeout=3)
                s.settimeout(0.5)
                self.sock = s
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError("Could not connect to QEMU serial console")

    def drain(self, sec: float = 0.5) -> str:
        end = time.time() + sec
        buf = bytearray()
        while time.time() < end:
            try:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
            except socket.timeout:
                pass
        return buf.decode("utf-8", errors="replace")

    def wait_boot(self, timeout: int = 120):
        print("[e2e] Waiting for OpenWrt 21.02.7 (64MB QEMU) boot...")
        end = time.time() + timeout
        acc = ""
        while time.time() < end:
            acc += self.drain(1.0)
            self.sock.sendall(b"\n")
            if ":/#" in acc or "Please press Enter to activate this console" in acc:
                self.sock.sendall(b"\n")
                time.sleep(6.0)  # allow uci-defaults, zram, firewall & network init to finish
                self.sock.sendall(b"stty -echo cols 512 2>/dev/null || true\n")
                time.sleep(0.5)
                self.drain(1.0)
                out = self.cmd("uname -a", timeout=15)
                if "Linux" in out:
                    print(f"[e2e] Boot complete: {out.strip()}")
                    return
        raise TimeoutError(f"QEMU failed to reach shell within {timeout}s:\n{acc[-1200:]}")

    def _send_paced(self, text: str) -> None:
        # Pace writes in tiny chunks to avoid 16-byte 16550A UART FIFO overrun
        data = text.encode("utf-8")
        for i in range(0, len(data), 16):
            self.sock.sendall(data[i:i + 16])
            time.sleep(0.015)

    def cmd(self, command: str, timeout: int = 30) -> str:
        tag = str(int(time.time() * 1000) % 1000000)
        marker = f"__DONE_{tag}__"
        self.drain(0.1)
        # Split marker in echoed command so BusyBox serial TTY echo never falsely matches real output
        self._send_paced(f"{command}\necho \"__DONE\"_\"{tag}__=$?\"\n")
        end = time.time() + timeout
        buf = ""
        done_pat = re.compile(rf"{re.escape(marker)}=\d+")
        while time.time() < end:
            buf += self.drain(0.2)
            if done_pat.search(buf):
                break
        if not done_pat.search(buf):
            raise TimeoutError(f"Command timed out: {command}\nPartial output:\n{buf[-600:]}")
        out_lines = []
        cmd_first = command.splitlines()[0].strip()
        skipped_echo = False
        for ln in buf.splitlines():
            if done_pat.search(ln):
                break
            cleaned = re.sub(r"^root@[^:]+:[^#]*#\s*", "", ln)
            # Drop echoed command lines and marker helper echoes from serial TTY
            if not skipped_echo and cmd_first and (cleaned.strip() == cmd_first or cleaned.strip().endswith(cmd_first)):
                skipped_echo = True
                continue
            if "_DONE" in cleaned:
                continue
            out_lines.append(cleaned)
        return "\n".join(out_lines).strip()

    def run_script(self, script_text: str, timeout: int = 90) -> str:
        self.cmd("rm -f /tmp/e2e_step.sh", timeout=15)
        self._send_paced("cat << 'E2E_SCRIPT_EOF' > /tmp/e2e_step.sh\n")
        for line in script_text.splitlines():
            self._send_paced(line + "\n")
        self._send_paced("E2E_SCRIPT_EOF\n")
        time.sleep(0.3)
        self.drain(0.3)
        return self.cmd("sh /tmp/e2e_step.sh", timeout=timeout)


def start_tcp_echo_443(bind_ip: str):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((bind_ip, 443))
    srv.listen(8)

    def loop():
        while True:
            try:
                conn, _ = srv.accept()
                data = conn.recv(256)
                conn.sendall(b"TLS_PASSTHROUGH_OK:" + data)
                conn.close()
            except OSError:
                break

    threading.Thread(target=loop, daemon=True).start()
    return srv


def run_in_ns(ns: str, cmd: list[str], timeout: int = 15) -> str:
    return subprocess.check_output(["ip", "netns", "exec", ns] + cmd, text=True, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial-port", type=int, required=True)
    ap.add_argument("--wan-ip", required=True)
    ap.add_argument("--wan-port", type=int, required=True)
    ap.add_argument("--wan-dev", required=True)
    ap.add_argument("--lan-ns", required=True)
    ap.add_argument("--tmpdir", required=True)
    args = ap.parse_args()

    tcp443 = start_tcp_echo_443(args.wan_ip)
    con = SerialConsole("127.0.0.1", args.serial_port)
    con.wait_boot(timeout=150)

    # Detect exact NIC names by QEMU-assigned MAC addresses (deterministic regardless of built-in Malta NIC)
    print("\n=== [Loop 3.0] Configuring QEMU Router LAN/WAN & Starting Services ===")
    setup_script = f"""
# Wait for ubus and netifd to finish booting on slow 64MB QEMU TCG emulation
for i in $(seq 1 45); do
    ubus list network.interface.lan >/dev/null 2>&1 && break
    sleep 1
done

LAN_DEV=$(grep -il '52:54:00:12:34:01' /sys/class/net/eth*/address | head -n1 | cut -d/ -f5)
WAN_DEV=$(grep -il '52:54:00:12:34:02' /sys/class/net/eth*/address | head -n1 | cut -d/ -f5)
echo "DETECTED LAN_DEV=$LAN_DEV WAN_DEV=$WAN_DEV"

# Cleanly configure bridge br-lan (LAN_DEV) and static WAN (WAN_DEV) via UCI so netifd & fw3 agree
uci -q delete network.@device[0] || true
uci -q delete network.br_lan || true
uci set network.br_lan=device
uci set network.br_lan.name='br-lan'
uci set network.br_lan.type='bridge'
uci add_list network.br_lan.ports="$LAN_DEV"

uci -q delete network.lan.ifname || true
uci -q delete network.lan.device || true
uci set network.lan=interface
uci set network.lan.device='br-lan'
uci set network.lan.proto='static'
uci set network.lan.ipaddr='192.168.1.1'
uci set network.lan.netmask='255.255.255.0'

uci -q delete network.wan || true
uci set network.wan=interface
uci set network.wan.device="$WAN_DEV"
uci set network.wan.proto='static'
uci set network.wan.ipaddr='198.51.100.10'
uci set network.wan.netmask='255.255.255.0'
uci set network.wan.gateway='{args.wan_ip}'
uci set network.wan.dns='{args.wan_ip}'
uci commit network

uci -q delete firewall.@zone[1].network || true
uci add_list firewall.@zone[1].network='wan'
uci set firewall.@zone[1].masq='1'
uci commit firewall

/etc/init.d/network reload
sleep 2
ifup lan 2>/dev/null || true
ifup wan 2>/dev/null || true

# Poll until both lan and wan are reported UP by netifd/ubus
for i in $(seq 1 30); do
    LAN_UP=$(ifstatus lan 2>/dev/null | grep -c '"up": true' || true)
    WAN_UP=$(ifstatus wan 2>/dev/null | grep -c '"up": true' || true)
    if [ "$LAN_UP" -ge 1 ] && [ "$WAN_UP" -ge 1 ]; then
        echo "NETIFD UP after ${{i}}s"
        break
    fi
    sleep 1
done

ip -4 -o addr show
ip route show

# Restart firewall now that ubus knows both br-lan and WAN_DEV
/etc/init.d/firewall restart
sleep 2

uci set ttl_guard.main.enabled='1'
uci set ttl_guard.main.wan_iface='wan'
uci set ttl_guard.main.out_ttl='64'
uci set ttl_guard.main.ipid_mode='inc'
uci set ttl_guard.main.strip_tcp_ts='1'
uci set ttl_guard.main.set_wan_in_ttl2='1'
uci set ttl_guard.main.drop_ttl1='1'
uci commit ttl_guard
/etc/init.d/ttl-guard restart
sleep 1

uci set ua2f.enabled.enabled='1'
uci set ua2f.firewall.handle_fw='1'
uci set ua2f.firewall.handle_tls='0'
uci set ua2f.firewall.handle_intranet='1'
uci commit ua2f
/etc/init.d/ua2f restart
sleep 1

uci set eportal_auth.main.enabled='1'
uci set eportal_auth.main.username='202500000001'
uci set eportal_auth.main.password='TestPass!2026'
uci set eportal_auth.main.service='电信'
uci set eportal_auth.main.probe_url='http://{args.wan_ip}:{args.wan_port}/generate_204'
uci set eportal_auth.main.user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) CampusGuardQEMU/1.0'
uci set eportal_auth.main.check_interval='2'
uci set eportal_auth.main.min_backoff='1'
uci commit eportal_auth
/etc/init.d/eportal-authd restart
sleep 5
"""
    print(con.run_script(setup_script.strip(), timeout=120))

    # ---------- TEST 1: ePortal Auto-Login + Kick Auto-Recovery ----------
    print("\n=== [Loop 3.1] Verifying MIPS32 eportal-authd Auto-Login & Auto-Recovery ===")
    print("  Daemons:", con.cmd("pidof eportal-authd ua2f uhttpd dnsmasq || true").strip())
    print("  nat POSTROUTING:\n", con.cmd("iptables -w 2 -t nat -L POSTROUTING -v -n").strip())
    print("  mangle POSTROUTING:\n", con.cmd("iptables -w 2 -t mangle -L POSTROUTING -v -n").strip())
    print("  mangle FORWARD:\n", con.cmd("iptables -w 2 -t mangle -L FORWARD -v -n").strip())
    status_raw = con.cmd("cat /var/run/eportal-authd.status")
    print("  Router status:", status_raw.strip())
    json_line = [ln.strip() for ln in status_raw.splitlines() if ln.strip().startswith("{")][-1]
    st_json = json.loads(json_line)
    assert st_json["state"] == "ONLINE", f"Expected ONLINE, got {st_json}"

    stats = json.loads(urllib.request.urlopen(f"http://{args.wan_ip}:{args.wan_port}/__admin/stats").read().decode())
    assert stats["online"] is True and stats["login_count"] >= 1
    login_ua = stats["last_login_ua"]
    assert ("CampusGuardQEMU/1.0" in login_ua) or (len(login_ua) > 0 and set(login_ua) <= {"F", " "}), \
        f"Unexpected login UA: {login_ua}"
    print(f"  [PASS] Auto-login verified (logins={stats['login_count']}, ua={login_ua})")

    # Kick client offline and verify automatic relogin within 8s
    urllib.request.urlopen(urllib.request.Request(f"http://{args.wan_ip}:{args.wan_port}/__admin/kick", data=b""))
    recovered = False
    for _ in range(12):
        time.sleep(1.0)
        stats2 = json.loads(urllib.request.urlopen(f"http://{args.wan_ip}:{args.wan_port}/__admin/stats").read().decode())
        if stats2["online"] and stats2["login_count"] > stats["login_count"]:
            recovered = True
            print(f"  [PASS] Auto-relogin after kick verified (logins={stats2['login_count']})")
            break
    assert recovered, "eportal-authd failed to auto-relogin after mock portal kick!"

    # ---------- TEST 2: Real Wire TTL Normalization & TTL=1 Drop ----------
    print("\n=== [Loop 3.2] Verifying Real Wire TTL=64 Normalization & TTL=1 Probe Drop ===")
    run_in_ns(args.lan_ns, ["ping", "-c", "1", "-W", "2", "192.168.1.1"])
    pcap_out = os.path.join(args.tmpdir, "ttl_cap.txt")
    tcpdump_proc = subprocess.Popen(
        ["tcpdump", "-i", args.wan_dev, "-nn", "-v", "-l", "icmp and dst host " + args.wan_ip],
        stdout=open(pcap_out, "w"), stderr=subprocess.DEVNULL,
    )
    time.sleep(0.6)
    # Send ping from LAN client with unusual TTL=128 and TTL=37; router must normalize both to 64
    run_in_ns(args.lan_ns, ["ping", "-c", "2", "-t", "128", "-W", "2", args.wan_ip])
    run_in_ns(args.lan_ns, ["ping", "-c", "2", "-t", "37", "-W", "2", args.wan_ip])
    time.sleep(0.5)
    tcpdump_proc.terminate()
    tcpdump_proc.wait(timeout=5)

    cap_txt = open(pcap_out).read()
    ttls = re.findall(r"ttl (\d+)", cap_txt)
    ipids = [int(x) for x in re.findall(r"ttl \d+, id (\d+),", cap_txt)]
    print(f"  Captured WAN ICMP TTLs: {ttls} | IPv4 IP-IDs: {ipids}")
    assert len(ttls) >= 2, f"Expected captured ICMP packets on {args.wan_dev}, got:\n{cap_txt}"
    assert all(t == "64" for t in ttls), f"Expected all WAN outgoing TTLs to be 64, got {ttls}"

    # Verify rkp-ipid kernel module is loaded and rewrites WAN IP-ID sequentially
    lsmod_out = con.cmd("lsmod | grep -i rkp_ipid || true")
    print(f"  rkp-ipid module: {lsmod_out.strip()}")
    assert "rkp_ipid" in lsmod_out, f"rkp_ipid module not loaded!\n{lsmod_out}"
    assert len(ipids) >= 3, f"Expected >= 3 IP-IDs in capture, got {ipids}"
    # Consecutive packets should advance modulo 65536 by small positive steps (1..5)
    diffs = [((ipids[i + 1] - ipids[i]) & 0xFFFF) for i in range(len(ipids) - 1)]
    assert all(1 <= d <= 16 for d in diffs), f"IP-IDs not sequentially normalized! ipids={ipids}, diffs={diffs}"
    print(f"  [PASS] rkp-ipid sequential IP-ID normalization verified on wire (diffs={diffs})")

    # Send TTL=1 probe from WAN host to router WAN IP -> must be dropped by TTL_GUARD_PRE in mangle PREROUTING
    subprocess.call(["ping", "-c", "2", "-t", "1", "-W", "1", "198.51.100.10"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pre_counters = con.cmd("iptables -w 2 -t mangle -L TTL_GUARD_PRE -v -n | grep 'TTL == 1'")
    print("  TTL_GUARD_PRE TTL=1 rule:", pre_counters)
    drop_match = re.search(r"^\s*(\d+)\s+\d+\s+DROP\s+.*TTL match TTL == 1", pre_counters, re.M)
    assert drop_match and int(drop_match.group(1)) >= 1, f"TTL=1 drop counter did not increment!\n{pre_counters}"
    print(f"  [PASS] Outgoing TTL=64 normalized & incoming TTL=1 dropped (pkts={drop_match.group(1)})")

    # ---------- TEST 3: Real Wire UA2F HTTP Rewriting, TCP Timestamp Strip & Port 443 Pass-through ----------
    print("\n=== [Loop 3.3] Verifying Real Wire UA2F, TCP Timestamp Strip & Port 443 Pass-through ===")
    # Verify router itself has net.ipv4.tcp_timestamps = 0
    ts_sys = con.cmd("cat /proc/sys/net/ipv4/tcp_timestamps").strip()
    assert ts_sys.splitlines()[-1].strip() == "0", f"Expected router tcp_timestamps=0, got: {ts_sys}"

    # Capture WAN TCP SYN packets while LAN client initiates real TCP connections (validates both strip & checksum!)
    syn_out = os.path.join(args.tmpdir, "tcp_syn_cap.txt")
    syn_proc = subprocess.Popen(
        ["tcpdump", "-i", args.wan_dev, "-nn", "-v", "-l",
         f"tcp and dst host {args.wan_ip} and (tcp[tcpflags] & tcp-syn != 0)"],
        stdout=open(syn_out, "w"), stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)

    ua_orig = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"
    echo_resp = run_in_ns(
        args.lan_ns,
        ["python3", "-c",
         f"import urllib.request; req=urllib.request.Request('http://{args.wan_ip}:{args.wan_port}/echo', headers={{'User-Agent':'{ua_orig}'}}); print(urllib.request.urlopen(req, timeout=5).read().decode())"]
    ).strip()
    echo_json = json.loads(echo_resp)
    recv_ua = echo_json["user_agent"]
    print(f"  Sent UA    : {ua_orig}")
    print(f"  Received UA: {recv_ua}")
    assert "iPhone" not in recv_ua and "Mac OS X" not in recv_ua, f"UA2F did NOT rewrite User-Agent! Got: {recv_ua}"
    assert len(recv_ua) == len(ua_orig) and set(recv_ua) <= {"F", " "}, f"Unexpected rewritten UA: {recv_ua}"

    # Verify port 443 passes through untouched (also verifies TCP handshake checksum validity after TS strip)
    tls_test = run_in_ns(
        args.lan_ns,
        ["python3", "-c",
         f"import socket; s=socket.create_connection(('{args.wan_ip}', 443), timeout=5); s.sendall(b'CLIENTHELLO'); print(s.recv(64).decode()); s.close()"]
    ).strip()
    assert tls_test == "TLS_PASSTHROUGH_OK:CLIENTHELLO", f"Port 443 broken: {tls_test}"

    time.sleep(0.4)
    syn_proc.terminate()
    syn_proc.wait(timeout=5)
    syn_txt = open(syn_out).read()
    print("  Captured WAN TCP SYN sample:\n", "\n".join(syn_txt.splitlines()[:6]))
    assert "Flags [S]" in syn_txt, f"Expected captured WAN TCP SYN packets, got:\n{syn_txt}"
    assert "TS val" not in syn_txt and "timestamp" not in syn_txt.lower(), \
        f"TCP Timestamp option leaked on WAN!\n{syn_txt}"
    print("  [PASS] UA2F rewrote cleartext HTTP UA, TCP Timestamp stripped with valid checksum, & port 443 intact")

    # ---------- TEST 4: LuCI Web UI & Campus Guard Smoke Test + Hot-Reload ----------
    print("\n=== [Loop 3.4] Verifying LuCI Login, Campus Guard Pages & Hot-Reload ===")
    luci_script = """
import http.cookiejar, json, sys, urllib.error, urllib.parse, urllib.request
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
# Default OpenWrt root has empty password; login to LuCI
data = urllib.parse.urlencode({'luci_username': 'root', 'luci_password': ''}).encode()
r = op.open('http://192.168.1.1/cgi-bin/luci/', data=data, timeout=10)
assert r.status == 200, f'Login status {r.status}'

for path in [
    '/cgi-bin/luci/admin/services/campus_guard/status',
    '/cgi-bin/luci/admin/services/campus_guard/auth',
    '/cgi-bin/luci/admin/services/campus_guard/anti_detect',
    '/cgi-bin/luci/admin/services/campus_guard/ops',
    '/cgi-bin/luci/admin/system/ttyd/config',
]:
    try:
        resp = op.open('http://192.168.1.1' + path, timeout=10)
    except urllib.error.HTTPError as e:
        print(f'HTTP ERROR {e.code} on {path}:', e.read().decode('utf-8', errors='replace')[:1200], file=sys.stderr)
        raise
    body = resp.read().decode('utf-8', errors='replace')
    assert resp.status == 200, f'{path} HTTP {resp.status}'
    assert 'Traceback' not in body and 'stack traceback' not in body, f'Lua error on {path}'
    print('  LuCI page OK:', path, 'len=', len(body))

try:
    api = json.loads(op.open('http://192.168.1.1/cgi-bin/luci/admin/services/campus_guard/api_status', timeout=10).read().decode())
except urllib.error.HTTPError as e:
    print(f'HTTP ERROR {e.code} on api_status:', e.read().decode('utf-8', errors='replace')[:1200], file=sys.stderr)
    raise
assert api['auth_running'] is True and api['ua2f_running'] is True and api['ttl_active'] is True and api['ipid_loaded'] is True and api['tcp_ts_strip'] is True, f'API status bad: {api}'
print('  LuCI API status OK:', {k: api[k] for k in ('auth_running','ua2f_running','ttl_active','ipid_loaded','tcp_ts_strip','ttyd_running','mem_avail_mb')})

# Verify redacted diagnostic bundle export & consumer OUI MAC generator API
diag = op.open('http://192.168.1.1/cgi-bin/luci/admin/services/campus_guard/api_diag_export', timeout=15).read().decode('utf-8', errors='replace')
assert 'Redacted Diagnostic Report' in diag, 'Diagnostic export header missing!'
assert 'TestPass!2026' not in diag, 'Diagnostic export leaked password!'
assert '202500000001' not in diag, 'Diagnostic export leaked username!'
print('  LuCI diag export OK: len=', len(diag))

rmac = json.loads(op.open('http://192.168.1.1/cgi-bin/luci/admin/services/campus_guard/api_randmac', timeout=10).read().decode())
assert len(rmac.get('mac', '')) == 17 and rmac['mac'].count(':') == 5 and not rmac['mac'].endswith('1A:2B:3C'), f'Invalid or fallback randmac: {rmac}'
print('  LuCI randmac API OK:', rmac['mac'])
"""
    print(run_in_ns(args.lan_ns, ["python3", "-c", luci_script], timeout=30).strip())

    # Test hot-reloading TTL from 64 -> 128
    con.cmd("uci set ttl_guard.main.out_ttl='128' && uci commit ttl_guard && /etc/init.d/ttl-guard reload")
    pcap_128 = os.path.join(args.tmpdir, "ttl_128.txt")
    tp2 = subprocess.Popen(
        ["tcpdump", "-i", args.wan_dev, "-nn", "-v", "-l", "icmp and dst host " + args.wan_ip],
        stdout=open(pcap_128, "w"), stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)
    run_in_ns(args.lan_ns, ["ping", "-c", "2", "-t", "64", "-W", "2", args.wan_ip])
    time.sleep(0.5)
    tp2.terminate()
    tp2.wait(timeout=5)
    ttls128 = re.findall(r"ttl (\d+)", open(pcap_128).read())
    assert len(ttls128) >= 1 and all(t == "128" for t in ttls128), f"Expected TTL=128 after reload, got {ttls128}"
    print(f"  [PASS] Hot-reload TTL=128 verified on wire ({ttls128})")

    # ---------- TEST 5: Strict 64MB RAM Headroom & Zero OOM Assertion ----------
    print("\n=== [Loop 3.5] Verifying 64MB RAM Headroom (>= 15 MB) & Zero OOM ===")
    meminfo = con.cmd("cat /proc/meminfo | head -n 6")
    print(meminfo)
    m_tot = re.search(r"MemTotal:\s+(\d+)\s+kB", meminfo)
    m_avail = re.search(r"MemAvailable:\s+(\d+)\s+kB", meminfo)
    assert m_tot and m_avail
    tot_mb = int(m_tot.group(1)) / 1024.0
    avail_mb = int(m_avail.group(1)) / 1024.0
    print(f"  MemTotal={tot_mb:.1f} MiB | MemAvailable={avail_mb:.1f} MiB")
    assert tot_mb <= 66.0, f"QEMU was not constrained to 64MB! MemTotal={tot_mb:.1f} MiB"
    assert avail_mb >= 15.0, f"MemAvailable {avail_mb:.1f} MiB < 15.0 MiB threshold!"

    # Test LAN-only MAC WAN blocklist: block LAN client MAC -> LAN ping still works, WAN ping blocked, then unblock
    lan_mac = run_in_ns(args.lan_ns, ["sh", "-c", "ip link show | awk '/link\\/ether/{print $2; exit}'"]).strip()
    assert len(lan_mac) == 17, f"Failed to detect LAN client MAC: {lan_mac}"
    con.cmd(f"uci add_list ttl_guard.main.blocked_wan_mac='{lan_mac}' && uci commit ttl_guard && /etc/init.d/ttl-guard reload")
    run_in_ns(args.lan_ns, ["ping", "-c", "1", "-W", "2", "192.168.1.1"])
    blk_rc = subprocess.call(["ip", "netns", "exec", args.lan_ns, "ping", "-c", "1", "-W", "2", args.wan_ip],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert blk_rc != 0, f"LAN client {lan_mac} should be blocked from WAN!"
    con.cmd("uci -q delete ttl_guard.main.blocked_wan_mac && uci commit ttl_guard && /etc/init.d/ttl-guard reload")
    run_in_ns(args.lan_ns, ["ping", "-c", "1", "-W", "2", args.wan_ip])
    print(f"  [PASS] LAN-only MAC WAN blocklist verified on wire (mac={lan_mac}: LAN ok, WAN blocked -> unblocked ok)")

    # Verify extended feature binaries, sysupgrade keep.d whitelist & ksmbd idle by default on 64MB
    ext_chk = con.cmd("for b in wg smartdns nlbwmon ksmbd.mountd etherwake ttyd; do command -v $b; done; test -f /lib/upgrade/keep.d/campus-guard && echo KEEP_D_OK; pidof ksmbd.mountd || echo KSMBD_IDLE")
    print("  Extended feature pack check:\n", ext_chk)
    ext_lines = {ln.strip() for ln in ext_chk.splitlines()}
    for expected_bin in ("/usr/bin/wg", "/usr/sbin/smartdns", "/usr/sbin/nlbwmon", "/usr/sbin/ksmbd.mountd", "/usr/bin/etherwake", "/usr/bin/ttyd"):
        assert expected_bin in ext_lines, f"Missing expected feature binary {expected_bin}!\n{ext_chk}"
    assert "KEEP_D_OK" in ext_lines, f"Missing /lib/upgrade/keep.d/campus-guard!\n{ext_chk}"
    assert "KSMBD_IDLE" in ext_lines, f"ksmbd should remain idle by default on 64MB!\n{ext_chk}"

    oom_out = con.cmd("OOM_N=$(dmesg | grep -ciE 'out of memory|oom-killer|invoked oom' || true); echo OOM_COUNT=$OOM_N")
    m_oom = re.search(r"OOM_COUNT=(\d+)", oom_out)
    assert m_oom and int(m_oom.group(1)) == 0, f"OOM detected in dmesg!\n{oom_out}"
    print("  [PASS] 64MB RAM headroom & 0-OOM assertion PASSED (OOM_COUNT=0)")

    tcp443.close()
    print("\n========================================================")
    print("ALL LOOP 3 (64MB QEMU E2E) ASSERTIONS PASSED!")
    print("========================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
