"""Tests for hooks/sandhata_usage.py and the usage subcommands of hooks/sandhata_hooks.py.

Run: python3 -m unittest discover tests -v
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "sandhata_hooks.py"
sys.path.insert(0, str(ROOT / "hooks"))
import sandhata_usage  # noqa: E402

SONNET = "claude-sonnet-5-5"
SECRET = "hunter2"  # stands for anything a person typed or a model answered


def tokens(new: int = 0, cached: int = 0, written: int = 0, **more: object) -> dict:
    return {
        "input_tokens": new,
        "cache_read_input_tokens": cached,
        "output_tokens": written,
        "speed": "standard",
        **more,
    }


def answer(
    key: str, usage: dict, model: str = SONNET, at: int = 1, part: dict | None = None
) -> dict:
    return {
        "type": "assistant",
        "timestamp": f"2026-12-31T10:00:{at:02}.000Z",
        "message": {
            "id": key,
            "model": model,
            "usage": usage,
            "content": [part or {"type": "text", "text": SECRET}],
        },
    }


def prompt(key: str, at: int = 0) -> dict:
    return {
        "type": "user",
        "promptId": key,
        "timestamp": f"2026-12-31T10:00:{at:02}.000Z",
        "message": {"content": SECRET},
    }


def compaction(key: str, usage: dict, model: str = SONNET) -> list[dict]:
    at = "2026-12-31T10:00:05.000Z"
    parts = (
        {"sent": {"model": model, "digest": SECRET}},
        {"came": {"requestId": key, "usage": usage}},
    )
    return [
        {
            "type": "attachment",
            "timestamp": at,
            "attachment": {"type": "model_call", "source": "compact", **part},
        }
        for part in parts
    ]


def skill(name: str) -> dict:
    return {"type": "tool_use", "name": "Skill", "input": {"skill": name}}


class UsageCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.transcript = self.dir / "abc-123.jsonl"
        self.out = self.dir / "out"

    def write(
        self, *rows: dict, agent: str | None = None, file: str | None = None
    ) -> None:
        path = self.transcript
        if agent or file:
            name = file or f"agent-{agent}.jsonl"
            path = self.dir / "abc-123" / "subagents" / name
            path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def stop(self, key: str = "p1") -> str | None:
        payload = {
            "session_id": "abc-123",
            "transcript_path": str(self.transcript),
            "prompt_id": key,
        }
        return sandhata_usage.record(payload, self.out)

    def log(self) -> list[dict]:
        path = self.out / "usage.jsonl"
        return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]


class CountingTests(UsageCase):
    def test_the_line_has_tokens_model_and_price(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(31_000, 255_000, 4_140)))
        self.assertEqual(
            self.stop(),
            "Tokens: 31k new, 255k cached, 4.1k written | Sonnet 5.5 | "
            "about $0.13 at list price",
        )

    def test_a_message_with_several_lines_counts_once(self) -> None:
        self.write(prompt("p1"), *[answer("m1", tokens(100, 0, 10))] * 3)
        self.stop()
        self.assertEqual(self.log()[0]["models"][SONNET]["new"], 100)

    def test_every_token_is_in_exactly_one_line(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        self.stop()
        self.assertIsNone(self.stop())  # nothing new, so no line
        # The same message once more, then a new turn
        self.write(answer("m1", tokens(100)), prompt("p2"), answer("m2", tokens(7)))
        self.stop("p2")
        self.assertEqual([r["models"][SONNET]["new"] for r in self.log()], [100, 7])

    def test_a_half_written_line_is_read_next_time(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        text = json.dumps(answer("m2", tokens(7))) + "\n"
        with self.transcript.open("a") as f:
            f.write(text[:50])
        self.stop()
        with self.transcript.open("a") as f:
            f.write(text[50:])
        self.stop()
        self.assertEqual([r["models"][SONNET]["new"] for r in self.log()], [100, 7])

    def test_the_first_line_leaves_out_older_turns(self) -> None:
        self.write(prompt("p0"), answer("m0", tokens(5000), at=1))
        self.write(answer("a0", tokens(9000), at=2), agent="old")
        self.write(prompt("p1", at=10), answer("m1", tokens(100), at=11))
        self.write(prompt("p1", at=12), answer("m2", tokens(1), at=13))
        self.stop()
        self.assertEqual(self.log()[0]["models"][SONNET]["new"], 101)
        self.assertEqual(self.log()[0]["agents"], 0)

    def test_subagents_are_counted_also_when_they_finish_later(self) -> None:
        haiku = "claude-haiku-5-5"
        self.write(prompt("p1"), answer("m1", tokens(100)))
        self.write(answer("a1", tokens(10), haiku), agent="one")
        self.write(answer("a2", tokens(20), haiku), agent="two")
        self.assertIn(
            "| Sonnet 5.5 (main) under $0.01, 99% | Haiku 5.5 (subagent) under $0.01, 1% |",
            self.stop(),
        )
        self.write(answer("a3", tokens(5), haiku, at=9), agent="two")
        self.assertIn("| Haiku 5.5 (subagent) | 1 subagent |", self.stop() or "")
        self.assertEqual(self.log()[0]["models"][haiku]["new"], 30)
        self.assertEqual(self.log()[1]["models"][haiku]["new"], 5)

    def test_messages_copied_into_a_fork_count_once(self) -> None:
        rows = [answer(f"m{i}", tokens(100)) for i in range(30)]
        self.write(prompt("p1"), *rows)
        self.write(*rows, answer("f1", tokens(5)), agent="same-turn")
        self.assertIn("3.0k new", self.stop() or "")
        self.write(*rows, answer("f2", tokens(7)), agent="later-turn")
        self.assertIn("7 new", self.stop() or "")

    def test_a_fork_of_turns_before_the_first_line_counts_nothing_old(self) -> None:
        old = answer("m0", tokens(5000), at=1)
        self.write(
            prompt("p0"), old, prompt("p1", at=10), answer("m1", tokens(1), at=11)
        )
        self.stop()
        self.write(old, answer("f1", tokens(5), at=12), agent="fork")
        self.assertIn("5 new", self.stop() or "")

    def test_the_complete_copy_of_a_message_counts(self) -> None:
        self.write(prompt("p1"), answer("m0", tokens(1)))
        self.write(answer("a1", tokens(10, 0, 3)), agent="a-fork-of-b")
        self.write(answer("a1", tokens(10, 0, 250)), agent="b")
        self.write(answer("a1", tokens(10, 0, 3)), agent="c-fork-of-b")
        self.stop()
        self.assertEqual(self.log()[0]["models"][SONNET]["written"], 250)
        self.assertEqual(self.log()[0]["agents"], 1)

    def test_an_odd_row_does_not_stop_the_counting(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        for odd in ("text", ["list"], 7, None):
            at = {"timestamp": "2026-12-31T10:00:02.000Z"}
            call = {"type": "model_call", "sent": odd, "came": odd}
            parts = {"type": "tool_use", "name": "Skill", "input": odd}
            self.write(
                {**at, "type": "assistant", "message": odd},
                {**at, "type": "assistant", "message": {"id": "x", "usage": odd}},
                answer("n", {"input_tokens": odd, "cache_creation": odd}),
                answer("o", {"cache_creation": {"ephemeral_1h_input_tokens": odd}}),
                {**at, "type": "user", "message": {"content": odd}},
                {**at, "type": "user", "message": {"content": [odd, parts]}},
                {**at, "type": "user", "invokedSkill": odd},
                {**at, "type": "attachment", "attachment": odd},
                {**at, "type": "attachment", "attachment": call},
            )
        self.assertIn("100 new", self.stop() or "")
        self.write(answer("m2", tokens(7), at=3))
        self.assertIn("7 new", self.stop() or "")

    def test_overlapping_compactions_of_one_agent_keep_their_model(self) -> None:
        self.write(prompt("p1"))
        one, two = compaction("a", tokens(1)), compaction("b", tokens(2))
        rows = [one[0], two[0], one[1], two[1]]
        self.write(*rows, file="model-calls/calls.jsonl.record")
        self.stop()
        models = self.log()[0]["models"]
        self.assertEqual({m: t["new"] for m, t in models.items()}, {SONNET: 3})
        self.assertIsNotNone(models[SONNET]["usd"])

    def test_two_compactions_at_once_keep_their_models(self) -> None:
        self.write(prompt("p1"))
        pairs = [
            [{**row, "agentId": agent} for row in compaction(agent, tokens(n), model)]
            for agent, n, model in (("a", 1, SONNET), ("b", 2, "claude-haiku-5-5"))
        ]
        rows = [pairs[0][0], pairs[1][0], pairs[0][1], pairs[1][1]]
        self.write(*rows, file="model-calls/calls.jsonl.record")
        self.stop()
        models = self.log()[0]["models"]
        self.assertEqual({m: t["new"] for m, t in models.items()}[SONNET], 1)
        self.assertEqual(models["claude-haiku-5-5"]["new"], 2)

    def test_compaction_counts_but_is_no_subagent(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        sent, came = compaction("r1", tokens(50))
        self.write(sent, file="model-calls/calls.jsonl.record")
        self.stop()
        self.write(came, file="model-calls/calls.jsonl.record")
        text = self.stop() or ""
        self.assertIn(
            "50 new, 0 cached, 0 written | Sonnet 5.5 (compaction) | under", text
        )
        self.assertNotIn(SECRET, (self.out / "usage.jsonl").read_text())

    def test_without_a_matching_prompt_the_last_one_starts_the_turn(self) -> None:
        self.write(prompt("p0"), answer("m0", tokens(5000), at=1))
        self.write(prompt("p1", at=10), answer("m1", tokens(100), at=11))
        self.assertIn("100 new", self.stop("unknown") or "")

    def test_without_any_prompt_only_later_use_counts(self) -> None:
        self.write(answer("m0", tokens(5000), part=skill("old")))
        self.assertIsNone(self.stop())
        self.write(answer("m1", tokens(7), at=2))
        self.assertIn("7 new", self.stop() or "")
        self.assertEqual(self.log()[0]["skills"], [])

    def test_a_shortened_transcript_does_not_count_again(self) -> None:
        self.write(prompt("p1"), *[answer(f"m{i}", tokens(1)) for i in range(50)])
        self.stop()
        lines = self.transcript.read_text().splitlines(keepends=True)
        self.transcript.write_text("".join(lines[:-1]))
        self.write(answer("m99", tokens(3)))
        self.assertIn("3 new", self.stop() or "")
        self.transcript.write_text("".join(lines[:9]))  # and shorter than before
        self.write(answer("m100", tokens(4)))
        self.assertIn("4 new", self.stop() or "")

    def test_a_second_run_at_the_same_moment_leaves_it_to_the_first(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        lock = self.out / "usage-state" / "abc-123.lock"
        lock.parent.mkdir(parents=True)
        lock.touch()
        self.assertIsNone(self.stop())
        os.utime(lock, (0, 0))  # left behind by a run that was killed
        self.assertIn("100 new", self.stop() or "")
        self.assertFalse(lock.exists())

    def test_a_replaced_transcript_is_read_again(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)), answer("m2", tokens(1)))
        self.stop()
        self.transcript.unlink()
        self.write(answer("m9", tokens(3)))
        self.stop()
        self.assertEqual(self.log()[1]["models"][SONNET]["new"], 3)

    def test_damaged_lines_and_the_tools_own_messages_are_skipped(self) -> None:
        self.transcript.write_text('not json\n[1]\n{"type": "assistant"}\n')
        self.write(prompt("p1"), answer("e", tokens(), model="<synthetic>"))
        self.assertIsNone(self.stop())

    def test_no_transcript_or_session_gives_no_line(self) -> None:
        self.assertIsNone(self.stop())
        self.write(answer("m1", tokens(1)))
        payload = {"session_id": "../..", "transcript_path": str(self.transcript)}
        self.assertIsNone(sandhata_usage.record(payload, self.out))

    def test_an_unreadable_subagent_file_is_skipped(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        (self.dir / "abc-123" / "subagents" / "x.jsonl").mkdir(parents=True)
        self.assertIn("100 new", self.stop() or "")

    def test_old_state_is_removed(self) -> None:
        old = self.out / "usage-state" / "old.json"
        old.parent.mkdir(parents=True)
        old.write_text("{}")
        os.utime(old, (0, 0))
        self.write(prompt("p1"), answer("m1", tokens(1)))
        self.stop()
        self.assertEqual([p.name for p in old.parent.iterdir()], ["abc-123.json"])


class PrivacyTests(UsageCase):
    def test_a_skill_that_the_user_types_is_logged_without_its_arguments(self) -> None:
        typed = {
            **prompt("p1"),
            "invokedSkill": {"name": "sandhata-skills:sandhata-go", "path": SECRET},
        }
        self.write(typed, answer("m1", tokens(1)))
        self.stop()
        self.assertEqual(self.log()[0]["skills"], ["sandhata-go"])
        self.assertNotIn(SECRET, (self.out / "usage.jsonl").read_text())

    def test_a_copied_skill_is_not_logged_again(self) -> None:
        typed = {**prompt("p1"), "invokedSkill": {"name": "typed"}}
        chosen = answer("m1", tokens(1), part=skill("chosen"))
        self.write(typed, chosen)
        self.stop()
        self.write(typed, chosen, answer("f1", tokens(5), at=9), agent="fork")
        self.stop()
        self.assertEqual([r["skills"] for r in self.log()], [["chosen", "typed"], []])

    def test_the_log_has_skills_but_nothing_that_was_said(self) -> None:
        part = skill("sandhata-skills:sandhata-python")
        command = {"type": "tool_use", "name": "Bash", "input": {"command": SECRET}}
        self.write(
            prompt("p1"),
            answer("m1", tokens(1), part=part),
            answer("m2", tokens(1), part=command),
        )
        self.stop()
        self.assertEqual(self.log()[0]["skills"], ["sandhata-python"])
        self.assertEqual(
            sorted(self.log()[0]),
            ["agents", "models", "roles", "session", "skills", "time"],
        )
        for path in self.out.rglob("*.json*"):
            self.assertNotIn(SECRET, path.read_text(encoding="utf-8"), path)


class PriceTests(unittest.TestCase):
    def price(self, model: str, **usage: object) -> float | None:
        return sandhata_usage._price(model, usage)

    def test_the_price_of_a_real_session(self) -> None:
        # Claude Code itself reported 0.0172228 and 0.0004647 for these two.
        main = self.price(
            SONNET,
            input_tokens=4,
            output_tokens=170,
            cache_read_input_tokens=8708,
            cache_creation_input_tokens=3661,
            cache_creation={"ephemeral_1h_input_tokens": 3661},
        )
        agent = self.price(
            "claude-haiku-5-5",
            input_tokens=2,
            output_tokens=3,
            cache_creation_input_tokens=3704,
        )
        self.assertAlmostEqual(main or 0, 0.0172228, places=7)
        self.assertAlmostEqual(agent or 0, 0.0004647, places=7)

    def test_what_changes_the_price(self) -> None:
        million = 1_000_000
        opus = "claude-opus-5-6"
        self.assertEqual(self.price(opus, output_tokens=million), 20)
        self.assertEqual(self.price(opus, output_tokens=million, speed="fast"), 40)
        us = self.price(opus, output_tokens=million, inference_geo="us")
        self.assertAlmostEqual(us or 0, 22)
        haiku = "claude-haiku-5-5"
        self.assertAlmostEqual(self.price(haiku, input_tokens=100_000) or 0, 0.01)
        self.assertAlmostEqual(self.price(haiku, input_tokens=200_000) or 0, 0.1)

    def test_no_price_when_it_is_not_known(self) -> None:
        self.assertIsNone(self.price("claude-next-9", output_tokens=1))
        self.assertIsNone(self.price(SONNET, output_tokens=1, speed="fast"))
        self.assertIsNone(self.price(SONNET, output_tokens=1, speed="other"))

    def test_a_date_or_context_suffix_is_the_same_model(self) -> None:
        for name in ("claude-haiku-4-5-20251001", "claude-haiku-4-5[1m]"):
            self.assertIn(sandhata_usage._model(name), sandhata_usage.PRICES)


class TextTests(UsageCase):
    def test_short_numbers(self) -> None:
        cases = {0: "0", 999: "999", 4140: "4.1k", 31_311: "31k", 999_600: "1.0M"}
        for n, text in cases.items():
            self.assertEqual(sandhata_usage._short(n), text)

    def test_a_tiny_or_unknown_price(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(10)))
        self.assertIn("under $0.01 at list price", self.stop() or "")
        self.write(answer("m2", tokens(10), model="other-model"))
        self.assertEqual(
            self.stop(), "Tokens: 10 new, 0 cached, 0 written | other-model"
        )

    def test_report(self) -> None:
        self.assertIn("No token use logged", sandhata_usage.report(self.out, 30))
        self.write(prompt("p1"), answer("m1", tokens(1_000_000), part=skill("a:rev")))
        self.stop()
        self.write(answer("m2", tokens(2000), model="other-model"))
        self.stop()
        old = {**self.log()[0], "time": "2020-01-01T00:00:00Z"}
        with (self.out / "usage.jsonl").open("a") as f:
            f.write(json.dumps(old) + "\n")
        text = sandhata_usage.report(self.out, 30)
        self.assertIn("2 operations", text)
        self.assertRegex(text, r"Sonnet 5\.5 +1 +1\.0M +0 +0  2\.00\n")
        self.assertRegex(text, r"other-model +1 +2\.0k +0 +0  0\.00\+")
        self.assertRegex(text, r"rev +1 ")
        self.assertRegex(text, r"\(none loaded\) +1 ")
        self.assertIn("isn't your bill", text)


class RoleTests(UsageCase):
    def agent(self, name: str, *rows: dict, meta: object = None) -> None:
        self.write(*rows, agent=name)
        if meta is not None:
            path = self.dir / "abc-123" / "subagents" / f"agent-{name}.meta.json"
            text = meta if isinstance(meta, str) else json.dumps(meta)
            path.write_text(text, encoding="utf-8")

    def test_the_log_says_which_agent_used_which_model(self) -> None:
        opus = "claude-opus-5-6"
        self.write(prompt("p1"), answer("m1", tokens(100, 20, 10), opus))
        kind = {"agentType": "sandhata-skills:sandhata-reviewer"}
        self.agent("r", answer("r1", tokens(50, 0, 5), opus), meta=kind)
        self.agent(
            "i",
            answer("i1", tokens(30, 0, 3)),
            meta={"agentType": "sandhata-implementer"},
        )
        self.write(*compaction("c1", tokens(7)), file="model-calls/calls.jsonl.record")
        text = self.stop() or ""
        self.assertRegex(
            text,
            r"\| Opus 5\.6 \(main, reviewer\) under \$0\.01, 90% "
            r"\| Sonnet 5\.5 \(compaction, implementer\) under \$0\.01, 10% \| ",
        )
        entry = self.log()[0]
        roles = entry["roles"]
        self.assertEqual(
            sorted(roles),
            ["compaction", "main", "sandhata-implementer", "sandhata-reviewer"],
        )
        self.assertEqual(roles["main"][opus]["cached"], 20)
        self.assertEqual(roles["compaction"][SONNET]["new"], 7)
        for model, total in entry["models"].items():
            parts = [r[model] for r in roles.values() if model in r]
            for key in total:
                self.assertAlmostEqual(sum(p[key] for p in parts), total[key], 5)

    def test_a_bad_meta_file_gives_subagent(self) -> None:
        bad = [None, "{not json", "[1]", {}, {"agentType": 7}, {"agentType": ""}]
        bad.append({"agentType": "plugin:"})
        self.write(prompt("p1"))
        for i, meta in enumerate(bad):
            self.agent(str(i), answer(f"a{i}", tokens(1)), meta=meta)
        folder = self.dir / "abc-123" / "subagents"
        self.agent("dir", answer("d", tokens(1)))
        (folder / "agent-dir.meta.json").mkdir()
        self.agent("bytes", answer("b", tokens(1)))
        (folder / "agent-bytes.meta.json").write_bytes(b"\xff\xfe\x00")
        self.stop()
        self.assertEqual(list(self.log()[0]["roles"]), ["subagent"])
        self.assertEqual(self.log()[0]["roles"]["subagent"][SONNET]["new"], 9)

    def test_a_long_agent_type_is_cut(self) -> None:
        self.write(prompt("p1"))
        self.agent("a", answer("a1", tokens(1)), meta={"agentType": "x" * 100})
        self.stop()
        self.assertEqual(list(self.log()[0]["roles"]), ["x" * 64])

    def test_a_copied_message_keeps_the_role_where_it_was_first_found(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(10, 0, 3)))
        self.agent("a", answer("a1", tokens(10, 0, 3)), meta={"agentType": "one"})
        self.agent(
            "b",
            answer("m1", tokens(10, 0, 100)),
            answer("a1", tokens(10, 0, 200)),
            meta={"agentType": "two"},
        )
        self.stop()
        roles = self.log()[0]["roles"]
        self.assertEqual(sorted(roles), ["main", "one"])
        self.assertEqual(roles["main"][SONNET]["written"], 100)
        self.assertEqual(roles["one"][SONNET]["written"], 200)

    def test_a_fork_that_is_read_before_its_parent_does_not_take_its_work(self) -> None:
        def by(agent: object, *args: object) -> dict:
            return {**answer(*args), "attributionAgent": agent}

        reviewer = "sandhata-skills:sandhata-reviewer"
        row = by(reviewer, "r1", tokens(5, 0, 50))
        self.write(prompt("p1"), by("odd", "m1", tokens(1)))
        fork = by("fork", "f1", tokens(3, 0, 1))
        copy = answer("m1", tokens(1))
        self.agent("a", copy, row, fork, meta={"agentType": "fork"})
        self.agent("b", row, by(7, "r2", tokens(2)), meta={"agentType": reviewer})
        self.agent("c", by("general-purpose", "g1", tokens(4)), meta={})
        self.stop()
        roles = self.log()[0]["roles"]
        new = {role: models[SONNET]["new"] for role, models in roles.items()}
        self.assertEqual(
            new, {"main": 1, "sandhata-reviewer": 7, "fork": 3, "general-purpose": 4}
        )

    def test_an_unknown_price_is_unknown_for_its_role_only(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(1, 0, 40_000)))
        self.agent(
            "a",
            answer("a1", tokens(1, 0, 50_000), "foo"),
            meta={"agentType": "sandhata-implementer"},
        )
        self.assertTrue(
            (self.stop() or "").endswith(
                "| foo (implementer) 50k written | Sonnet 5.5 (main) 40k written | 1 subagent"
            )
        )
        roles = self.log()[0]["roles"]
        self.assertIsNone(roles["sandhata-implementer"]["foo"]["usd"])
        self.assertEqual(roles["main"][SONNET]["usd"], 0.400002)

    def test_cost_and_share_of_each_model(self) -> None:
        def record(*usd: float) -> dict:
            one = {"new": 0, "cached": 0, "written": 0}
            names = ("claude-sonnet-5-6", "claude-opus-5-6")
            models = {names[i]: {**one, "usd": u} for i, u in enumerate(usd)}
            return {"models": models, "agents": 0}

        self.assertIn(
            "| Opus 5.6 $7.10, 95% | Sonnet 5.6 $0.40, 5% | about $7.50",
            sandhata_usage.line(record(0.4, 7.1)),
        )
        self.assertIn(
            "| Opus 5.6 $7.10, 100% | Sonnet 5.6 under $0.01, under 1% |",
            sandhata_usage.line(record(0.001, 7.1)),
        )
        self.assertIn(
            "Sonnet 5.6 under $0.01, under 1% | Opus 5.6 under $0.01, under 1% |",
            sandhata_usage.line(record(0.0, 0.0)),
        )

    def test_roles_in_the_line(self) -> None:
        model = {"new": 0, "cached": 0, "written": 0, "usd": 1.0}
        names = ["sandhata-reviewer", "Explore", "main", "reviewer"]
        record = {
            "models": {SONNET: model},
            "roles": {name: {SONNET: model} for name in names},
            "agents": 0,
        }
        self.assertIn(
            "| Sonnet 5.5 (main, Explore, reviewer) |", sandhata_usage.line(record)
        )
        del record["roles"]
        self.assertIn("| Sonnet 5.5 | about", sandhata_usage.line(record))

    def test_report_by_role(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        self.agent(
            "a",
            answer("a1", tokens(2000)),
            meta={"agentType": "sandhata-reviewer"},
        )
        self.stop()
        old = self.log()[0]
        del old["roles"]
        with (self.out / "usage.jsonl").open("a") as f:
            f.write(json.dumps(old) + "\n")
        text = sandhata_usage.report(self.out, 30)
        self.assertRegex(text, r"main, Sonnet 5\.5 +1 +100 ")
        self.assertRegex(text, r"sandhata-reviewer, Sonnet 5\.5 +1 +2\.0k ")
        self.assertRegex(text, r"\(not recorded\), Sonnet 5\.5 +1 +2\.1k ")
        order = [text.index(t) for t in ("Model ", "Role ", "Skills loaded ")]
        self.assertEqual(order, sorted(order))


class CommandTests(UsageCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.dir / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)

    def run_hook(self, *args: str, payload: object = None, **env: str):
        clean = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        return subprocess.run(
            [sys.executable, str(HOOK), *args],
            input=json.dumps(payload or {}),
            capture_output=True,
            text=True,
            cwd=self.repo,
            env={**clean, **env},
        )

    def payload(self) -> dict:
        return {
            "session_id": "abc",
            "transcript_path": str(self.transcript),
            "cwd": str(self.repo),
            "prompt_id": "p1",
        }

    def test_the_hook_shows_a_line_and_logs_it_in_git(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        done = self.run_hook("usage", "--tool", "claude", payload=self.payload())
        self.assertEqual(done.returncode, 0, done.stderr)
        # systemMessage is for the user. Any other key could reach the model or hold up the turn.
        self.assertEqual(list(json.loads(done.stdout)), ["systemMessage"])
        self.assertTrue((self.repo / ".git" / "sandhata" / "usage.jsonl").is_file())
        report = self.run_hook("usage-report", "--days", "7")
        self.assertIn("Sonnet 5.5", report.stdout)

    def test_the_project_folder_decides_not_the_current_one(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        payload = {**self.payload(), "cwd": str(self.dir)}
        self.run_hook(
            "usage",
            "--tool",
            "claude",
            payload=payload,
            CLAUDE_PROJECT_DIR=str(self.repo),
        )
        self.assertTrue((self.repo / ".git" / "sandhata" / "usage.jsonl").is_file())

    def test_off_and_other_tools_do_nothing(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        off = self.run_hook(
            "usage", "--tool", "claude", payload=self.payload(), SANDHATA_USAGE="off"
        )
        other = self.run_hook("usage", "--tool", "codex", payload=self.payload())
        for done in (off, other):
            self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertFalse((self.repo / ".git" / "sandhata").exists())

    def test_a_failure_never_holds_up_the_turn(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(1)))
        (self.repo / ".git" / "sandhata").write_text("a file, not a folder")
        done = self.run_hook("usage", "--tool", "claude", payload=self.payload())
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertIn("no token count for this turn", done.stderr)

    def test_no_bytecode_is_left_in_the_repository(self) -> None:
        hooks = self.repo / ".sandhata" / "hooks"
        hooks.mkdir(parents=True)
        for path in (HOOK, HOOK.parent / "sandhata_usage.py"):
            shutil.copy(path, hooks)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        subprocess.run(
            [sys.executable, str(hooks / HOOK.name), "usage-report"],
            cwd=self.repo,
            env=env,
            capture_output=True,
            check=True,
        )
        self.assertFalse((hooks / "__pycache__").exists())

    def test_an_older_script_never_keeps_the_turn_going(self) -> None:
        # Exit code 2 of a Stop hook means "don't stop". An unknown subcommand gives just that.
        config = json.loads(
            (ROOT / "configs" / "hooks" / "claude-settings.json").read_text()
        )
        command = config["hooks"]["Stop"][0]["hooks"][0]["command"]
        old = self.repo / ".sandhata" / "hooks" / HOOK.name
        old.parent.mkdir(parents=True)
        old.write_text("import sys\nsys.exit(2)\n")
        done = subprocess.run(
            ["bash", "-c", command],
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.repo)},
            capture_output=True,
        )
        self.assertEqual(done.returncode, 0)

    def test_outside_a_repository_the_log_is_in_the_home_folder(self) -> None:
        self.write(prompt("p1"), answer("m1", tokens(100)))
        home = self.dir / "home"
        shutil.rmtree(self.repo / ".git")
        done = self.run_hook(
            "usage", "--tool", "claude", payload=self.payload(), HOME=str(home)
        )
        self.assertIn("100 new", done.stdout)
        self.assertTrue((home / ".sandhata" / "local" / "usage.jsonl").is_file())
        report = self.run_hook("usage-report", HOME=str(home))
        self.assertIn("1 operations", report.stdout)


class SpeedTests(UsageCase):
    def test_a_long_session_stays_quick(self) -> None:
        self.write(prompt("p1"), *(answer(f"m{i}", tokens(1)) for i in range(50_000)))
        self.stop()
        self.write(answer("last", tokens(1)))
        start = time.monotonic()
        self.stop()
        self.assertLess(time.monotonic() - start, 0.5)  # it reads only the new line


if __name__ == "__main__":
    unittest.main()
