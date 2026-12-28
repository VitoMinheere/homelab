#!/usr/bin/env python3
"""Fail if a tracked manifest holds a secret in plaintext.

The script reads every tracked *.yaml and *.yml file and does two checks:

1. A `kind: Secret` document must be SOPS-encrypted. Each value below `data`
   or `stringData` must start with ENC[, and the document must have a `sops:`
   block.
2. Any other document must not give a literal value to a key that looks like a
   password, a token or a key. Use `existingSecret` or a SOPS-encrypted Secret.

The script uses only the standard library. Run it from any directory in the
repo: `python3 scripts/check_plaintext_secrets.py`.
"""

import os
import re
import subprocess
import sys

# A key whose value is probably a credential.
SENSITIVE_KEY = re.compile(
    r"^\s*-?\s*("
    r"adminPassword|password|passwd"
    r"|[A-Za-z_]*[Pp]assword|[A-Za-z_]*[Tt]oken|[A-Za-z_]*[Ss]ecret"
    r"|api[_-]?[Kk]ey|secret[_-]?[Kk]ey"
    r"|[A-Z_]*(?:PASSWORD|TOKEN|SECRET|API_KEY)"
    r")\s*:\s*(\S.*)$"
)
# Values that are not a literal credential: encrypted, templated, empty, or the
# start of a nested block.
SAFE_VALUE = re.compile(
    r"^(ENC\[|\{\{|\$\(|\$\{|\"\"$|''$|null$|~$|true$|false$|[|>][+-]?$)"
)
# Keys that hold the name of a Secret or of a key in a Secret, not a value.
REFERENCE_KEY = re.compile(
    r"(existingSecret|secretName|secretRef|secretKeyRef|[a-z]Key|KeyRef"
    r"|tokenSecret|SecretName|passwordSecret)\s*:",
    re.I,
)
DOC_SEPARATOR = re.compile(r"^---\s*$")
TOP_LEVEL_KEY = re.compile(r"^(\w+):")
NESTED_KEY = re.compile(r"^\s+\S+\s*:")


def split_documents(text):
    """Yield one list of (line number, line) for each YAML document."""
    doc = []
    for number, line in enumerate(text.splitlines(), 1):
        if DOC_SEPARATOR.match(line):
            yield doc
            doc = []
        else:
            doc.append((number, line))
    yield doc


def check_secret(path, doc):
    findings = []
    section = None
    has_data = False
    has_sops = any(re.match(r"^sops:\s*$", line) for _, line in doc)
    for number, line in doc:
        top = TOP_LEVEL_KEY.match(line)
        if top:
            section = top.group(1)
            continue
        if line.lstrip().startswith("#"):
            continue
        if section in ("data", "stringData") and NESTED_KEY.match(line):
            has_data = True
            value = line.split(":", 1)[1].strip()
            if value and not value.startswith("ENC["):
                findings.append((path, number, "Secret value is not SOPS-encrypted"))
    if has_data and not has_sops:
        first_line = doc[0][0] if doc else 1
        findings.append((path, first_line, "Secret document has data and no sops: block"))
    return findings


def check_manifest(path, doc):
    findings = []
    for number, line in doc:
        if line.lstrip().startswith("#") or REFERENCE_KEY.search(line):
            continue
        match = SENSITIVE_KEY.match(line)
        if match and not SAFE_VALUE.match(match.group(2).strip()):
            findings.append(
                (path, number, f"literal value for `{match.group(1)}` "
                               "(use existingSecret or a SOPS secret)")
            )
    return findings


def main():
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    os.chdir(top)
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "*.yaml", "*.yml"],
        check=True, capture_output=True,
    ).stdout.decode().split("\0")

    findings = []
    for path in filter(None, tracked):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        for doc in split_documents(text):
            is_secret = any(re.match(r"^kind:\s*Secret\s*$", line) for _, line in doc)
            check = check_secret if is_secret else check_manifest
            findings.extend(check(path, doc))

    if not findings:
        print("plaintext-secret check: OK")
        return 0

    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    print("plaintext-secret check: possible plaintext secrets:", file=sys.stderr)
    for path, number, message in findings:
        print(f"  {path}:{number}: {message}", file=sys.stderr)
        if in_actions:
            print(f"::error file={path},line={number}::{message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
