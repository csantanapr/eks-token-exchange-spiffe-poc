"""Scan files for things that must never be committed: credentials, tokens,
real account IDs and resource IDs, and internal names. Exit 1 on any finding.

usage: python scripts/scan.py <directory> [--history]   (--history also scans every git commit)
"""

import os
import re
import subprocess
import sys

PATTERNS = {
    "AWS access key ID": r"\b(AKIA|ASIA)[0-9A-Z]{16}\b",
    "AWS secret key": r"(?i)aws_secret_access_key\s*[=:]\s*[A-Za-z0-9/+]{40}",
    "session token": r"(?i)aws_session_token\s*[=:]\s*\S{40,}",
    "JWT": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    "UUID (a real user, token or event ID)": r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    "12-digit account ID": r"(?<![\d.])\d{12}(?![\d.])",
    "Cognito user pool ID": r"\b[a-z]{2}-[a-z]+-\d_[A-Za-z0-9]{9}\b",
    "CloudFront domain": r"\b[a-z0-9]{13,14}\.cloudfront\.net\b",
    "workload identity issuer ID": r"\b[a-z0-9]{18,22}\.workloads\.tokens\.sts",
    "internal host": r"(?i)\b(corp\.amazon\.com|gitlab\.aws\.dev|code\.amazon\.com|w\.amazon\.com|amazon\.enterprise\.slack\.com|isengard|midway)\b",
    "amazon.com email": r"(?i)\b[\w.+-]+@amazon\.com\b",
    "home path": r"/(local/)?home/[a-z]+/",
}
SKIP_DIRS = {".git", ".build", ".terraform", "__pycache__", ".pytest_cache", "node_modules"}
SKIP_FILES = {"scan.py", "test_scrub_claims.py"}   # these two hold fake lookalike values on purpose
BINARY = (".png", ".jpg", ".jpeg", ".gif", ".zip", ".ico")
SAFE = {"12-digit account ID": {"111122223333", "123456789012"}}   # documentation placeholders


def scan_text(name, text, findings):
    for label, pat in PATTERNS.items():
        for m in re.finditer(pat, text):
            if m.group(0) in SAFE.get(label, ()):
                continue
            line = text.count("\n", 0, m.start()) + 1
            # Provider checksums in .terraform.lock.hcl are hex/base64, not IDs.
            if re.search(r'"(zh|h1):', text.splitlines()[line - 1]):
                continue
            findings.append(f"{name}:{line}: {label}: {m.group(0)[:40]}")


def main():
    root = sys.argv[1]
    findings = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            path = os.path.join(d, f)
            rel = os.path.relpath(path, root)
            if f in SKIP_FILES or f.endswith(BINARY):
                continue
            if re.search(r"(\.tfstate|\.tfvars|\.token|\.tok|kubeconfig)$|^tokens.*\.json$|^state.*\.json$|^svid-.*\.jwt$", f):
                findings.append(f"{rel}: file kind that must not be committed")
                continue
            try:
                scan_text(rel, open(path, encoding="utf-8").read(), findings)
            except UnicodeDecodeError:
                pass
    if "--history" in sys.argv:
        revs = subprocess.run(["git", "-C", root, "rev-list", "--all"], capture_output=True, text=True, check=True).stdout.split()
        for rev in revs:
            names = subprocess.run(["git", "-C", root, "ls-tree", "-r", "--name-only", rev],
                                   capture_output=True, text=True, check=True).stdout.split("\n")
            for n in filter(None, names):
                if os.path.basename(n) in SKIP_FILES or n.endswith(BINARY):
                    continue
                blob = subprocess.run(["git", "-C", root, "show", f"{rev}:{n}"], capture_output=True)
                try:
                    scan_text(f"{rev[:7]}:{n}", blob.stdout.decode("utf-8"), findings)
                except UnicodeDecodeError:
                    pass
            msg = subprocess.run(["git", "-C", root, "log", "-1", "--format=%an %ae %cn %ce%n%B", rev],
                                 capture_output=True, text=True).stdout
            scan_text(f"{rev[:7]}:<commit message>", msg, findings)
        print(f"scanned {len(revs)} commit(s)")
    findings = sorted(set(findings))
    for f in findings:
        print("FINDING", f)
    print(f"{len(findings)} finding(s)")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
