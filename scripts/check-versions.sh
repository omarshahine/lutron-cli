#!/usr/bin/env bash
#
# Verify every version-carrying manifest agrees. Exits non-zero if any
# source disagrees, prints a table either way. Mirrors the CI check in
# .github/workflows/version-check.yml so drift is caught locally.

set -euo pipefail
cd "$(dirname "$0")/.."

# Validate before command substitution can strip trailing newlines.
extract_version() {
  python3 -c '
import json
import sys
try:
    import tomllib
except ModuleNotFoundError:
    sys.exit("error: check-versions.sh requires Python 3.11 or newer (tomllib).")

path = sys.argv[1]
try:
    with open(path, "rb") as source:
        data = tomllib.load(source) if path.endswith(".toml") else json.load(source)
    if path.endswith(".toml"):
        value = data["project"]["version"]
    elif path == "marketplace.json":
        value = data["plugins"][0]["version"]
    else:
        value = data["version"]
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError("expected exactly one non-empty version string")
except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
    sys.exit(f"error: {path}: {exc}")
print(value)
' "$1"
}

v_pyproject=$(extract_version pyproject.toml)
v_pkg=$(extract_version openclaw/package.json)
v_oc_plugin=$(extract_version openclaw/openclaw.plugin.json)
v_cc_plugin=$(extract_version .claude-plugin/plugin.json)
v_market=$(extract_version marketplace.json)

printf "%-36s %s\n" "File" "Version"
printf "%-36s %s\n" "----" "-------"
printf "%-36s %s\n" "pyproject.toml"                "$v_pyproject"
printf "%-36s %s\n" "openclaw/package.json"         "$v_pkg"
printf "%-36s %s\n" "openclaw/openclaw.plugin.json" "$v_oc_plugin"
printf "%-36s %s\n" ".claude-plugin/plugin.json"    "$v_cc_plugin"
printf "%-36s %s\n" "marketplace.json"              "$v_market"

uniq=$(printf '%s\n' "$v_pyproject" "$v_pkg" "$v_oc_plugin" "$v_cc_plugin" "$v_market" | sort -u | wc -l | tr -d ' ')

if [ "$uniq" != "1" ]; then
  echo
  echo "FAIL: version sources disagree." >&2
  exit 1
fi

echo
echo "OK: all version sources agree on $v_pkg"
