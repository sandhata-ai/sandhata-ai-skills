"""Tests for the sandhata-code-review scripts. Run: python3 -m unittest discover tests -v

Fake secrets are assembled at runtime so this file never contains one itself.
"""

from __future__ import annotations

import errno
import json
import os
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
            # Windows: also allow names in the index that can't be on disk there.
            ["config", "core.protectNTFS", "false"],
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

    def test_files_without_a_visible_diff_are_scanned(self) -> None:
        self.repo.write(".gitattributes", "*.lock -diff\n*.txt diff=short\n")
        run(["git", "config", "diff.short.textconv", "head -c 1"], self.repo.path)
        for name in ("a.lock", "a.txt"):
            self.repo.write(name, f"x\nkey = '{STRIPE}'\n")
        run(["git", "add", "-A"], self.repo.path)
        _, findings = self.repo.hygiene("--staged")
        found = sorted((f["path"], f["line"]) for f in findings)
        self.assertEqual(found, [("a.lock", 2), ("a.txt", 2)])

    def test_large_binary_files_do_not_stop_the_scan(self) -> None:
        self.repo.write(".gitattributes", "*.lock -diff\n")
        for name in ("a[1].lock", "z.py"):
            self.repo.write(name, f"key = '{STRIPE}'\n")
        (self.repo.path / "big.bin").write_bytes(b"\0\n" * 10_000_001)
        run(["git", "add", "-A"], self.repo.path)
        self.stage(b"*.lock", f"key = '{STRIPE}'\n".encode())
        done = run([sys.executable, str(HYGIENE), "--staged", "--json"], self.repo.path)
        paths = sorted(f["path"] for f in json.loads(done.stdout))
        self.assertEqual(paths, ["*.lock", "a[1].lock", "z.py"])
        self.assertIn(
            "(limits: 20 MB of new and 60 MB of old content, 10 seconds): big.bin",
            done.stderr,
        )
        self.assertEqual(done.stderr.count("warning:"), 1)

    def git_calls(self) -> int:
        """Scan the staged files, find the key in z.py, and count the git processes."""
        trace = self.repo.path / ".git" / "trace"
        env = {**os.environ, "GIT_TRACE2_EVENT": str(trace)}
        done = subprocess.run(
            [sys.executable, str(HYGIENE), "--staged", "--json"],
            cwd=self.repo.path,
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual([f["path"] for f in json.loads(done.stdout)], ["z.py"])
        calls = trace.read_text().count('"event":"start"')
        trace.unlink()
        return calls

    def test_many_binary_files_take_few_git_calls(self) -> None:
        self.repo.write("z.py", f"key = '{STRIPE}'\n")
        (self.repo.path / "0.png").write_bytes(b"\0\n")
        run(["git", "add", "-A"], self.repo.path)
        few = self.git_calls()
        for i in range(1, 400):
            (self.repo.path / f"{i}.png").write_bytes(b"\0%d\n" % i)
        run(["git", "add", "-A"], self.repo.path)
        self.assertEqual(self.git_calls(), few + 1)  # a second batch of 200

    def scan_with_clock(self, step: float) -> subprocess.CompletedProcess[str]:
        """Scan the staged files with a clock that moves on by `step` at each look."""
        code = "import itertools, runpy, sys, time; "
        code += f"t = itertools.count(0, {step}); time.monotonic = lambda: next(t); "
        code += "sys.argv = sys.argv[1:]; "
        code += "runpy.run_path(sys.argv[0], run_name='__main__')"
        return run(
            [sys.executable, "-c", code, str(HYGIENE), "--staged"], self.repo.path
        )

    def test_hidden_files_have_a_time_limit(self) -> None:
        self.repo.write("z.py", f"key = '{STRIPE}'\n")
        (self.repo.path / "a.png").write_bytes(b"\0\n")
        run(["git", "add", "-A"], self.repo.path)
        done = self.scan_with_clock(99)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("z.py:1", done.stdout)
        self.assertIn("seconds): a.png\n", done.stderr)

    def test_the_time_limit_applies_inside_a_file(self) -> None:
        key = f"key = '{STRIPE}'\n".encode()
        self.repo.write("z.py", key.decode())
        (self.repo.path / "a.png").write_bytes(b"\0\n" + key)
        (self.repo.path / "b.png").write_bytes(b"\0\n" * 50 + key)
        (self.repo.path / "c.png").write_bytes(b"\0\n" * 90)
        run(["git", "add", "-A"], self.repo.path)
        done = self.scan_with_clock(0.5)
        found = [line.split(" ")[0] for line in done.stdout.splitlines()]
        self.assertEqual(found, ["z.py:1", "a.png:2"])
        self.assertIn("seconds): b.png, c.png\n", done.stderr)

    def test_the_warning_names_only_what_is_left(self) -> None:
        names = (b'a "b".png', b"a\tb.png", "caf\u00e9 x.png".encode())
        for name in names:
            self.stage(name, b"\0\n")
        (self.repo.path / "d.png").write_bytes(b"\0\nx")
        run(["git", "add", "d.png"], self.repo.path)
        run(["git", "commit", "-q", "-m", "old"], self.repo.path)
        for name in names:
            self.stage(name, b"\0\n\0\n")
        (self.repo.path / "d.png").write_bytes(b"\0\n")  # it only loses a line
        (self.repo.path / "e.png").write_bytes(b"\0\n" * 90)
        run(["git", "add", "d.png", "e.png"], self.repo.path)
        done = self.scan_with_clock(0.5)
        self.assertIn("10 seconds): e.png\n", done.stderr)

    def test_the_old_version_counts_for_the_limits(self) -> None:
        key = f"key = '{STRIPE}'\n".encode()
        self.repo.write(".gitattributes", "*.bin -diff\n")
        (self.repo.path / "huge.bin").write_bytes(b"x" * 60_000_001)
        (self.repo.path / "long.bin").write_bytes(b"\n" * 90)
        self.repo.commit("old")
        for name in ("huge.bin", "small.bin"):
            (self.repo.path / name).write_bytes(key)
        run(["git", "add", "huge.bin", "small.bin"], self.repo.path)
        done = run([sys.executable, str(HYGIENE), "--staged"], self.repo.path)
        self.assertIn("small.bin:1", done.stdout)
        self.assertIn("10 seconds): huge.bin\n", done.stderr)
        # The clock also runs while removed lines are skipped.
        run(["git", "reset", "-q", "--hard"], self.repo.path)
        (self.repo.path / "long.bin").write_bytes(key)
        run(["git", "add", "long.bin"], self.repo.path)
        self.assertIn("10 seconds): long.bin\n", self.scan_with_clock(0.5).stderr)

    def test_a_scan_from_a_subfolder_covers_everything(self) -> None:
        self.repo.write(".gitattributes", "*.lock -diff\n")
        self.repo.write("s/a.lock", f"key = '{STRIPE}'\n")
        run(["git", "add", "-A"], self.repo.path)
        for mode in ("--staged", "--all"):
            done = run([sys.executable, str(HYGIENE), mode], self.repo.path / "s")
            self.assertIn("s/a.lock:1", done.stdout, mode)

    def test_a_link_that_becomes_a_file_is_scanned(self) -> None:
        self.stage(b"l.py", b"README.md", mode=b"120000")
        run(["git", "commit", "-q", "-m", "link"], self.repo.path)
        self.stage(b"l.py", f"key = '{STRIPE}'\n".encode())
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual([f["path"] for f in findings], ["l.py"])

    def test_a_hidden_link_that_becomes_a_file_with_the_same_content(self) -> None:
        self.repo.write(".gitattributes", "*.bin -diff\n")
        run(["git", "add", "-A"], self.repo.path)
        self.stage(b"a.bin", STRIPE.encode(), mode=b"120000")
        run(["git", "commit", "-q", "-m", "link"], self.repo.path)
        self.stage(b"a.bin", STRIPE.encode())
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual([f["path"] for f in findings], ["a.bin"])

    def test_an_empty_context_line_counts(self) -> None:
        self.repo.write("a.py", "a\n\nb\n")
        self.repo.commit("old")
        run(["git", "config", "diff.interHunkContext", "5"], self.repo.path)
        run(["git", "config", "diff.suppressBlankEmpty", "true"], self.repo.path)
        self.repo.write("a.py", "c\n\nd\n")
        self.repo.write("b.py", f"key = '{STRIPE}'\n")
        run(["git", "add", "-A"], self.repo.path)
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual([(f["path"], f["line"]) for f in findings], [("b.py", 1)])

    def test_a_line_that_looks_like_a_header_is_a_line(self) -> None:
        self.repo.write("a.sql", "-- old\nx\ny\nz\n")
        self.repo.commit("old")
        run(["git", "config", "diff.interHunkContext", "5"], self.repo.path)
        text = f"++ /dev/null\nx\ny\nz\n@@ -1 +90 @@\nkey = '{STRIPE}'"
        self.repo.write("a.sql", text)
        run(["git", "add", "-A"], self.repo.path)
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual([(f["path"], f["line"]) for f in findings], [("a.sql", 6)])

    def test_special_characters_in_a_path(self) -> None:
        self.repo.write("caf\u00e9/.env", "A=1\n")
        run(["git", "add", "-A"], self.repo.path)
        quoted, key = 'caf\u00e9/a "b".py', f"key = '{STRIPE}'\n"
        self.stage(quoted.encode(), key.encode())
        found = {"caf\u00e9/.env", quoted}
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual({f["path"] for f in findings}, found)
        if os.name == "nt":
            found.remove(quoted)  # it can't be on disk there
        else:
            self.repo.write(quoted, key)
        _, findings = self.repo.hygiene("--all")
        self.assertEqual({f["path"] for f in findings}, found)

    def stage(self, name: bytes, content: bytes, mode: bytes = b"100644") -> None:
        """Put a file in the index only: not every system can have every name on disk."""
        git = ["git", "-C", str(self.repo.path)]
        done = subprocess.run(
            [*git, "hash-object", "-w", "--stdin"],
            input=content,
            capture_output=True,
            check=True,
        )
        entry = mode + b" " + done.stdout.strip() + b"\t" + name + b"\0"
        subprocess.run(
            [*git, "update-index", "-z", "--index-info"], input=entry, check=True
        )

    def test_names_that_are_not_utf8(self) -> None:
        key = f"key = '{STRIPE}'\n".encode()
        self.stage(b"caf\xe9.bin", b"\0\n" + key)
        self.stage(b"caf\xe8.txt", key)
        self.stage(b"\xff/.env", b"A=1\n")
        self.stage("cafe\u0301.bin".encode(), b"\0\n" + key)  # e + accent
        done = run([sys.executable, str(HYGIENE), "--staged", "--json"], self.repo.path)
        found = {f["path"] for f in json.loads(done.stdout)}
        expected = {"caf\\xe9.bin", "caf\\xe8.txt", "\\xff/.env", "cafe\u0301.bin"}
        if os.name == "nt":  # git can't be given this name there
            expected.remove("caf\\xe9.bin")
            self.assertIn("find the name on this system): caf\\xe9.bin\n", done.stderr)
        else:
            self.assertEqual(done.stderr, "")
        self.assertEqual(found, expected)

    def test_all_mode_with_a_name_that_is_not_utf8(self) -> None:
        key = f"key = '{STRIPE}'\n".encode()
        self.stage(b"caf\xe9.txt", key)
        self.repo.write("z.py", key.decode())
        run(["git", "add", "z.py"], self.repo.path)
        expected = {"z.py"}
        try:
            (self.repo.path / os.fsdecode(b"caf\xe9.txt")).write_bytes(key)
            expected.add("caf\\xe9.txt")
        except (OSError, UnicodeError):
            pass  # a Mac and Windows can't have this name on disk
        _, findings = self.repo.hygiene("--all")
        self.assertEqual({f["path"] for f in findings}, expected)

    def test_all_mode_skips_only_a_name_that_the_system_cannot_have(self) -> None:
        code = """if True:
            import io, runpy, sys
            lines = runpy.run_path(sys.argv[1])["_all_lines"]
            def fake(name, **_options):
                if name in (b"ok", "ok"):
                    return io.StringIO("x")
                raise OSError(int(name), "no")
            lines.__globals__["open"] = fake
            print(list(lines(sys.argv[2:])))"""
        cmd = [sys.executable, "-c", code, str(HYGIENE)]
        done = run([*cmd, str(errno.EILSEQ), str(errno.EINVAL), "ok"], self.repo.path)
        self.assertEqual(done.stdout.strip(), "[('ok', 1, 'x')]", done.stderr)
        done = run([*cmd, str(errno.EACCES), "ok"], self.repo.path)
        self.assertEqual(done.returncode, 1)
        self.assertIn("PermissionError", done.stderr)

    def test_an_allowed_env_file_in_a_folder_that_is_not_utf8(self) -> None:
        self.stage(b".sandhata/allowed-env-files", b"\xff/.env\n")
        run(["git", "commit", "-q", "-m", "allow"], self.repo.path)
        self.stage(b"\xff/.env", b"A=1\n")
        self.stage(b"\xfe/.env", b"A=1\n")
        _, findings = self.repo.hygiene("--staged")
        self.assertEqual([f["path"] for f in findings], ["\\xfe/.env"])

    def test_a_git_error_stops_the_scan(self) -> None:
        done = run([sys.executable, str(HYGIENE), "--base", "nowhere"], self.repo.path)
        self.assertEqual(done.returncode, 2)
        self.assertIn("nowhere...HEAD", done.stderr)
        self.assertIn("failed: fatal:", done.stderr)

    def test_a_file_that_git_does_not_find_is_named(self) -> None:
        code = "import runpy, sys; "
        code += "m = runpy.run_path(sys.argv[1])['hidden_lines']; "
        code += "m.__globals__['_diff'] = lambda *a, **k: ''; "
        code += "print(list(m(['--cached'])))"
        self.repo.write(".gitattributes", "*.png -diff\n")
        self.stage(b"a.png", b"\0\n")
        self.stage(b"empty.png", b"")
        done = run([sys.executable, "-c", code, str(HYGIENE)], self.repo.path)
        self.assertEqual(done.stdout.strip(), "[]")
        self.assertEqual(
            done.stderr.strip(),
            "warning: not fully scanned for secrets "
            "(git can't find the name on this system): a.png",
        )

    def test_hidden_files_without_new_content_give_no_warning(self) -> None:
        self.repo.write(".gitattributes", "*.bin -diff\n")
        for name in ("empty.bin", "mode.bin", "old.bin"):
            (self.repo.path / name).write_bytes(b"\0\n" * 99)
        self.repo.commit("old")
        (self.repo.path / "new-empty.bin").write_bytes(b"")
        for name, value in (("renames", "copies"), ("noprefix", "true")):
            run(["git", "config", f"diff.{name}", value], self.repo.path)
        (self.repo.path / "empty.bin").write_bytes(b"")
        (self.repo.path / "old.bin").rename(self.repo.path / "new.bin")
        run(["git", "add", "-A"], self.repo.path)
        run(["git", "update-index", "--chmod=+x", "mode.bin"], self.repo.path)
        done = run([sys.executable, str(HYGIENE), "--staged", "--json"], self.repo.path)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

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
