"""Tests for scripts/validate_skills.py. Run: python3 -m unittest discover tests -v"""

from __future__ import annotations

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
