"""Tests for the sandhata-ci-efficiency change detection, in a throwaway git repo."""

import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-ci-efficiency/assets/changed-areas.sh"
WORKFLOW = SCRIPT.with_name("ci.yml")
ALL = {"python": "true", "frontend": "true"}
NONE = {"python": "false", "frontend": "false"}
PYTHON = {"python": "true", "frontend": "false"}
FRONTEND = {"python": "false", "frontend": "true"}


class ChangedAreasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.git("init", "-q")
        self.commit("web/page.ts")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        options = [*identity, "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *options, *args], cwd=self.dir, check=True)

    def commit(self, *files):
        for name in files:
            path = self.dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def areas(self, *args):
        result = subprocess.run(
            ["bash", str(SCRIPT), *(args or ("HEAD^1", "HEAD"))],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=True,
        )
        return dict(line.split("=") for line in result.stdout.splitlines())

    def test_each_file_selects_its_area(self):
        cases = {
            "app/main.py": PYTHON,
            "requirements-dev.txt": PYTHON,
            "app/prompts/system.md": PYTHON,
            "web/index.ts": FRONTEND,
            "docs/guide.md": NONE,
            "README.md": NONE,
            "Dockerfile": NONE,
        }
        for name, expected in cases.items():
            with self.subTest(name):
                self.commit(name)
                self.assertEqual(self.areas(), expected)

    def test_unknown_file_runs_everything(self):
        self.commit("docs/a.md", "infra/main.tf")
        self.assertEqual(self.areas(), ALL)

    def test_markdown_outside_docs_runs_everything(self):
        self.commit("services/agent/system-prompt.md")
        self.assertEqual(self.areas(), ALL)

    def test_workflow_change_runs_everything(self):
        self.commit(".github/workflows/ci.yml")
        self.assertEqual(self.areas(), ALL)

    def test_unusual_file_name_runs_everything(self):
        self.commit("app/caf\u00e9.py")
        self.assertEqual(self.areas(), ALL)

    def test_moving_a_file_counts_for_both_areas(self):
        (self.dir / "app").mkdir()
        self.git("mv", "web/page.ts", "app/page.ts")
        self.commit()
        self.assertEqual(self.areas(), ALL)

    def test_no_changes_runs_nothing(self):
        self.commit()
        self.assertEqual(self.areas(), NONE)

    def test_all_flag_and_bad_comparisons_run_everything(self):
        for args in (["--all"], ["no-such-ref", "HEAD"], ["", ""]):
            with self.subTest(args):
                self.assertEqual(self.areas(*args), ALL)

    def workflow_step(self, event):
        """Run the "Find what changed" step of ci.yml the way GitHub does."""
        step = WORKFLOW.read_text().split("- name: Find what changed", 1)[1]
        body = step.split("run: |\n", 1)[1].split("\n\n", 1)[0]
        output = self.dir / "output"
        output.write_text("")
        result = subprocess.run(
            ["bash", "-eo", "pipefail", "-c", textwrap.dedent(body)],
            cwd=self.dir,
            env={**os.environ, "EVENT": event, "GITHUB_OUTPUT": str(output)},
            capture_output=True,
            text=True,
        )
        lines = output.read_text().splitlines()
        return result.returncode, dict(line.split("=") for line in lines)

    def test_workflow_step_reports_areas_or_fails(self):
        self.assertNotEqual(self.workflow_step("push")[0], 0, "script missing")
        script = self.dir / "scripts/changed-areas.sh"
        script.parent.mkdir()
        script.write_text(SCRIPT.read_text())
        self.commit("web/index.ts")
        self.commit("app/main.py")
        self.assertEqual(self.workflow_step("pull_request"), (0, PYTHON))
        for event in ("push", "merge_group", "schedule"):
            self.assertEqual(self.workflow_step(event), (0, ALL))
        for broken in ("case x in", "exit 0", "echo python=true"):
            with self.subTest(broken):
                script.write_text(broken)
                code, areas = self.workflow_step("push")
                self.assertNotEqual(code, 0)
                self.assertEqual(areas, {})


if __name__ == "__main__":
    unittest.main()
