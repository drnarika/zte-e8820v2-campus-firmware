#!/usr/bin/env python3
"""
Full Ruijie ePortal Mock Server for Loop 1 (local) and Loop 3 (QEMU 64MB E2E).

Simulates:
  - GET /generate_204: returns 204 when client is online, or Ruijie JS redirect when offline
  - POST /eportal/InterFace.do?method=pageInfo: returns 1024-bit RSA public key & passwordEncrypt=true
  - POST /eportal/InterFace.do?method=login: double/single URL-decodes form, RSA-decrypts password,
    verifies `password>mac`, marks client online, returns JSON {"result":"success","userIndex":...}
  - POST /eportal/InterFace.do?method=getOnlineUserInfo: returns "wait"/"success" when online or "fail" when offline
  - POST /eportal/InterFace.do?method=logout: marks client offline
  - GET /echo: echoes received User-Agent header (used in Loop 3 UA2F verification)
  - Control APIs:
      POST /__admin/kick          -> force client offline
      POST /__admin/reset         -> reset counters and kick offline
      GET  /__admin/stats         -> return JSON stats (online, login_count, last_ua, last_secret_ok)
"""
import argparse
import json
import random
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _is_probable_prime(n: int, k: int = 20) -> bool:
    if n < 2:
        return False
    small = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37]
    for p in small:
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    rng = random.Random(0x5255494A4945 + n)
    for _ in range(k):
        a = rng.randrange(2, n - 1)
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def generate_test_rsa_1024(seed: int = 20261227):
    """Deterministic 1024-bit RSA keypair purely for mock testing."""
    rng = random.Random(seed)
    e = 0x10001

    def gen_prime(bits: int) -> int:
        while True:
            cand = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
            if _is_probable_prime(cand):
                return cand

    while True:
        p = gen_prime(512)
        q = gen_prime(512)
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if phi % e != 0:
            n = p * q
            if n.bit_length() == 1024:
                d = pow(e, -1, phi)
                return e, d, n


def ruijie_js_encrypt(secret: str, e: int, n: int) -> str:
    """Exact port of Ruijie security.js RSAUtils.encryptedString(key, reverse(secret))."""
    rev = secret[::-1]
    a = [ord(c) for c in rev]
    chunk_size = 126  # 2 * (64 - 1) for 1024-bit modulus in 16-bit digits
    while len(a) % chunk_size != 0:
        a.append(0)
    val = 0
    for j in range(chunk_size // 2):
        digit = a[2 * j] + (a[2 * j + 1] << 8)
        val += digit << (16 * j)
    c = pow(val, e, n)
    return f"{c:0256x}"


class MockPortalState:
    def __init__(self, valid_user: str, valid_pass: str, valid_service: str, public_host: str, port: int):
        self.lock = threading.Lock()
        self.e, self.d, self.n = generate_test_rsa_1024()
        self.valid_user = valid_user
        self.valid_pass = valid_pass
        self.valid_service = valid_service
        self.public_host = public_host
        self.port = port
        self.online = False
        self.login_count = 0
        self.keepalive_count = 0
        self.pageinfo_count = 0
        self.last_login_ua = ""
        self.last_echo_ua = ""
        self.user_index = "mock_session_index_0001"
        self.expected_mac = "001122334455"


def make_handler(state: MockPortalState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, code: int, body: str, ctype: str = "application/json; charset=UTF-8", extra_headers=None):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if raw:
                self.wfile.write(raw)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/generate_204":
                with state.lock:
                    is_on = state.online
                if is_on:
                    self._send(204, "")
                else:
                    qs = (
                        f"wlanuserip=198.51.100.10&wlanacname=TEST_CAMPUS_AC&"
                        f"t=wired-v2&nasip=198.51.100.1&mac={state.expected_mac}"
                    )
                    redir = f"http://{state.public_host}:{state.port}/eportal/index.jsp?{qs}"
                    html = f"<script>top.self.location.href='{redir}'</script>"
                    self._send(200, html, ctype="text/html; charset=UTF-8", extra_headers={"Set-Cookie": "EPORTAL_JSESS=mock123; Path=/"})
                return

            if parsed.path == "/echo":
                ua = self.headers.get("User-Agent", "")
                with state.lock:
                    state.last_echo_ua = ua
                self._send(200, json.dumps({"user_agent": ua}))
                return

            if parsed.path == "/__admin/stats":
                with state.lock:
                    data = {
                        "online": state.online,
                        "login_count": state.login_count,
                        "keepalive_count": state.keepalive_count,
                        "pageinfo_count": state.pageinfo_count,
                        "last_login_ua": state.last_login_ua,
                        "last_echo_ua": state.last_echo_ua,
                    }
                self._send(200, json.dumps(data))
                return

            self._send(404, json.dumps({"error": "not found"}))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            method = qs.get("method", [""])[0]

            if parsed.path == "/__admin/kick":
                with state.lock:
                    state.online = False
                self._send(200, json.dumps({"ok": True, "online": False}))
                return

            if parsed.path == "/__admin/reset":
                with state.lock:
                    state.online = False
                    state.login_count = 0
                    state.keepalive_count = 0
                    state.pageinfo_count = 0
                    state.last_login_ua = ""
                    state.last_echo_ua = ""
                self._send(200, json.dumps({"ok": True}))
                return

            if parsed.path == "/eportal/InterFace.do":
                form = urllib.parse.parse_qs(raw, keep_blank_values=True)
                if method == "pageInfo":
                    with state.lock:
                        state.pageinfo_count += 1
                        payload = {
                            "passwordEncrypt": "true",
                            "publicKeyExponent": f"{state.e:x}",
                            "publicKeyModulus": f"{state.n:0256x}",
                            "service": {state.valid_service: state.valid_service},
                        }
                    self._send(200, json.dumps(payload))
                    return

                if method == "getOnlineUserInfo":
                    with state.lock:
                        state.keepalive_count += 1
                        is_on = state.online
                    if is_on:
                        self._send(200, json.dumps({
                            "result": "wait",
                            "userIndex": state.user_index,
                            "userIp": "198.51.100.10",
                            "service": state.valid_service,
                        }))
                    else:
                        self._send(200, json.dumps({"result": "fail", "message": "offline"}))
                    return

                if method == "logout":
                    with state.lock:
                        state.online = False
                    self._send(200, json.dumps({"result": "success", "message": "logged out"}))
                    return

                if method == "login":
                    # Ruijie login_bch.js double-encodes fields; form parsing already decoded once
                    def dec(k: str) -> str:
                        v = form.get(k, [""])[0]
                        return urllib.parse.unquote(v)

                    uid = dec("userId")
                    pwd_field = dec("password")
                    svc = dec("service")
                    pe = dec("passwordEncrypt")
                    ua = self.headers.get("User-Agent", "")

                    if pe == "true":
                        try:
                            c = int(pwd_field, 16)
                            m = pow(c, state.d, state.n)
                            m_bytes = m.to_bytes((m.bit_length() + 7) // 8, "big")
                            secret = m_bytes.decode("utf-8")
                        except Exception as ex:
                            self._send(200, json.dumps({"result": "fail", "message": f"decrypt error: {ex}"}))
                            return
                        expected_secret = f"{state.valid_pass}>{state.expected_mac}"
                        pwd_ok = (secret == expected_secret)
                    else:
                        pwd_ok = (pwd_field == state.valid_pass)

                    if uid != state.valid_user or not pwd_ok:
                        self._send(200, json.dumps({"result": "fail", "message": "密码错误 (wrong password)"}))
                        return
                    if state.valid_service and svc != state.valid_service:
                        self._send(200, json.dumps({"result": "fail", "message": f"invalid service: {svc}"}))
                        return

                    with state.lock:
                        state.online = True
                        state.login_count += 1
                        state.last_login_ua = ua
                    self._send(200, json.dumps({
                        "result": "success",
                        "message": "认证成功",
                        "userIndex": state.user_index,
                    }))
                    return

            self._send(404, json.dumps({"error": "unknown endpoint"}))

    return Handler


def start_mock_server(host="127.0.0.1", port=0, valid_user="202500000001", valid_pass="TestPass!2026",
                      valid_service="电信", public_host=None):
    state = MockPortalState(valid_user, valid_pass, valid_service, public_host or host, port)
    server = ThreadingHTTPServer((host, port), make_handler(state))
    state.port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, state


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--public-host", default="10.0.2.2")
    ap.add_argument("--user", default="202500000001")
    ap.add_argument("--password", default="TestPass!2026")
    ap.add_argument("--service", default="电信")
    args = ap.parse_args()

    srv, st = start_mock_server(
        host=args.host, port=args.port,
        valid_user=args.user, valid_pass=args.password,
        valid_service=args.service, public_host=args.public_host,
    )
    print(f"[mock-eportal] listening on {args.host}:{st.port} (public={args.public_host}:{st.port})", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
