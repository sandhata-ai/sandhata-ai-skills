#!/usr/bin/env python3
"""Check new Alembic migrations against the base branch, before they are merged.

  python scripts/check_migrations.py --base origin/main

Fails when a shipped migration was changed or removed, when two branches added migrations side by
side, when a migration updates or deletes rows without saying how many, or when a statement would
block a table in use (found by squawk and by the list below). It reads SQL as text: a query that
other code puts together, or a function that it calls, isn't seen. An apostrophe inside a
`$$` string can confuse it.

CI needs the whole history: `fetch-depth: 0`.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# Text that isn't run: comments, strings, and the bodies of functions that are only being defined.
NOT_RUN = re.compile(
    r"""--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'
    |\bcreate\s+(?:or\s+replace\s+)?(?:function|procedure)\b[^;]*?(\$\w*\$).*?\1""",
    re.IGNORECASE | re.DOTALL | re.VERBOSE,
)
# An update, delete or merge, but not "for update", "on delete cascade" or "before update on".
ROWS = re.compile(
    r"""(?<!\bfor\s)(?<!\bkey\s)(?<!\bon\s)(?<!\bdo\s)
    \b(?:update|delete\s+from|merge\s+into)\s+(?!(?:set|on|of|or|to|using)\b)
    (?!(?:"?\w+"?\.)?"?alembic_version\b)["\w]""",
    re.IGNORECASE | re.VERBOSE,
)
# Statements that stop reads or writes while they work, and that squawk lets through.
BLOCKS = re.compile(
    r"""^\s*(?:vacuum\s+full|vacuum\s*\([^)]*\bfull|cluster|truncate|lock|reindex(?!.*\bconcurrently)
    |refresh\s+materialized\s+view\s+(?!concurrently)|alter\s+table\b.*\battach\s+partition)\b""",
    re.IGNORECASE | re.DOTALL | re.VERBOSE,
)

NO_TIMEOUT = re.compile(
    r"\bset\s+(?:local\s+|session\s+)?lock_timeout\s*(?:=|to)\s*(?:'?0\s*[a-z]*'?|default)\s*(?:--[^\n]*)?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Migration:
    path: str
    revision: str
    parents: tuple[str, ...]


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def parse(path: str, source: str) -> Migration | None:
    """Read the revision and its parents without running the file."""
    found: dict[str, object] = {}
    for node in ast.parse(source, path).body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and target.id in {
                "revision",
                "down_revision",
            }:
                found[target.id] = ast.literal_eval(node.value)  # type: ignore[attr-defined]
    if "revision" not in found:
        return None
    down = found.get("down_revision")
    parents = (
        tuple(down) if isinstance(down, (list, tuple)) else (down,) if down else ()
    )
    return Migration(
        path, str(found["revision"]), tuple(str(parent) for parent in parents)
    )


def heads(migrations: Sequence[Migration]) -> list[str]:
    parents = {parent for migration in migrations for parent in migration.parents}
    return sorted(m.revision for m in migrations if m.revision not in parents)


def compare(base: Sequence[Migration], ours: Sequence[Migration]) -> list[str]:
    """Say what is wrong with the order of the new migrations."""
    shipped = {migration.revision for migration in base}
    new = [migration for migration in ours if migration.revision not in shipped]
    problems = [
        f"{m.path}: joins branches that haven't both shipped. Put the migrations in one line by "
        "changing down_revision in yours, and delete this file."
        for m in new
        if len(m.parents) > 1 and not shipped.issuperset(m.parents)
    ]
    seen: dict[str, str] = {}
    for migration in ours:
        other = seen.setdefault(migration.revision, migration.path)
        if other != migration.path:
            problems.append(f"{migration.path}: has the same revision as {other}.")
    tips = heads(base)
    if new and len(tips) == 1:
        problems += [
            f"{m.path}: comes after {parent}, but the base branch is now at {tips[0]}. "
            f"Set down_revision to {tips[0]!r}, and test the upgrade again."
            for m in new
            for parent in m.parents
            if parent in shipped and parent != tips[0]
        ]
    known = shipped | {migration.revision for migration in ours}
    problems += [
        f"{m.path}: comes after {parent}, which doesn't exist."
        for m in ours
        for parent in m.parents
        if parent not in known
    ]
    if not problems and len(heads([*base, *new])) > 1:
        problems.append(
            f"There is more than one last migration: {', '.join(heads([*base, *new]))}."
        )
    return problems


def changed_after_shipping(base: str, versions: str) -> list[str]:
    fork = git("merge-base", base, "HEAD").strip()
    diff = git(
        "diff", "--name-status", "--no-renames", "--relative", fork, "--", versions
    )
    lines = [line.split("\t") for line in diff.splitlines()]
    return [
        f"{path}: was {'removed' if status == 'D' else 'changed'} after it shipped. "
        "Restore it, and write a new migration."
        for status, path in lines
        if status != "A" and path.endswith(".py")
    ]


def only_new(sql: str, new: set[str]) -> str:
    """Leave out migrations that have shipped. After a merge, Alembic prints one side again."""
    start, *parts = re.split(r"(?m)^(?=-- Running upgrade )", sql)
    return start + "".join(
        p for p in parts if p.split("\n")[0].split(" -> ")[-1].strip() in new
    )


def unsafe_statements(sql: str) -> list[str]:
    """Find statements that hold strong or many locks, and have no note above that explains them."""
    code = NOT_RUN.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), sql)
    problems = []
    start = 0
    for statement in code.split(";"):
        end = start + len(statement)
        original = sql[start:end]
        first = " ".join(statement.split())[:90]
        if ROWS.search(re.sub(r"\s+", " ", statement)) and not re.search(
            r"-- rows: *\w", original
        ):
            problems.append(
                f"{first}\n  Its row locks last until the migration ends. Use a backfill, or for a few "
                'rows run op.execute("-- rows: how many") first.'
            )
        blocks = BLOCKS.search(statement) or (first and NO_TIMEOUT.search(original))
        if blocks and not re.search(r"-- blocks: *\w", original):
            problems.append(
                f"{first}\n  This stops reads or writes on the table while it works. If that's fine, "
                'run op.execute("-- blocks: why") first.'
            )
        start = end + 1
    return problems


def lint(start: str, new: set[str], squawk: str, alembic: str) -> int:
    """Lint the SQL of the new migrations, and return the exit code."""
    command = [alembic, "upgrade", f"{start}:head", "--sql"]
    printed = subprocess.run(command, capture_output=True, text=True, check=False)
    if printed.returncode:
        print(printed.stderr, file=sys.stderr)
        print(
            "A migration can't be printed as SQL. If it reads data, move that to a backfill."
        )
        return 1
    sql = only_new(printed.stdout, new)
    problems = unsafe_statements(sql)
    for problem in problems:
        print(problem)
    linted = subprocess.run([squawk], input=sql, text=True, check=False)
    return linted.returncode or int(bool(problems))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--base", required=True, help="the branch this will be merged into"
    )
    parser.add_argument("--versions", default="alembic/versions")
    parser.add_argument("--squawk", default="squawk")
    parser.add_argument("--alembic", default="alembic")
    args = parser.parse_args(argv)

    git("rev-parse", "--verify", f"{args.base}^{{commit}}")
    listed = git("ls-tree", "--name-only", args.base, f"{args.versions}/").splitlines()
    base = [
        migration
        for path in listed
        if path.endswith(".py")
        if (migration := parse(path, git("show", f"{args.base}:./{path}")))
    ]
    files = sorted(Path(args.versions).glob("*.py"))
    ours = [
        m for file in files if (m := parse(str(file), file.read_text(encoding="utf-8")))
    ]
    if not ours:
        print(f"There are no migrations in {args.versions}.")
        return 1

    problems = changed_after_shipping(args.base, args.versions) + compare(base, ours)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    new = {m.revision for m in ours} - {m.revision for m in base}
    if not new:
        print("No new migrations.")
        return 0
    return lint(heads(base)[0] if base else "base", new, args.squawk, args.alembic)


if __name__ == "__main__":
    sys.exit(main())
