#!/usr/bin/env python3
"""Check an OpenAPI file: does it follow the house rules, and does it break existing clients?

    python3 scripts/check_api.py openapi.json --base origin/main

It needs Python 3.10 or later, git, and oasdiff 1.46 or later on the PATH (or its command in OASDIFF). Exit codes: 0 all
good, 1 something to fix, 2 it couldn't check.

A finding that's meant to be there goes into the settings file, api-check.json, with the reason:

    {"allowed": {"public GET /health": "the load balancer calls it without a token"}}
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote

METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "query"}
PROBLEM = "application/problem+json"
MONEY = re.compile(r"(^|_)(amount|price|total|balance|fee|cost)(_|$)")
LIMITS = {"limit", "page_size", "per_page"}
# What oasdiff only calls information, and what does break clients. Removing something is a break even
# after it was marked as deprecated: say in the settings file that its time is over.
BREAKS = """
api-operation-id-removed
api-path-removed-with-deprecation
api-removed-with-deprecation
optional-response-header-removed
request-body-default-value-changed
request-body-default-value-removed
request-parameter-default-value-changed
request-parameter-default-value-removed
request-parameter-removed
request-parameter-removed-with-deprecation
request-property-default-value-changed
request-property-default-value-removed
request-property-removed
request-property-removed-with-deprecation
response-body-discriminator-mapping-changed
response-body-discriminator-mapping-deleted
response-body-discriminator-property-name-changed
response-body-discriminator-removed
response-non-success-status-removed
response-optional-property-removed
response-property-discriminator-mapping-changed
response-property-discriminator-mapping-deleted
response-property-discriminator-property-name-changed
response-property-discriminator-removed
response-required-property-removed-with-deprecation
webhook-removed-with-deprecation
""".split()


class CannotCheckError(Exception):
    """Something is missing, so the result would mean nothing."""


def resolve(spec: dict[str, Any], node: Any) -> dict[str, Any]:
    """Follow local references until something real turns up. A schema can also be true or false."""
    for _ in range(20):
        if not isinstance(node, dict):
            return {}
        ref = node.get("$ref")
        if not isinstance(ref, str):
            return node
        if not ref.startswith("#/"):
            raise CannotCheckError(f"Can't follow {ref}. Bundle the file first.")
        node = spec
        try:
            for part in ref[2:].split("/"):
                part = unquote(part).replace("~1", "/").replace("~0", "~")
                node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise CannotCheckError(f"{ref} points to nothing") from exc
    raise CannotCheckError("A reference points to itself")


def operations(spec: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """List each operation as method, path and content, with the parameters of its path."""
    for path, item in spec.get("paths", {}).items():
        item = resolve(spec, item)
        for method, operation in item.items():
            if method in METHODS:
                shared = item.get("parameters", [])
                own = operation.get("parameters", [])
                yield method.upper(), path, operation | {"parameters": shared + own}


def parts(spec: dict[str, Any], schema: Any) -> list[dict[str, Any]]:
    """List a schema and everything inside its anyOf, oneOf and allOf, each once."""
    found: list[dict[str, Any]] = []
    todo = [schema]
    while todo:
        part = resolve(spec, todo.pop())
        if not any(part is seen for seen in found):
            found.append(part)
            for word in ("anyOf", "oneOf", "allOf"):
                todo += part.get(word, [])
    return found


def types(spec: dict[str, Any], schema: Any) -> set[str]:
    """Collect the JSON types that a schema allows."""
    found: set[str] = set()
    for part in parts(spec, schema):
        own = part.get("type", [])
        found |= {own} if isinstance(own, str) else set(own)
    return found


def is_json(kind: str) -> bool:
    kind = kind.split(";")[0].strip().lower()
    return kind == "application/json" or kind.endswith("+json")


def has_records(spec: dict[str, Any], schema: Any) -> bool:
    """Say whether an answer has a list of objects in it. A list of names isn't a page."""
    return any(
        "object" in types(spec, inner.get("items")) or has_fields(spec, inner)
        for part in parts(spec, schema)
        for field in part.get("properties", {}).values()
        for inner in parts(spec, field)
        if "items" in inner
    )


def has_fields(spec: dict[str, Any], schema: dict[str, Any]) -> bool:
    return any("properties" in part for part in parts(spec, schema.get("items")))


def has_limit(spec: dict[str, Any], operation: dict[str, Any]) -> bool:
    for parameter in (resolve(spec, p) for p in operation["parameters"]):
        if snake(parameter.get("name", "")) in LIMITS and parameter["in"] == "query":
            for part in parts(spec, parameter.get("schema")):
                if "maximum" in part or "exclusiveMaximum" in part:
                    return True
    return False


def snake(name: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower()


def check_answers(
    spec: dict[str, Any], name: str, operation: dict[str, Any]
) -> Iterator[tuple[str, str]]:
    if name.startswith(("HEAD ", "OPTIONS ")):
        return  # their answers have no body
    documented = False
    for status, answer in operation.get("responses", {}).items():
        content = resolve(spec, answer).get("content", {})
        if str(status)[0] in "45d":  # 4xx, 5xx or default
            documented |= str(status)[0] in "4d" and PROBLEM in content
            if any(is_json(kind) and kind != PROBLEM for kind in content):
                yield f"error-shape {name} {status}", f"send errors as {PROBLEM}"
        elif str(status)[0] == "2" and str(status) not in {"202", "204", "205"}:
            schemas = [c.get("schema") for kind, c in content.items() if is_json(kind)]
            if not content or any(schema in (None, {}, True) for schema in schemas):
                yield f"no-answer {name} {status}", "document what it returns"
            elif not name.startswith("GET "):
                continue
            elif any("array" in types(spec, schema) for schema in schemas):
                yield (
                    f"bare-list {name}",
                    "return an object with the list in it, or a next page can't be added",
                )
            elif (
                any(has_records(spec, schema) for schema in schemas)
                and not name.endswith("}")
                and not has_limit(spec, operation)
            ):
                yield f"whole-list {name}", "add a limit parameter with a maximum"
    if not documented:
        yield f"no-errors {name}", f"document its 4xx answers, as {PROBLEM}"


def check_money(
    spec: dict[str, Any], where: str, node: Any
) -> Iterator[tuple[str, str]]:
    """Look for money as a float in all schemas below a node, without following references."""
    if isinstance(node, list):
        for item in node:
            yield from check_money(spec, where, item)
    if not isinstance(node, dict):
        return
    fields = node.get("properties")
    for name, content in fields.items() if isinstance(fields, dict) else ():
        allowed = types(spec, content)
        # A Decimal in Pydantic takes a number or a string. That's fine: it isn't a float.
        if (
            MONEY.search(snake(name))
            and "number" in allowed
            and "string" not in allowed
        ):
            yield (
                f"number {where}.{name}",
                "send money as an integer in the smallest unit, or as a string",
            )
        yield from check_money(spec, f"{where}.{name}", content)
    for word, content in node.items():
        if word not in {"properties", "example", "examples", "default"}:
            yield from check_money(spec, where, content)


def lint(spec: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """Yield each finding as its name and what to do."""
    ids: dict[str, str] = {}
    for method, path, operation in operations(spec):
        name = f"{method} {path}"
        operation_id = operation.get("operationId")
        if not operation_id:
            yield f"no-id {name}", "give it an operationId; generated clients use it"
        elif operation_id in ids:
            yield f"same-id {name}", f"{ids[operation_id]} has the same operationId"
        else:
            ids[operation_id] = name
        security = operation.get("security", spec.get("security", []))
        if not security or {} in security:
            yield f"public {name}", "it needs no sign-in; add its security scheme"
        parameters = [resolve(spec, p) for p in operation["parameters"]]
        keys = [p for p in parameters if p.get("name", "").lower() == "idempotency-key"]
        if method == "POST" and not keys:
            yield (
                f"no-key {name}",
                "take an Idempotency-Key, or say why repeats are safe",
            )
        yield from check_answers(spec, name, operation)
        yield from check_money(spec, name, operation)
    for name, schema in spec.get("components", {}).get("schemas", {}).items():
        yield from check_money(spec, name, schema)


def run(*command: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CannotCheckError(f"Can't run {command[0]}: {exc}") from exc


def base_version(file: Path, base: str) -> str | None:
    """Return the file as it was where this branch left the base, or None if it's new."""
    start = run("git", "merge-base", "HEAD", base)
    if start.returncode:
        raise CannotCheckError(
            f"Can't find where this branch left {base}. In CI, fetch the full history."
        )
    commit = start.stdout.strip()
    folder = str(file.resolve().parent)
    listed = run("git", "-C", folder, "ls-tree", "--name-only", commit, file.name)
    if listed.returncode:
        raise CannotCheckError(f"Can't read {commit}: {listed.stderr.strip()}")
    if not listed.stdout.strip():
        return None
    shown = run("git", "-C", folder, "show", f"{commit}:./{file.name}")
    if shown.returncode:
        raise CannotCheckError(f"Can't read the old {file}: {shown.stderr.strip()}")
    return shown.stdout


def places(spec: dict[str, Any]) -> dict[str, str]:
    """Return each operation's name, by what identifies it: the names in {} don't matter."""
    webhooks = {f"webhook:{k}": v for k, v in spec.get("webhooks", {}).items()}
    names = [
        f"{method} {path}"
        for part in (spec, spec | {"paths": webhooks})
        for method, path, _ in operations(part)
    ]
    return {re.sub(r"\{[^}]*\}", "{}", name): name for name in names}


def breaking(file: Path, old: str) -> Iterator[tuple[str, str]]:
    """Yield what would break a client that works with the old version."""
    with tempfile.TemporaryDirectory() as folder:
        before, levels = Path(folder, "before.json"), Path(folder, "levels.txt")
        before.write_text(old, encoding="utf-8")
        levels.write_text("".join(f"{id_} err\n" for id_ in BREAKS), encoding="utf-8")
        result = run(
            *shlex.split(os.environ.get("OASDIFF") or "oasdiff"),
            *("breaking", str(before), str(file), "--format", "json"),
            *("--severity-levels", str(levels)),
        )
    try:
        if result.returncode:
            raise ValueError
        changes = json.loads(result.stdout)
        # oasdiff says nothing at all about an endpoint that goes after its sunset date.
        gone = places(json.loads(old))
        for place in places(load(file)):
            gone.pop(place, None)
        for change in changes:
            # A change to a shared part, such as a security scheme, has no path.
            where = f"{change.get('operation', '')} {change.get('path', '')}".strip()
            gone = {place: name for place, name in gone.items() if name != where}
            where = where or change.get("section", "contract")
            yield f"break {change['fingerprint']}", f"{where}: {change['text']}"
        for name in gone.values():
            yield f"gone {name}", "removed; make sure that its sunset date has passed"
    except (ValueError, KeyError, TypeError) as exc:
        raise CannotCheckError(f"oasdiff failed: {result.stderr.strip()}") from exc


def load(file: Path) -> Any:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CannotCheckError(f"Can't read {file} as JSON: {exc}") from exc


def check(file: Path, base: str, settings: Path) -> int:
    spec = load(file)
    if not (isinstance(spec, dict) and spec.get("openapi") and spec.get("paths")):
        raise CannotCheckError(f"{file} isn't an OpenAPI 3 file with paths")
    allowed = load(settings).get("allowed", {}) if settings.exists() else {}
    unexplained = [name for name, why in allowed.items() if not str(why or "").strip()]
    if unexplained:
        raise CannotCheckError(f"No reason given in {settings}: {unexplained}")

    findings = list(lint(spec))
    old = base_version(file, base)
    if old is None:
        findings.append(
            (f"new-file {file}", f"it isn't on {base}, so it wasn't compared")
        )
    else:
        findings += breaking(file, old)
    open_findings = [(name, todo) for name, todo in findings if name not in allowed]
    for name, todo in open_findings:
        print(f"[{name}] {todo}")
    # Not an error: an approved break stops showing up once it has been merged.
    for name in allowed.keys() - {name for name, _ in findings}:
        print(f"Not needed any more in {settings}: {name}")
    if open_findings:
        print(f"\n{len(open_findings)} to fix, or to explain in {settings}.")
        return 1
    print(f"{file}: OK")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--base", required=True, help="the released branch or tag")
    parser.add_argument("--settings", type=Path, default=Path("api-check.json"))
    options = parser.parse_args(arguments)
    try:
        return check(options.file, options.base, options.settings)
    except CannotCheckError as exc:
        print(f"Not checked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
