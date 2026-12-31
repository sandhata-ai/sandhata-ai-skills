"""Tests for the sandhata-code-review scripts. Run: python3 -m unittest discover tests -v

Fake secrets are assembled at runtime so this file never contains one itself.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sandhata-code-review" / "scripts"
HYGIENE = SCRIPTS / "check_pr_hygiene.py"
COVERAGE = SCRIPTS / "coverage_gate.py"

STRIPE = "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc"
GITHUB = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
PRIVATE_KEY = "-----BEGIN " + "RSA PRIVATE KEY-----"
DB_URL = "postgres://app:" + "S3cretPw0rd" + "@db:5432/app"


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


class GitRepo:
    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        for c in (
            ["init", "-q", "-b", "main"],
            ["config", "user.email", "t@example.com"],
            ["config", "user.name", "t"],
            ["config", "commit.gpgsign", "false"],
        ):
            run(["git", *c], self.path)
        self.write("README.md", "base\n")
        self.commit("base")
        run(["git", "checkout", "-q", "-b", "feature"], self.path)

    def write(self, rel: str, text: str) -> None:
        f = self.path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)

    def commit(self, msg: str) -> None:
        run(["git", "add", "-A"], self.path)
        run(
            ["git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", msg],
            self.path,
        )

    def hygiene(self, *args: str) -> tuple[int, list[dict]]:
        r = run([sys.executable, str(HYGIENE), *args, "--json"], self.path)
        return r.returncode, json.loads(r.stdout or "[]")

    def close(self) -> None:
        self.tmp.cleanup()


class HygieneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = GitRepo()

    def tearDown(self) -> None:
        self.repo.close()

    def test_clean_change_passes(self) -> None:
        self.repo.write("app.py", "import os\nKEY = os.environ['API_KEY']\n")
        self.repo.commit("clean")
        code, findings = self.repo.hygiene("--base", "main")
        self.assertEqual((code, findings), (0, []))

    def test_env_file_is_forbidden_but_example_is_allowed(self) -> None:
        self.repo.write(".env", "DEBUG=1\n")
        self.repo.write("apps/api/.env.production", "DEBUG=0\n")
        self.repo.write(".env.example", "API_KEY=changeme\n")
        self.repo.commit("env")
        code, findings = self.repo.hygiene("--base", "main")
        self.assertEqual(code, 1)
        self.assertEqual(
            sorted(
                f["path"] for f in findings if f["kind"] == "Forbidden file committed"
            ),
            [".env", "apps/api/.env.production"],
        )

    def test_key_files_are_forbidden(self) -> None:
        self.repo.write("deploy/server.pem", "x\n")
        self.repo.write("infra/terraform.tfstate", "{}\n")
        self.repo.commit("keys")
        _, findings = self.repo.hygiene("--base", "main")
        self.assertEqual(
            {f["path"] for f in findings},
            {"deploy/server.pem", "infra/terraform.tfstate"},
        )

    def test_provider_keys_are_flagged_with_line_and_masked(self) -> None:
        self.repo.write(
            "cfg.py",
            f"a = 1\nSTRIPE = '{STRIPE}'\ntoken = \"{GITHUB}\"\nk = '''{PRIVATE_KEY}'''\n",
        )
        self.repo.commit("secrets")
        code, findings = self.repo.hygiene("--base", "main")
        self.assertEqual(code, 1)
        self.assertEqual([f["line"] for f in findings], [2, 3, 4])
        self.assertNotIn(STRIPE, json.dumps(findings))

    def test_generic_credential_assignment(self) -> None:
        self.repo.write(
            "settings.py",
            "DB_PASS"
            + 'WORD = "Xk92mPq7Lz4vTr8w"\nAPI_KEY = "your_api_key_here_123"\n',
        )
        self.repo.commit("assign")
        _, findings = self.repo.hygiene("--base", "main")
        self.assertEqual([f["line"] for f in findings], [1])

    def test_password_in_url(self) -> None:
        self.repo.write(
            "db.py",
            f"URL = '{DB_URL}'\nOK = 'postgres://app:${{DB_PASSWORD}}@db/app'\n",
        )
        self.repo.commit("url")
        _, findings = self.repo.hygiene("--base", "main")
        self.assertEqual([f["line"] for f in findings], [1])

    def test_documentation_placeholders_are_not_flagged(self) -> None:
        self.repo.write(
            "README.md",
            "\n".join(
                [
                    "- passwords inside URLs (`postgres://user:password@host`)",
                    "local: postgresql://app:app@localhost:5432/app",
                    "example key: " + "sk_" + "test_" + "x" * 24,
                    "example key: " + "cal_" + "live_" + "0" * 32,
                ]
            )
            + "\n",
        )
        self.repo.commit("docs")
        code, findings = self.repo.hygiene("--base", "main")
        self.assertEqual((code, findings), (0, []))

    def test_allow_marker_skips_line(self) -> None:
        self.repo.write(
            "fixture.py", f"K = '{STRIPE}'  # secret-scan: allow (documented fixture)\n"
        )
        self.repo.commit("allowed")
        code, _ = self.repo.hygiene("--base", "main")
        self.assertEqual(code, 0)

    def test_only_added_lines_are_scanned(self) -> None:
        run(["git", "checkout", "-q", "main"], self.repo.path)
        self.repo.write("old.py", f"K = '{STRIPE}'\n")
        self.repo.commit("pre-existing")
        run(["git", "checkout", "-q", "-b", "f2"], self.repo.path)
        self.repo.write("old.py", f"K = '{STRIPE}'\nX = 1\n")
        self.repo.commit("touch")
        code, findings = self.repo.hygiene("--base", "main")
        self.assertEqual((code, findings), (0, []))

    def test_a_file_in_another_encoding_is_scanned(self) -> None:
        text = f"name = 'café'\nkey = '{STRIPE}'\n"
        (self.repo.path / "latin.py").write_bytes(text.encode("latin-1"))
        run(["git", "add", "latin.py"], self.repo.path)
        code, findings = self.repo.hygiene("--staged")
        self.assertEqual((code, [f["line"] for f in findings]), (1, [2]))

    def test_an_unusual_line_break_does_not_hide_a_secret(self) -> None:
        for char in ("\f", "\r", "\x85", "\u2028"):
            text = f"x = 1{char}key = '{STRIPE}'\n"
            (self.repo.path / "app.py").write_bytes(text.encode())
            run(["git", "add", "app.py"], self.repo.path)
            code, findings = self.repo.hygiene("--staged")
            self.assertEqual((code, len(findings)), (1, 1), repr(char))

    def test_special_characters_in_a_path(self) -> None:
        self.repo.write("caf\u00e9/.env", "A=1\n")
        self.repo.write('caf\u00e9/a "b".py', f"key = '{STRIPE}'\n")
        run(["git", "add", "-A"], self.repo.path)
        found = {"caf\u00e9/.env", 'caf\u00e9/a "b".py'}
        for mode in ("--staged", "--all"):
            _, findings = self.repo.hygiene(mode)
            self.assertEqual({f["path"] for f in findings}, found, mode)

    def test_staged_mode(self) -> None:
        self.repo.write(".env.local", "A=1\n")
        run(["git", "add", ".env.local"], self.repo.path)
        code, findings = self.repo.hygiene("--staged")
        self.assertEqual(code, 1)
        self.assertEqual(findings[0]["path"], ".env.local")


class CoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = GitRepo()

    def tearDown(self) -> None:
        self.repo.close()

    def gate(self, *args: str) -> tuple[int, dict]:
        r = run([sys.executable, str(COVERAGE), *args, "--json"], self.repo.path)
        return r.returncode, json.loads(r.stdout)

    def coverage_json(
        self, files: dict[str, tuple[list[int], list[int]]], total: float
    ) -> None:
        data = {
            "files": {
                p: {"executed_lines": e, "missing_lines": m}
                for p, (e, m) in files.items()
            },
            "totals": {"percent_covered": total},
        }
        (self.repo.path / "coverage.json").write_text(json.dumps(data))

    def test_total_only_full_coverage_passes(self) -> None:
        self.coverage_json({"pkg/a.py": ([1, 2, 3], [])}, 100.0)
        code, out = self.gate("--report", "coverage.json")
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

    def test_total_below_100_fails(self) -> None:
        self.coverage_json({"pkg/a.py": ([1, 2], [3])}, 66.67)
        code, out = self.gate("--report", "coverage.json")
        self.assertEqual(code, 1)
        self.assertEqual(out["total_percent"], 66.67)

    def test_uncovered_changed_lines_reported_as_ranges(self) -> None:
        self.repo.write("pkg/a.py", "".join(f"x{i} = {i}\n" for i in range(1, 9)))
        self.repo.commit("code")
        self.coverage_json({"pkg/a.py": ([1, 2, 3, 6, 8], [4, 5, 7])}, 62.5)
        code, out = self.gate("--report", "coverage.json", "--base", "main")
        self.assertEqual(code, 1)
        self.assertEqual(
            out["uncovered"],
            [
                {"path": "pkg/a.py", "start_line": 4, "line": 5},
                {"path": "pkg/a.py", "start_line": 7, "line": 7},
            ],
        )
        self.assertEqual(out["changed_percent"], 62.5)

    def test_lcov_with_path_prefix(self) -> None:
        self.repo.write("apps/ui/src/b.ts", "a\nb\nc\n")
        self.repo.commit("ts")
        (self.repo.path / "lcov.info").write_text(
            "SF:src/b.ts\nDA:1,3\nDA:2,0\nDA:3,1\nend_of_record\n"
        )
        code, out = self.gate(
            "--report", "lcov.info", "--base", "main", "--path-prefix", "apps/ui"
        )
        self.assertEqual(code, 1)
        self.assertEqual(
            out["uncovered"], [{"path": "apps/ui/src/b.ts", "start_line": 2, "line": 2}]
        )

    def test_unmeasured_source_file_fails_but_tests_do_not(self) -> None:
        self.repo.write("pkg/new.py", "y = 1\n")
        self.repo.write("tests/test_new.py", "def test_x():\n    pass\n")
        self.repo.commit("new")
        self.coverage_json({"pkg/a.py": ([1], [])}, 100.0)
        code, out = self.gate("--report", "coverage.json", "--base", "main")
        self.assertEqual(code, 1)
        self.assertEqual(out["unmeasured"], ["pkg/new.py"])

    def test_missing_report_is_usage_error(self) -> None:
        r = run(
            [sys.executable, str(COVERAGE), "--report", "nope.json"], self.repo.path
        )
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
