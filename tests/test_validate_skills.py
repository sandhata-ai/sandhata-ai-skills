"""Tests for scripts/validate_skills.py. Run: python3 -m unittest discover tests -v"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

VALIDATOR = Path(__file__).resolve().parent.parent / "scripts" / "validate_skills.py"

GOOD = """---
name: sandhata-demo
description: >-
  Does a demo thing. Use when the user asks for a demo.
{extra}metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  adoption: optional
{tier}---

# Demo
"""


def validate(skill_md: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as d:
        skill = Path(d) / "sandhata-demo"
        skill.mkdir()
        (skill / "SKILL.md").write_text(skill_md)
        r = subprocess.run(
            [sys.executable, str(VALIDATOR), d], capture_output=True, text=True
        )
        return r.returncode, r.stdout


class AdoptionTests(unittest.TestCase):
    def test_missing_adoption_fails(self) -> None:
        skill = GOOD.format(extra="", tier="  model-tier: standard\n").replace(
            "  adoption: optional\n", ""
        )
        code, out = validate(skill)
        self.assertEqual(code, 1)
        self.assertIn("adoption", out)

    def test_unknown_adoption_fails(self) -> None:
        skill = GOOD.format(extra="", tier="  model-tier: standard\n").replace(
            "adoption: optional", "adoption: recommended"
        )
        code, out = validate(skill)
        self.assertEqual(code, 1)
        self.assertIn("adoption", out)

    def test_mandatory_passes_and_empty_fails(self) -> None:
        base = GOOD.format(extra="", tier="  model-tier: standard\n")
        code, out = validate(base.replace("adoption: optional", "adoption: mandatory"))
        self.assertEqual(code, 0, out)
        code, out = validate(base.replace("adoption: optional", "adoption:"))
        self.assertEqual(code, 1)


class InstallMandatoryTests(unittest.TestCase):
    def test_failing_python_stops_mandatory_install(self) -> None:
        root = VALIDATOR.parent.parent
        with tempfile.TemporaryDirectory() as d:
            stub = Path(d) / "python3"
            stub.write_text("#!/bin/sh\nexit 1\n")
            stub.chmod(0o755)
            env = {**os.environ, "HOME": d, "PATH": f"{d}:{os.environ['PATH']}"}
            r = subprocess.run(
                [
                    "/bin/bash",
                    str(root / "scripts" / "install.sh"),
                    "--tool",
                    "claude",
                    "--scope",
                    "user",
                    "--mandatory",
                    "--skill",
                    "sandhata-python",
                    "--no-agents",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Could not list the mandatory skills", r.stderr)

    def test_list_adoption_rejects_bad_arguments(self) -> None:
        for args in (
            ["--list-adoption"],
            ["--list-adoption", "bogus"],
            ["--list-adoption", "mandatory", "/nonexistent-dir"],
        ):
            r = subprocess.run(
                [sys.executable, str(VALIDATOR), *args], capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 2, args)

    def test_mandatory_selection_matches_frontmatter(self) -> None:
        root = VALIDATOR.parent.parent
        expected = set(
            subprocess.run(
                [sys.executable, str(VALIDATOR), "--list-adoption", "mandatory"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.split()
        )
        manual = {
            d.name
            for d in (root / "skills").iterdir()
            if "adoption: mandatory" in (d / "SKILL.md").read_text().split("---")[1]
        }
        self.assertEqual(expected, manual)
        self.assertNotIn("sandhata-python", expected)
        with tempfile.TemporaryDirectory() as home:
            r = subprocess.run(
                [
                    "/bin/bash",
                    str(root / "scripts" / "install.sh"),
                    "--tool",
                    "claude",
                    "--scope",
                    "user",
                    "--mandatory",
                    "--skill",
                    "sandhata-code-review",
                    "--no-agents",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                env={**os.environ, "HOME": home},
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            installed = [
                ln.split()[1]
                for ln in r.stdout.splitlines()
                if ln.startswith("  link ")
            ]
            self.assertEqual(sorted(installed), sorted(expected))


class ModelTierTests(unittest.TestCase):
    def test_valid_standard_skill_passes(self) -> None:
        code, out = validate(GOOD.format(extra="", tier="  model-tier: standard\n"))
        self.assertEqual(code, 0, out)

    def test_missing_model_tier_fails(self) -> None:
        code, out = validate(GOOD.format(extra="", tier=""))
        self.assertEqual(code, 1)
        self.assertIn("model-tier", out)

    def test_unknown_model_tier_fails(self) -> None:
        code, out = validate(GOOD.format(extra="", tier="  model-tier: turbo\n"))
        self.assertEqual(code, 1)
        self.assertIn("model-tier", out)

    def test_advanced_without_model_effort_or_section_fails(self) -> None:
        code, out = validate(GOOD.format(extra="", tier="  model-tier: advanced\n"))
        self.assertEqual(code, 1)
        self.assertIn("must set 'model'", out)
        self.assertIn("must set 'effort'", out)
        self.assertIn("'## Model' section", out)

    def test_advanced_with_model_effort_and_section_is_clean(self) -> None:
        skill = GOOD.format(
            extra="model: opus\neffort: high\n", tier="  model-tier: advanced\n"
        )
        code, out = validate(skill + "\n## Model\n\nUse an advanced model.\n")
        self.assertEqual(code, 0, out)
        self.assertNotIn("WARN", out)

    def test_advanced_with_light_model_or_low_effort_fails(self) -> None:
        skill = GOOD.format(
            extra="model: haiku\neffort: low\n", tier="  model-tier: advanced\n"
        )
        code, out = validate(skill + "\n## Model\n\nUse an advanced model.\n")
        self.assertEqual(code, 1)
        self.assertIn("must set 'model'", out)
        self.assertIn("high, xhigh or max", out)

    def test_advanced_with_full_opus_id_passes(self) -> None:
        skill = GOOD.format(
            extra="model: claude-opus-5-5\neffort: xhigh\n",
            tier="  model-tier: advanced\n",
        )
        code, out = validate(skill + "\n## Model\n\nUse an advanced model.\n")
        self.assertEqual(code, 0, out)

    def test_empty_effort_fails(self) -> None:
        code, out = validate(
            GOOD.format(extra="effort:\n", tier="  model-tier: standard\n")
        )
        self.assertEqual(code, 1)
        self.assertIn("effort", out)

    def test_empty_model_tier_fails_cleanly(self) -> None:
        code, out = validate(GOOD.format(extra="", tier="  model-tier:\n"))
        self.assertEqual(code, 1)
        self.assertIn("model-tier", out)

    def test_unknown_model_fails(self) -> None:
        code, out = validate(
            GOOD.format(extra="model: gpt-9\n", tier="  model-tier: standard\n")
        )
        self.assertEqual(code, 1)
        self.assertIn("model must be", out)

    def test_full_claude_model_id_passes(self) -> None:
        code, out = validate(
            GOOD.format(
                extra="model: claude-opus-5-5\n", tier="  model-tier: standard\n"
            )
        )
        self.assertEqual(code, 0, out)

    def test_invalid_effort_fails(self) -> None:
        code, out = validate(
            GOOD.format(extra="effort: extreme\n", tier="  model-tier: standard\n")
        )
        self.assertEqual(code, 1)
        self.assertIn("effort", out)


if __name__ == "__main__":
    unittest.main()
