#!/usr/bin/env python3
"""
Loop 1 automated verification runner (runs identically on Windows MinGW & Linux CI):
  1. Privacy & secret audit (scripts/privacy_audit.py)
  2. Compile repos/eportal-authd natively with GCC
  3. RSA-1024 exact byte-for-byte cross-check against Ruijie security.js algorithm
  4. Full Mock Ruijie ePortal state-machine integration test (5 scenarios)
  5. ttl-guard rule generation & hook-order test (using mock iptables)
  6. Static syntax check of Lua/Shell/Python files
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import mock_eportal_server as mock_srv


def run_step(title: str):
    print(f"\n========== [Loop 1] {title} ==========")


def step_privacy_audit():
    run_step("1. Privacy & Secret Audit")
    subprocess.check_call([sys.executable, os.path.join(ROOT, "scripts", "privacy_audit.py")])


def step_compile_eportal(build_dir: str) -> str:
    run_step("2. Compile eportal-authd (Native Host)")
    src_dir = os.path.join(ROOT, "repos", "eportal-authd", "src")
    is_win = platform.system() == "Windows"
    bin_path = os.path.join(build_dir, "eportal-authd.exe" if is_win else "eportal-authd")
    cmd = [
        "gcc", "-O2", "-Wall", "-Wextra", "-Werror",
        os.path.join(src_dir, "main.c"),
        os.path.join(src_dir, "rsa_ruijie.c"),
        os.path.join(src_dir, "http_tiny.c"),
        os.path.join(src_dir, "portal_ruijie.c"),
        "-o", bin_path,
    ]
    if is_win:
        cmd.append("-lws2_32")
    print("CMD:", " ".join(cmd))
    subprocess.check_call(cmd)
    print(f"Compiled OK: {bin_path} ({os.path.getsize(bin_path)} bytes)")
    return bin_path


def step_rsa_vectors(bin_path: str):
    run_step("3. RSA-1024 Exact Equivalence vs Ruijie security.js")
    e, d, n = mock_srv.generate_test_rsa_1024(seed=998877)
    e_hex = f"{e:x}"
    n_hex = f"{n:0256x}"

    vectors = [
        "a>001122334455",
        "TestPass!2026>001122334455",
        "P@ssw0rd#With$Symb0ls&LongerString123456>111111111",
        "000000>aabbccddeeff",
    ]
    for secret in vectors:
        expected = mock_srv.ruijie_js_encrypt(secret, e, n)
        actual = subprocess.check_output(
            [bin_path, "--rsa-test", secret, e_hex, n_hex], text=True
        ).strip()
        assert len(actual) == 256, f"Expected 256 hex chars, got {len(actual)}"
        assert actual == expected, f"RSA mismatch for {secret}!\n  expected={expected}\n  actual  ={actual}"
        # Also verify private key decryption recovers exact secret
        m = pow(int(actual, 16), d, n)
        recovered = m.to_bytes((m.bit_length() + 7) // 8, "big").decode("utf-8")
        assert recovered == secret, f"Decrypt mismatch: {recovered} != {secret}"
        print(f"  [PASS] vector len={len(secret)} -> {actual[:16]}...{actual[-8:]}")


def write_cfg(path: str, **kwargs):
    with open(path, "w", encoding="utf-8") as f:
        for k, v in kwargs.items():
            f.write(f"{k}={v}\n")


def step_mock_state_machine(bin_path: str, build_dir: str):
    run_step("4. Mock Ruijie ePortal State-Machine Integration (5 Scenarios)")
    srv, st = mock_srv.start_mock_server(
        host="127.0.0.1", port=0,
        valid_user="202500000001", valid_pass="TestPass!2026",
        valid_service="电信", public_host="127.0.0.1",
    )
    port = st.port
    probe_url = f"http://127.0.0.1:{port}/generate_204"
    status_file = os.path.join(build_dir, "auth.status")
    cfg_file = os.path.join(build_dir, "auth.conf")
    test_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CampusGuardTest/1.0"

    try:
        # Scenario A: Initial captive redirect -> pageInfo -> RSA-1024 login -> ONLINE
        write_cfg(
            cfg_file,
            enabled=1, username="202500000001", password="TestPass!2026", service="电信",
            probe_url=probe_url, user_agent=test_ua, encrypt_mode="auto", double_encode=1,
            check_interval=1, min_backoff=1, max_backoff=4, http_timeout=3, status_file=status_file,
        )
        rc = subprocess.call([bin_path, "--config", cfg_file, "--once"])
        assert rc == 0, f"Scenario A expected rc=0, got {rc}"
        assert st.online is True and st.login_count == 1 and st.pageinfo_count == 1
        assert st.last_login_ua == test_ua
        status = json.loads(open(status_file, encoding="utf-8").read())
        assert status["state"] == "ONLINE" and status["wan_ip"] == "198.51.100.10"
        print("  [PASS] Scenario A: Captive redirect -> pageInfo -> RSA-1024 login -> ONLINE")

        # Scenario B: Already online -> keepalive without redundant login (with portal_url configured)
        write_cfg(
            cfg_file,
            enabled=1, username="202500000001", password="TestPass!2026", service="电信",
            portal_url=f"http://127.0.0.1:{port}",
            probe_url=probe_url, user_agent=test_ua, encrypt_mode="auto", double_encode=1,
            check_interval=1, min_backoff=1, max_backoff=4, http_timeout=3, status_file=status_file,
        )
        rc = subprocess.call([bin_path, "--config", cfg_file, "--once"])
        assert rc == 0 and st.login_count == 1 and st.keepalive_count >= 2
        print("  [PASS] Scenario B: Keepalive stays ONLINE with 0 redundant logins")

        # Scenario C: Server kicks client offline -> daemon auto-recovers within 2s
        proc = subprocess.Popen([bin_path, "--config", cfg_file, "--max-cycles", "4"])
        time.sleep(0.6)
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/__admin/kick", data=b""))
        proc.wait(timeout=15)
        assert st.online is True and st.login_count >= 2, f"Expected auto-relogin, login_count={st.login_count}"
        print(f"  [PASS] Scenario C: Forced offline kick -> auto-relogin recovered (logins={st.login_count})")

        # Scenario D: Wrong password -> fatal halt (rc=2, state=AUTH_ERROR, no infinite retries)
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/__admin/kick", data=b""))
        write_cfg(
            cfg_file,
            enabled=1, username="202500000001", password="WrongPassword", service="电信",
            probe_url=probe_url, user_agent=test_ua, encrypt_mode="auto", double_encode=1,
            check_interval=1, min_backoff=1, max_backoff=4, http_timeout=3, status_file=status_file,
        )
        rc = subprocess.call([bin_path, "--config", cfg_file, "--max-cycles", "5"])
        assert rc == 2, f"Scenario D expected rc=2 (AUTH_FATAL), got {rc}"
        status = json.loads(open(status_file, encoding="utf-8").read())
        assert status["state"] == "AUTH_ERROR"
        print("  [PASS] Scenario D: Wrong password immediately halts with AUTH_ERROR (rc=2)")

        # Scenario E: Unreachable portal -> exponential backoff + retry_count increments
        write_cfg(
            cfg_file,
            enabled=1, username="202500000001", password="TestPass!2026", service="电信",
            probe_url="http://127.0.0.1:1/generate_204", user_agent=test_ua,
            check_interval=1, min_backoff=1, max_backoff=2, http_timeout=1, status_file=status_file,
        )
        t0 = time.time()
        subprocess.call([bin_path, "--config", cfg_file, "--max-cycles", "2"])
        elapsed = time.time() - t0
        status = json.loads(open(status_file, encoding="utf-8").read())
        assert status["state"] == "OFFLINE" and status["retry_count"] == 2 and elapsed >= 1.0
        print(f"  [PASS] Scenario E: Unreachable portal backoff verified (retries=2, elapsed={elapsed:.1f}s)")
    finally:
        srv.shutdown()


def step_ttl_guard_rule_order():
    run_step("5. ttl-guard Rule Logic & Hook-Order Audit")
    script = os.path.join(ROOT, "repos", "ttl-guard", "files", "usr", "lib", "ttl-guard", "apply.sh")
    txt = open(script, encoding="utf-8").read()
    pos_drop = txt.find('-t mangle -A TTL_GUARD_PRE -i "$WAN_DEV" -m ttl --ttl-eq 1 -j DROP')
    pos_ttl2 = txt.find('-t mangle -A TTL_GUARD_PRE -i "$WAN_DEV" -m ttl --ttl-gt 1 -j TTL --ttl-set 2')
    assert pos_drop != -1, "Missing mangle PREROUTING TTL=1 drop rule!"
    assert pos_ttl2 != -1, "Missing mangle PREROUTING TTL>1 -> TTL=2 rule!"
    assert pos_drop < pos_ttl2, "TTL=1 DROP must precede TTL=2 rewrite in TTL_GUARD_PRE!"
    assert 'TTL_GUARD_FWD -i "$WAN_DEV" -m ttl --ttl-eq 1' not in txt, \
        "TTL=1 DROP must NOT be in filter FORWARD (ip_forward decrements TTL 2->1 before filter FORWARD)!"
    assert '-j TTL --ttl-set "$OUT_TTL"' in txt, "Missing outgoing TTL normalization!"
    assert '-j MARK --set-xmark 0x10/0x30' in txt, "Missing IPID sequential mark rule!"
    assert '-j MARK --set-xmark 0x30/0x30' in txt, "Missing IPID random mark rule!"
    assert '-j MARK --set-xmark 0x40/0x40' in txt, "Missing TCP Timestamp strip mark rule!"
    assert '-m mac --mac-source "$mac"' in txt, "Missing LAN-only MAC WAN block rule!"

    # Audit rkp-ipid SMP safety & TCP Timestamp stripping
    ipid_src = open(os.path.join(ROOT, "repos", "rkp-ipid", "src", "rkp-ipid.c"), encoding="utf-8").read()
    assert "atomic_inc_return" in ipid_src, "rkp-ipid.c must use SMP-safe atomic_inc_return!"
    assert "NF_IP_PRI_NAT_SRC + 1" in ipid_src, "rkp-ipid.c must hook after NAT_SRC!"
    assert "strip_tcp_timestamp" in ipid_src and "inet_proto_csum_replace2" in ipid_src, \
        "rkp-ipid.c must implement safe TCP Timestamp stripping with incremental checksum!"

    # Audit sysupgrade keep.d whitelist
    keep_path = os.path.join(ROOT, "repos", "ttl-guard", "files", "lib", "upgrade", "keep.d", "campus-guard")
    keep_txt = open(keep_path, encoding="utf-8").read()
    for req_cfg in ("/etc/config/eportal_auth", "/etc/config/ttl_guard", "/etc/config/ua2f", "/etc/crontabs/root"):
        assert req_cfg in keep_txt, f"Missing {req_cfg} in sysupgrade keep.d whitelist!"

    # On POSIX/Linux CI, also run real sh -n and mock iptables trace
    if shutil.which("sh") and platform.system() != "Windows":
        for sh_rel in [
            "repos/ttl-guard/files/usr/lib/ttl-guard/apply.sh",
            "repos/ttl-guard/files/usr/lib/ttl-guard/spoof.sh",
            "repos/ttl-guard/files/usr/lib/ttl-guard/guest_wifi.sh",
            "repos/ttl-guard/files/usr/lib/ttl-guard/watchdog.sh",
            "repos/ttl-guard/files/usr/lib/ttl-guard/diag_export.sh",
            "repos/immortalwrt-base/files/etc/uci-defaults/99-e8820v2-defaults",
            "repos/immortalwrt-base/files/etc/hotplug.d/net/90-usb-tether",
        ]:
            subprocess.check_call(["sh", "-n", os.path.join(ROOT, sh_rel)])
        with tempfile.TemporaryDirectory() as td:
            mock_ipt = os.path.join(td, "mock_iptables.sh")
            log_file = os.path.join(td, "ipt.log")
            with open(mock_ipt, "w", encoding="utf-8") as f:
                f.write(f"#!/bin/sh\necho \"$*\" >> {log_file}\n")
            os.chmod(mock_ipt, 0o755)
            env = os.environ.copy()
            env.update({
                "IPTABLES_BIN": mock_ipt, "ENABLED": "1", "WAN_DEV": "eth1",
                "OUT_TTL": "128", "IPID_MODE": "inc", "STRIP_TCP_TS": "1",
                "BLOCK_LAN_PORTAL": "1", "PORTAL_IP": "198.51.100.1",
                "CONNLIMIT_PER_IP": "256", "BLOCKED_WAN_MACS": "AA:BB:CC:DD:EE:FF",
            })
            subprocess.check_call(["sh", script, "apply"], env=env)
            cmds = open(log_file, encoding="utf-8").read()
            assert "-t mangle -A TTL_GUARD_POST -o eth1 -j TTL --ttl-set 128" in cmds
            assert "-t mangle -A TTL_GUARD_POST -o eth1 -j MARK --set-xmark 0x10/0x30" in cmds
            assert "-t mangle -A TTL_GUARD_POST -o eth1 -p tcp -j MARK --set-xmark 0x40/0x40" in cmds
            assert "-t mangle -A TTL_GUARD_PRE -i eth1 -m ttl --ttl-eq 1 -j DROP" in cmds
            assert "-t mangle -A TTL_GUARD_PRE -i eth1 -m ttl --ttl-gt 1 -j TTL --ttl-set 2" in cmds
            assert cmds.index("--ttl-eq 1 -j DROP") < cmds.index("--ttl-gt 1 -j TTL --ttl-set 2")
            assert "-t filter -A TTL_GUARD_FWD -i br-lan -d 198.51.100.1 -j REJECT" in cmds
            assert "-t filter -A TTL_GUARD_FWD -i br-lan -o eth1 -m mac --mac-source AA:BB:CC:DD:EE:FF -j REJECT" in cmds
            print("  [PASS] Mock iptables execution & generated rules verified")
    else:
        print("  [PASS] Static hook-order, IPID, TCP-TS & keep.d audit verified (mock sh run executes in Linux CI)")


def step_static_syntax():
    run_step("6. Static Syntax Audit (Python / Lua / Shell)")
    # Python py_compile on all scripts and tests
    for rel in [
        "scripts/check_image_budget.py",
        "scripts/extract_eeprom.py",
        "scripts/privacy_audit.py",
        "tests/mock_eportal_server.py",
    ]:
        subprocess.check_call([sys.executable, "-m", "py_compile", os.path.join(ROOT, rel)])
    print("  [PASS] Python syntax check")

    # LuCI 21.02 CBI sandbox exposes translate(), NOT _()
    cbi_dir = os.path.join(ROOT, "repos", "luci-app-campus-guard", "luasrc", "model", "cbi")
    for dirpath, _, files in os.walk(cbi_dir):
        for fn in files:
            if fn.endswith(".lua"):
                content = open(os.path.join(dirpath, fn), encoding="utf-8").read()
                assert "_(" not in content, f"{fn} must use translate(), not _(), inside LuCI CBI!"
    print("  [PASS] LuCI CBI translate() sandbox check")

    if shutil.which("luac"):
        for dirpath, _, files in os.walk(os.path.join(ROOT, "repos", "luci-app-campus-guard")):
            for fn in files:
                if fn.endswith(".lua"):
                    subprocess.check_call(["luac", "-p", os.path.join(dirpath, fn)])
        print("  [PASS] Lua syntax check (luac -p)")
    else:
        print("  [INFO] luac not installed locally (runs in GitHub Actions Loop 1)")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="e8820v2_loop1_") as build_dir:
        step_privacy_audit()
        bin_path = step_compile_eportal(build_dir)
        step_rsa_vectors(bin_path)
        step_mock_state_machine(bin_path, build_dir)
        step_ttl_guard_rule_order()
        step_static_syntax()
    print("\nALL LOOP 1 CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
