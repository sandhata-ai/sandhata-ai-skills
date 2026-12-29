"""Tests for the sandhata-docker-build image gate, with a fake docker on PATH."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-docker-build/assets/scan-image.sh"

# Logs its arguments, then exits with the code set for whichever check is running.
FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *"--format cyclonedx"*) exit "${FAKE_SBOM:-0}" ;;
  *"--scanners secret"*) exit "${FAKE_SECRET:-0}" ;;
  *"--ignore-unfixed"*) exit "${FAKE_VULN:-0}" ;;
  *"--exit-on-eol"*) exit "${FAKE_EOL:-0}" ;;
  *) exit "${FAKE_REPORT:-0}" ;;
esac
"""


class ScanImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        docker = self.dir / "bin/docker"
        docker.parent.mkdir()
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        (self.dir / "image.tar").write_text("x")

    def scan(self, *args, **env):
        base = {k: v for k, v in os.environ.items() if not k.startswith("SCAN_")}
        path = f"{self.dir / 'bin'}{os.pathsep}{base['PATH']}"
        return subprocess.run(
            ["bash", str(SCRIPT), *(args or ("image.tar",))],
            cwd=self.dir,
            env={**base, "PATH": path, "FAKE_LOG": str(self.dir / "log"), **env},
            capture_output=True,
            text=True,
        )

    def calls(self):
        return (self.dir / "log").read_text().splitlines()

    def test_clean_image_passes_and_writes_reports(self):
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("PASS"), 3)
        for name in ("vulnerabilities.txt", "sbom.cdx.json"):
            self.assertTrue((self.dir / "scan-results" / name).exists())

    def test_each_finding_fails_and_the_other_checks_still_run(self):
        for check in ("FAKE_SECRET", "FAKE_VULN", "FAKE_EOL"):
            with self.subTest(check):
                result = self.scan(**{check: "10"})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout.count("FAIL"), 1)
                self.assertEqual(result.stdout.count("PASS"), 2)

    def test_a_scanner_error_is_never_a_pass(self):
        checks = ("FAKE_REPORT", "FAKE_SBOM", "FAKE_SECRET", "FAKE_VULN", "FAKE_EOL")
        for check in checks:
            with self.subTest(check):
                self.assertEqual(self.scan(**{check: "1"}).returncode, 2)

    def test_bad_arguments_exit_2(self):
        self.assertEqual(self.scan("").returncode, 2)
        self.assertEqual(self.scan("missing.tar").returncode, 2)
        self.assertEqual(self.scan(SCAN_IGNOREFILE="missing.yaml").returncode, 2)
        (self.dir / "taken").write_text("x")
        self.assertEqual(self.scan("image.tar", "taken").returncode, 2)

    def test_exceptions_apply_only_to_the_vulnerability_gate(self):
        (self.dir / ".trivyignore.yaml").write_text("vulnerabilities: []\n")
        self.scan()
        using = [c for c in self.calls() if "--ignorefile" in c]
        self.assertEqual(len(using), 1)
        self.assertIn("--ignore-unfixed", using[0])

    def test_exceptions_need_a_reason_and_an_expiry(self):
        reason, expiry = 'statement: "why"', "expired_at: 2027-01-28"
        good = f"  - id: CVE-1\n    {reason}\n    {expiry}\n"
        cases = {
            good: 0,
            f'{good}    purls: ["pkg:deb/debian/x"]\n': 0,
            f"  - {{id: CVE-1, {reason}, {expiry}}}\n": 2,
            "  - 'id': CVE-2\n" + good: 2,
            "  - id : CVE-2\n" + good: 2,
            f"  [{{id: CVE-2}}, {{id: CVE-1, {reason}, {expiry}}}]\n": 2,
            "  # - id: CVE-1\n": 0,
            "  - id: CVE-2\n" + good: 2,
            good + f"  - id: CVE-2\n    {reason}\n": 2,
            f"  - id: CVE-2\n    {expiry}\n": 2,
            f'  - id: CVE-2\n    statement: ""\n    {expiry}\n': 2,
            f"  - {expiry}\n    id: CVE-2\n" + good: 2,
        }
        for entries, expected in cases.items():
            with self.subTest(entries):
                text = f"vulnerabilities:\n{entries}"
                (self.dir / ".trivyignore.yaml").write_text(text)
                self.assertEqual(self.scan().returncode, expected)

    def test_private_tarball_is_made_readable_for_the_scanner(self):
        (self.dir / "image.tar").chmod(0o600)  # what "docker save" writes
        self.assertEqual(self.scan().returncode, 0)
        self.assertEqual((self.dir / "image.tar").stat().st_mode & 0o777, 0o644)

    def test_severity_must_include_critical(self):
        self.assertEqual(self.scan(SCAN_FAIL_SEVERITY="HIGH").returncode, 2)

    def test_severity_can_be_tightened(self):
        self.scan(SCAN_FAIL_SEVERITY="HIGH,CRITICAL")
        gate = next(c for c in self.calls() if "--ignore-unfixed" in c)
        self.assertIn("--severity HIGH,CRITICAL", gate)

    def test_scanner_is_pinned_and_gets_no_socket_or_environment(self):
        self.scan()
        for call in self.calls():
            self.assertRegex(call, r"aquasec/trivy@sha256:[0-9a-f]{64} ")
            self.assertIn("image.tar:/scan/image.tar:ro", call)
            self.assertNotIn("docker.sock", call)
            self.assertNotRegex(call, r"\s(-e|--env)\s")


if __name__ == "__main__":
    unittest.main()
