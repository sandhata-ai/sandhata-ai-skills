#!/usr/bin/env python3
"""Token use of each operation in Claude Code: a line for the user, and a local log.

`sandhata_hooks.py usage --tool claude` runs this when a turn ends. The figures come from the
session's own transcript, so the model neither counts nor sees them. Each run reads only what was
written since the last one. What an interrupted turn or a background agent used is therefore in
the next line. Every message counts once per session, wherever it is copied to.

The log has numbers, and the names of models, skills and agents. It never has prompts, code,
answers, file names or branch names. The state has message IDs and the names of the transcript
files. Both stay in `.git/sandhata/` on this machine.

  python3 .sandhata/hooks/sandhata_hooks.py usage-report [--days 30]

Standard library only.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import operator
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

LOG = "usage.jsonl"
STATE = "usage-state"
KEEP_STATE = 30 * 86400  # seconds; a session that is older starts afresh
STALE_LOCK = 60  # seconds; the hook itself is stopped after 20
KINDS = ("new", "cached", "written")

# USD per million tokens: input, 5-minute cache write, 1-hour cache write, cache read, output.
# https://platform.claude.com/docs/en/about-claude/pricing, read on 2026-12-31. For a model that
# isn't here, the line shows tokens without a price.
PRICES = {
    "claude-fable-5-2": (8, 10, 16, 0.20, 40),
    "claude-fable-5-1": (10, 12.5, 20, 0.25, 50),
    "claude-fable-5": (10, 12.5, 20, 1, 50),
    "claude-opus-5-6": (4, 5, 8, 0.20, 20),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20),
    "claude-opus-5": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-8": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-7": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-6": (5, 6.25, 10, 0.50, 25),
    "claude-sonnet-5-6": (2, 2.5, 4, 0.10, 10),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.10, 10),
    "claude-sonnet-5": (2, 2.5, 4, 0.20, 10),
    "claude-sonnet-4-6": (3, 3.75, 6, 0.30, 15),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
    "claude-haiku-4-5": (1, 1.25, 2, 0.10, 5),
}
# Above this prompt size, every token of the request costs five times as much.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, 5)}
# Fast mode doubles the price of these.
FAST = {"claude-fable-5-2", "claude-opus-5-6", "claude-opus-5-5", "claude-opus-5"}


def _model(name: str) -> str:
    """Drop a date or a context suffix: claude-haiku-4-5-20251001 is claude-haiku-4-5."""
    return re.sub(r"(-\d{8})?(\[.*\])?$", "", name)


def _price(model: str, usage: dict) -> float | None:
    """What one request costs at list price in USD, or None if we can't tell."""
    rates = PRICES.get(model)
    speed = usage.get("speed") or "standard"
    if not rates or speed not in ("standard", "fast"):
        return None
    if speed == "fast" and model not in FAST:
        return None
    writes = usage.get("cache_creation_input_tokens") or 0
    long_writes = _dict(usage.get("cache_creation")).get("ephemeral_1h_input_tokens")
    long_writes = min(long_writes or 0, writes)
    fresh = usage.get("input_tokens") or 0
    cached = usage.get("cache_read_input_tokens") or 0
    amounts = (
        fresh,
        writes - long_writes,
        long_writes,
        cached,
        usage.get("output_tokens") or 0,
    )
    cost = sum(map(operator.mul, amounts, rates)) / 1_000_000
    limit, factor = LONG_PROMPT.get(model, (None, 1))
    if limit and fresh + writes + cached > limit:
        cost *= factor
    if speed == "fast":
        cost *= 2
    if usage.get("inference_geo") == "us":
        cost *= 1.1
    return cost


def _mark(f: BinaryIO, offset: int) -> str:
    """A fingerprint of what is just before offset. It shows whether a file was rewritten."""
    f.seek(max(0, offset - 200))
    return hashlib.sha256(f.read(min(offset, 200))).hexdigest()[:16]


def _rows(path: Path, seen: list | None = None) -> tuple[list[dict], list]:
    """The complete lines after the place we have seen, and the new place: [offset, mark]."""
    offset, mark = seen or (0, "")
    with path.open("rb") as f:
        if offset and _mark(f, offset) != mark:
            offset = 0  # rewritten: read it all again, the message IDs prevent counting twice
        f.seek(offset)
        data = f.read()
        end = data.rfind(b"\n") + 1
        place = [offset + end, _mark(f, offset + end)]
    rows = []
    for line in data[:end].splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows, place


def _start(rows: list[dict], prompt: str | None) -> str | None:
    """When this turn began. Used once per session, so that older turns aren't in the first line."""
    starts: dict[str, str] = {}
    for row in rows:
        key, at = row.get("promptId"), row.get("timestamp")
        if isinstance(key, str) and isinstance(at, str):
            starts.setdefault(key, at)
    if prompt in starts:
        return starts[prompt]
    return max(starts.values(), default=None)


def _dict(value: object) -> dict:
    """The transcript's format isn't documented, so a field can have any shape."""
    return value if isinstance(value, dict) else {}


def _usage(value: object) -> dict:
    """The usage of a request, without token counts that aren't numbers."""

    def counts(part: dict) -> dict:
        return {
            k: v for k, v in part.items() if not k.endswith("_tokens") or type(v) is int
        }

    usage = counts(_dict(value))
    if "cache_creation" in usage:
        usage["cache_creation"] = counts(_dict(usage["cache_creation"]))
    return usage


def _skill(row: dict) -> str | None:
    """The skill that this row loads, whether the user typed it or the model chose it."""
    name = _dict(row.get("invokedSkill")).get("name")
    content = _dict(row.get("message")).get("content")
    for part in content if isinstance(content, list) else []:
        part = _dict(part)
        if part.get("type") == "tool_use" and part.get("name") == "Skill":
            name = _dict(part.get("input")).get("skill")
    return name.split(":")[-1][:64] if isinstance(name, str) else None


def _requests(
    rows: list[dict], state: dict
) -> Iterator[tuple[str, str, dict, str, str]]:
    """ID, model, usage, time and agent type (if the row has one) of each request to a model."""
    senders = state.setdefault("senders", {})
    for row in rows:
        at = str(row.get("timestamp") or "")
        message = _dict(row.get("message"))
        call = _dict(row.get("attachment"))
        if row.get("type") == "assistant" and message.get("id"):
            if usage := _usage(message.get("usage")):
                model = str(message.get("model") or "unknown")
                kind = _agent_type(row.get("attributionAgent"))
                yield str(message["id"]), model, usage, at, kind
        elif call.get("type") == "model_call":
            # Compaction: one row for what was sent, with the model, and one for what came back.
            agent = str(row.get("agentId"))
            if sent := _dict(call.get("sent")):
                senders[agent] = str(sent.get("model") or "unknown")
            came = _dict(call.get("came"))
            if usage := _usage(came.get("usage")):
                key = str(came.get("requestId") or row.get("uuid"))
                yield key, senders.get(agent, "unknown"), usage, at, ""


def _agent_type(value: object) -> str:
    """Without the name of its plugin. Empty if there is none."""
    return value.split(":")[-1][:64] if isinstance(value, str) else ""


def _role(path: Path) -> str:
    """The kind of agent that a file under subagents/ is the transcript of."""
    if not (path.name.startswith("agent-") and path.suffix == ".jsonl"):
        return "compaction"
    try:
        meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = None
    return _agent_type(_dict(meta).get("agentType")) or "subagent"


def _add(sums: dict, model: str, counts: dict, usd: float | None) -> None:
    """Add one request to the sums of its model. One unknown price makes the cost unknown."""
    total = sums.setdefault(model, {**dict.fromkeys(KINDS, 0), "usd": 0.0})
    for kind in KINDS:
        total[kind] += counts[kind]
    before = total["usd"]
    total["usd"] = None if usd is None or before is None else before + usd


def _finished(sums: dict) -> dict:
    return {name: {**t, "usd": _rounded(t["usd"])} for name, t in sums.items()}


def _collect(files: dict[str, Path], state: dict, prompt: str | None) -> dict:
    """Add up what is new in the transcripts, and move the state forward."""
    first = not state
    since: str | None = ""
    places = state.setdefault("places", {})
    until = state.get("until", "")  # the time of the last row that we have seen
    # Of the whole session: a forked subagent's file starts with a copy of older messages.
    ids = dict.fromkeys(state.get("ids") or [])
    found: dict[str, tuple[str, dict, str]] = {}  # model, usage and role
    skills: set[str] = set()
    working: set[str] = set()
    for number, (name, path) in enumerate(files.items()):
        try:
            rows, places[name] = _rows(path, places.get(name))
        except OSError:
            continue
        role = _role(path) if number else "main"
        if first and number == 0:
            since = _start(rows, prompt)
        for row in rows:
            at = str(row.get("timestamp") or "")
            skill = _skill(row)
            # A copy of an older row keeps its time.
            if skill and since is not None and at >= since and at > until:
                skills.add(skill)
            state["until"] = max(state.get("until", ""), at)
        # A message has a line for each of its parts, all with the usage of the whole message.
        for key, model, usage, at, kind in _requests(rows, state):
            # "<synthetic>" is a message by the tool itself, such as an error.
            if since is None or at < since or model == "<synthetic>":
                ids[key] = None
            if key in ids:
                continue
            if key not in found and path.name.startswith("agent-"):
                working.add(name)
            # A copy can be from before the answer was complete.
            # The row knows better than the file: a fork's file can come before its parent's.
            own = kind if number and kind else role
            _, best, first_role = found.get(key, ("", {}, own))
            more = (usage.get("output_tokens") or 0) > (best.get("output_tokens") or 0)
            if key not in found or more:
                found[key] = (_model(model), usage, first_role)
    models: dict[str, dict] = {}
    roles: dict[str, dict] = {}
    for model, usage, role in found.values():
        counts = {
            "new": (usage.get("input_tokens") or 0)
            + (usage.get("cache_creation_input_tokens") or 0),
            "cached": usage.get("cache_read_input_tokens") or 0,
            "written": usage.get("output_tokens") or 0,
        }
        price = _price(model, usage)
        _add(models, model, counts, price)
        _add(roles.setdefault(role, {}), model, counts, price)
    state["ids"] = [*ids, *found]
    return {
        "models": _finished(models),
        "roles": {role: _finished(sums) for role, sums in roles.items()},
        "skills": sorted(skills),
        "agents": len(working),
    }


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[bool]:
    """False if another run has the lock: that run counts, or the next one does."""
    with contextlib.suppress(OSError):
        if time.time() - path.stat().st_mtime > STALE_LOCK:
            path.unlink()
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        yield False
        return
    try:
        yield True
    finally:
        path.unlink(missing_ok=True)


def _rounded(usd: float | None) -> float | None:
    return None if usd is None else round(usd, 6)


def _short(n: int) -> str:
    for limit, unit in ((999_500, "M"), (1000, "k")):
        if n >= limit:
            value = n / (1_000_000 if unit == "M" else 1000)
            return f"{value:.1f}{unit}" if value < 10 else f"{value:.0f}{unit}"
    return str(n)


def _name(model: str) -> str:
    """claude-sonnet-5-5 is Sonnet 5.5."""
    match = re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d+))?", model)
    if not match:
        return model
    family, major, minor = match.groups()
    return f"{family.capitalize()} {major}" + (f".{minor}" if minor else "")


def _usd(models: dict) -> str:
    prices = [m["usd"] for m in models.values()]
    if None in prices:
        return ""
    total = sum(prices)
    return "under $0.01" if total < 0.005 else f"about ${total:.2f}"


def _label(model: str, roles: dict) -> str:
    """The model's name, with who used it. Older records don't say who."""
    used = [role for role, models in roles.items() if model in models]
    if not used:
        return _name(model)
    names = {role.removeprefix("sandhata-") for role in used}
    names = sorted(names, key=lambda n: (n != "main", n))
    return f"{_name(model)} ({', '.join(names)})"


def _shares(models: dict, roles: dict) -> list[str]:
    """Each model of the line. Several have their cost and share, or else what they wrote."""
    if len(models) == 1:
        only_main = list(roles) == ["main"]
        return [_label(model, {} if only_main else roles) for model in models]
    if any(m["usd"] is None for m in models.values()):
        order = sorted(models, key=lambda n: -models[n]["written"])
        return [
            f"{_label(n, roles)} {_short(models[n]['written'])} written" for n in order
        ]
    total = sum(m["usd"] for m in models.values())
    parts = []
    for name in sorted(models, key=lambda n: -models[n]["usd"]):
        usd = models[name]["usd"]
        cost = "under $0.01" if usd < 0.005 else f"${usd:.2f}"
        share = "under 1%" if not total or usd * 100 < total else f"{usd / total:.0%}"
        parts.append(f"{_label(name, roles)} {cost}, {share}")
    return parts


def line(record: dict) -> str:
    """The line for the user."""
    models = record["models"]
    total = {k: sum(m[k] for m in models.values()) for k in KINDS}
    parts = [
        f"{_short(total['new'])} new, {_short(total['cached'])} cached, "
        f"{_short(total['written'])} written",
        *_shares(models, record.get("roles") or {}),
    ]
    if record["agents"]:
        parts.append(f"{record['agents']} subagent{'s' * (record['agents'] > 1)}")
    if usd := _usd(models):
        parts.append(f"{usd} at list price")
    return "Tokens: " + " | ".join(parts)


def record(payload: dict, folder: Path) -> str | None:
    """Log what was used since the last call. Returns the line for the user, if there was any use."""
    transcript = Path(str(payload.get("transcript_path") or ""))
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id") or ""))
    if not session or not transcript.is_file():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    states = folder / STATE
    states.mkdir(exist_ok=True)
    for old in states.glob("*.json"):
        if time.time() - old.stat().st_mtime > KEEP_STATE:
            old.unlink(missing_ok=True)
    prompt = payload.get("prompt_id")
    with _locked(states / f"{session}.lock") as ours:
        if not ours:
            return None
        saved = states / f"{session}.json"
        try:
            state = json.loads(saved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        files = _files(transcript)
        result = _collect(files, state, prompt if isinstance(prompt, str) else None)
        temporary = saved.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(saved)
        if not result["models"]:
            return None
        entry = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "session": session[:8],
            **result,
        }
        with (folder / LOG).open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    return line(entry)


def _files(transcript: Path) -> dict[str, Path]:
    """The session's own transcript first, then its subagents and compactions."""
    folder = transcript.with_suffix("") / "subagents"
    others = {*folder.rglob("*.jsonl"), *folder.rglob("calls.jsonl.record")}
    names = {p.relative_to(folder).as_posix(): p for p in sorted(others)}
    return {"": transcript, **names}


def _entries(folder: Path, days: int) -> list[dict]:
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    try:
        rows, _ = _rows(folder / LOG)
    except OSError:
        return []
    return [r for r in rows if r.get("models") and str(r.get("time")) >= since]


def _table(title: str, groups: dict[str, list[dict]]) -> list[str]:
    def usd(models: list[dict]) -> float:
        return sum(m["usd"] or 0 for m in models)

    width = max(len(title), *(len(name) for name in groups))
    out = [
        f"{title:<{width}}  {'ops':>5}  {'new':>6}  {'cached':>6}  {'written':>7}  USD"
    ]
    for name, records in sorted(
        groups.items(), key=lambda g: -usd([m for r in g[1] for m in r.values()])
    ):
        models = [m for r in records for m in r.values()]
        new, cached, written = (_short(sum(m[k] for m in models)) for k in KINDS)
        mark = "+" if any(m["usd"] is None for m in models) else ""
        out.append(
            f"{name:<{width}}  {len(records):>5}  {new:>6}  {cached:>6}  {written:>7}  "
            f"{usd(models):.2f}{mark}"
        )
    return out


def report(folder: Path, days: int) -> str:
    """Totals by model, by role and by the skills an operation used."""
    entries = _entries(folder, days)
    if not entries:
        return f"No token use logged in the last {days} days."
    by_model: dict[str, list[dict]] = {}
    by_role: dict[str, list[dict]] = {}
    by_skill: dict[str, list[dict]] = {}
    for entry in entries:
        for name, tokens in entry["models"].items():
            by_model.setdefault(_name(name), []).append({name: tokens})
        roles = entry.get("roles") or {"(not recorded)": entry["models"]}
        for role, models in roles.items():
            for name, tokens in models.items():
                key = f"{role}, {_name(name)}"
                by_role.setdefault(key, []).append({name: tokens})
        skills = " + ".join(entry.get("skills") or []) or "(none loaded)"
        by_skill.setdefault(skills, []).append(entry["models"])
    lines = [f"Token use in the last {days} days, {len(entries)} operations", ""]
    for title, groups in (("Model", by_model), ("Role", by_role)):
        lines += [*_table(title, groups), ""]
    lines += _table("Skills loaded", by_skill)
    notes = "USD at list price, which isn't your bill on a subscription."
    if any(m["usd"] is None for e in entries for m in e["models"].values()):
        notes += " +: without models whose price isn't known here."
    return "\n".join([*lines, "", notes])
