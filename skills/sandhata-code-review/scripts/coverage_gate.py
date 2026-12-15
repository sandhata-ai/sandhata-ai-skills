#!/usr/bin/env python3
"""Check unit test coverage against the Sandhata standard (100%).

Reads a coverage report and, optionally, the change under review, and reports:
  - total line coverage of the report
  - coverage of the changed (added) lines, and each uncovered range as path:start-end

  coverage_gate.py --report coverage.json                     # total only
  coverage_gate.py --report coverage.json --base origin/main  # total + changed lines
  coverage_gate.py --report lcov.info --staged --json

Report formats: coverage.py JSON (`pytest --cov --cov-report=json`, `coverage json`)
and LCOV (`lcov.info`, from vitest/jest/c8/nyc and most other tools).
Use --path-prefix when the report's paths are relative to a sub-folder (e.g. apps/api).

Exit code: 0 = meets the threshold, 1 = below it, 2 = usage or input error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SOURCE_EXT = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".java",
    ".kt",
    ".cs",
    ".rb",
    ".rs",
}
TEST_HINT = re.compile(
    r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|(^|/)conftest\.py$"
)


def load_report(
    path: Path, prefix: str
) -> tuple[dict[str, tuple[set[int], set[int]]], float | None]:
    """{file: (covered_lines, missed_lines)} and the report's own total percentage, if it has one."""
    text = path.read_text(encoding="utf-8")
    files: dict[str, tuple[set[int], set[int]]] = {}
    total: float | None = None

    def norm(p: str) -> str:
        return str(Path(prefix) / p) if prefix and not Path(p).is_absolute() else p

    if text.lstrip().startswith("{"):
        data = json.loads(text)
        for name, info in data.get("files", {}).items():
            files[norm(name)] = (
                set(info.get("executed_lines", [])),
                set(info.get("missing_lines", [])),
            )
        total = data.get("totals", {}).get("percent_covered")
    else:
        current: str | None = None
        for line in text.splitlines():
            if line.startswith("SF:"):
                current = norm(line[3:].strip())
                files.setdefault(current, (set(), set()))
            elif line.startswith("DA:") and current:
                num, hits = line[3:].split(",")[:2]
                (files[current][0] if int(hits) > 0 else files[current][1]).add(
                    int(num)
                )
            elif line == "end_of_record":
                current = None
    return files, total


def changed_lines(rng: list[str]) -> dict[str, set[int]]:
    try:
        diff = subprocess.run(
            ["git", "diff", "-U0", "--no-color", "--diff-filter=ACMR", *rng],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except subprocess.CalledProcessError as exc:
        sys.stderr.write(f"git diff failed: {exc.stderr.strip()}\n")
        sys.exit(2)
    out: dict[str, set[int]] = {}
    path, lineno = None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            t = raw[4:].strip()
            path = None if t == "/dev/null" else re.sub(r"^b/", "", t)
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            lineno = int(m.group(1)) if m else 0
        elif path and raw.startswith("+") and not raw.startswith("+++"):
            out.setdefault(path, set()).add(lineno)
            lineno += 1
    return out


def match(
    report_files: dict[str, tuple[set[int], set[int]]], repo_path: str
) -> str | None:
    """Find the report entry for a repo path, tolerating absolute or sub-folder-relative report paths."""
    if repo_path in report_files:
        return repo_path
    candidates = [
        r
        for r in report_files
        if r.endswith("/" + repo_path) or repo_path.endswith("/" + r.lstrip("./"))
    ]
    return max(candidates, key=len) if candidates else None


def ranges(nums: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for n in sorted(nums):
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--report",
        required=True,
        type=Path,
        help="coverage.json (coverage.py) or lcov.info",
    )
    src = p.add_mutually_exclusive_group()
    src.add_argument("--base", help="base ref, e.g. origin/main (compares base...HEAD)")
    src.add_argument("--staged", action="store_true", help="use staged changes")
    p.add_argument("--head", default="HEAD")
    p.add_argument(
        "--threshold",
        type=float,
        default=100.0,
        help="required percentage (Sandhata standard: 100)",
    )
    p.add_argument(
        "--path-prefix",
        default="",
        help="prepend to relative report paths, e.g. apps/api",
    )
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    if not args.report.is_file():
        sys.stderr.write(f"coverage report not found: {args.report}\n")
        return 2
    files, reported_total = load_report(args.report, args.path_prefix)
    covered = sum(len(c) for c, _ in files.values())
    missed = sum(len(m) for _, m in files.values())
    total = (
        reported_total
        if reported_total is not None
        else (100.0 * covered / (covered + missed) if covered + missed else 100.0)
    )

    result: dict = {
        "threshold": args.threshold,
        "total_percent": round(total, 2),
        "uncovered": [],
        "unmeasured": [],
    }
    ok = total >= args.threshold

    if args.base or args.staged:
        rng = ["--cached"] if args.staged else [f"{args.base}...{args.head}"]
        ch_cov = ch_miss = 0
        for path, lines in sorted(changed_lines(rng).items()):
            entry = match(files, path)
            if entry is None:
                if Path(path).suffix in SOURCE_EXT and not TEST_HINT.search(path):
                    result["unmeasured"].append(path)
                continue
            cov, miss = files[entry]
            hit = lines & cov
            gap = lines & miss
            ch_cov += len(hit)
            ch_miss += len(gap)
            result["uncovered"] += [
                {"path": path, "start_line": a, "line": b} for a, b in ranges(list(gap))
            ]
        changed_pct = 100.0 * ch_cov / (ch_cov + ch_miss) if ch_cov + ch_miss else 100.0
        result["changed_percent"] = round(changed_pct, 2)
        ok = (
            ok
            and changed_pct >= args.threshold
            and not result["uncovered"]
            and not result["unmeasured"]
        )

    result["ok"] = ok
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"Total coverage: {result['total_percent']}% (standard {args.threshold}%)"
        )
        if "changed_percent" in result:
            print(f"Changed-line coverage: {result['changed_percent']}%")
        for u in result["uncovered"]:
            span = (
                f"{u['start_line']}-{u['line']}"
                if u["start_line"] != u["line"]
                else str(u["line"])
            )
            print(
                f"{u['path']}:{span}  [BLOCKER] changed lines not covered by any unit test"
            )
        for path in result["unmeasured"]:
            print(
                f"{path}:1  [BLOCKER] changed source file is not in the coverage report (no test imports it?)"
            )
        print("PASS" if ok else "FAIL: below the 100% coverage standard")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
