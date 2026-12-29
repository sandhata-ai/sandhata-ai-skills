#!/usr/bin/env bash
# Scan an image tarball with Trivy and fail on the Sandhata image policy.
#
# Usage: scan-image.sh <image.tar> [results-dir]
#   SCAN_FAIL_SEVERITY  severities that fail the scan when a fix exists: a list, which must
#                       include CRITICAL (default CRITICAL, stricter: HIGH,CRITICAL)
#   SCAN_IGNOREFILE     exceptions file (default .trivyignore.yaml, used if it exists)
# Exit codes: 0 passed, 1 policy failed, 2 the scan itself didn't work.
set -uo pipefail

# aquasec/trivy:0.77.0. Pinned by digest because Trivy's tags have been hijacked before.
# Read the Trivy security advisories before changing this.
TRIVY_IMAGE="aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
FOUND=10 # Trivy's exit code for findings, so they can't be confused with a Trivy error (1)

die() { echo "scan-image: $*" >&2; exit 2; }

tarball="${1:-}"
results="${2:-scan-results}"
fail_severity="${SCAN_FAIL_SEVERITY:-CRITICAL}"
ignorefile="${SCAN_IGNOREFILE:-.trivyignore.yaml}"

[[ -n "$tarball" ]] || die "usage: scan-image.sh <image.tar> [results-dir]"
[[ -f "$tarball" ]] || die "no such file: $tarball"
[[ -z "${SCAN_IGNOREFILE:-}" || -f "$ignorefile" ]] || die "no such ignore file: $ignorefile"
[[ ",$fail_severity," == *,CRITICAL,* ]] || die "SCAN_FAIL_SEVERITY must include CRITICAL"
# The scanner has no capabilities, so it can only read a world-readable file, and
# "docker save" writes a private one.
chmod a+r "$tarball" || die "can't make $tarball readable for the scanner"
mkdir -p "$results" || die "can't create $results"

abspath() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }

mounts=(-v "$(abspath "$tarball"):/scan/image.tar:ro")
ignore=()
if [[ -f "$ignorefile" ]]; then
  # Every exception needs a reason and an end date. Only the layout shown in
  # trivyignore.yaml is accepted, so no other YAML spelling can slip past this check.
  # The reviewer checks the 30-day limit.
  awk '
    function check() { if (id != "" && !(reason && expiry)) { print "incomplete: " id; bad = 1 } }
    /^[ \t]*(#.*)?$/ { next }
    /^vulnerabilities:[ \t]*(\[\])?$/ { next }
    /^  - id: [A-Za-z0-9-]+$/ { check(); id = $3; reason = expiry = 0; next }
    /^    statement: "[^"]*[^" ][^"]*"$/ { reason = 1; next }
    /^    expired_at: 20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]$/ { expiry = 1; next }
    /^    (purls|paths): \[.*\]$/ { next }
    { print "not the documented layout: " $0; bad = 1 }
    END { check(); exit bad }
  ' "$ignorefile" >&2 || die "fix the exceptions above in $ignorefile"
  mounts+=(-v "$(abspath "$ignorefile"):/scan/trivyignore.yaml:ro")
  ignore=(--ignorefile /scan/trivyignore.yaml)
fi

# The scanner gets the tarball and a database cache. No Docker socket, no
# credentials, no environment. /tmp is a throwaway volume for unpacking layers.
trivy() {
  docker run --rm --cap-drop ALL --security-opt no-new-privileges --read-only \
    -v /tmp -v sandhata-trivy-cache:/root/.cache/trivy "${mounts[@]}" \
    "$TRIVY_IMAGE" image --input /scan/image.tar --quiet \
    --disable-telemetry --skip-version-check "$@"
}

failed=0
gate() { # gate <name> <trivy args...>
  local name="$1" code=0
  shift
  trivy "$@" || code=$?
  case "$code" in
    0) echo "PASS  $name" ;;
    "$FOUND") echo "FAIL  $name"; failed=1 ;;
    *) die "Trivy failed with exit code $code during: $name" ;;
  esac
}

# Reports first, so they exist even when a gate fails.
trivy --scanners vuln --severity HIGH,CRITICAL >"$results/vulnerabilities.txt" \
  || die "couldn't write the vulnerability report"
trivy --format cyclonedx >"$results/sbom.cdx.json" || die "couldn't write the SBOM"

# Secrets have their own check: --severity would hide the lower-severity ones.
gate "no secrets in the image" --scanners secret --exit-code "$FOUND"
# ${ignore[@]+...} keeps an empty array safe on bash 3.2 (macOS).
gate "no fixable $fail_severity vulnerabilities" --scanners vuln --ignore-unfixed \
  --severity "$fail_severity" --exit-code "$FOUND" ${ignore[@]+"${ignore[@]}"}
gate "OS is still supported" --scanners vuln --severity CRITICAL --exit-on-eol "$FOUND" \
  --format json --output /dev/null

echo "Reports: $results/vulnerabilities.txt, $results/sbom.cdx.json"
exit "$failed"
