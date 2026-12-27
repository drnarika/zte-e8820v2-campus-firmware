#!/usr/bin/env python3
"""
Generic Privacy & Secret Audit Gate for public Git repository.
Scans all repository files to prevent accidental commits of credentials,
private keys, session tokens, device dumps, or hardcoded passwords.
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

FORBIDDEN_PATTERNS = [
    (r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", "Private key block"),
    (r"ghp_[A-Za-z0-9]{20,}", "GitHub personal access token"),
    (r"github_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained token"),
    (r"userIndex['\"]?\s*[:=]\s*['\"]?[0-9a-fA-F]{64,}", "Hardcoded hex userIndex session token"),
    (r"publicKeyModulus['\"]?\s*[:=]\s*['\"]?[0-9a-fA-F]{128,}", "Hardcoded live RSA modulus"),
]

FORBIDDEN_FILENAMES = {"whole.bin", "eeprom.bin", "config.py", ".env"}

SKIP_DIRS = {".git", "upstream", "build", "out", "__pycache__"}


def main() -> int:
    hits = []
    self_path = os.path.abspath(__file__)

    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT)
            if fn in FORBIDDEN_FILENAMES or fn.endswith((".bin", ".pcap", ".pcapng", ".key", ".pem")):
                hits.append((rel, 0, f"Forbidden binary/secret filename: {fn}"))
                continue
            if os.path.abspath(full) == self_path:
                continue
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    for lineno, line in enumerate(f, 1):
                        for pat, desc in FORBIDDEN_PATTERNS:
                            if re.search(pat, line):
                                hits.append((rel, lineno, f"Matched {desc}"))
            except OSError:
                pass

    if hits:
        print("PRIVACY AUDIT FAILED! Sensitive data detected:", file=sys.stderr)
        for rel, ln, msg in hits:
            print(f"  - {rel}:{ln} -> {msg}", file=sys.stderr)
        return 1

    print("[privacy-audit] PASSED: 0 sensitive/secret matches across repository.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
