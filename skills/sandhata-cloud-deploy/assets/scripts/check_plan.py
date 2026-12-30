#!/usr/bin/env python3
"""Stop a Terraform plan that deletes something, opens it to everyone or weakens its protection.

  terraform plan -out=tfplan
  terraform show -json tfplan | python scripts/check_plan.py --approved approved-changes.txt

To approve a finding, put what it says after STOP, and the reason, into the approvals file, in the same
pull request, so that a reviewer sees both:

  replaced google_sql_database_instance.old   # data copied to .main and checked, issue 123

Before an apply, it can also check that nothing has moved since the plan was approved. Terraform itself
notices only changes to its state, not a deploy or a change by hand, and would undo them:

  terraform show -json fresh-plan | python scripts/check_plan.py --same-as approved-plan.json

It knows Google Cloud resources, and it doesn't replace reading the plan. It sees only what the plan
says: most values that are known after apply aren't checked. It prints addresses, never values, because a
plan holds secrets.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

EVERYONE = {"allUsers", "allAuthenticatedUsers"}
ANYWHERE = {"0.0.0.0/0", "::/0"}
# Too much for one member of a whole project.
BROAD_ROLES = {
    "roles/owner",
    "roles/editor",
    "roles/iam.securityAdmin",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.serviceAccountKeyAdmin",
    "roles/iam.serviceAccountTokenCreator",
    "roles/iam.serviceAccountUser",
    "roles/iam.workloadIdentityPoolAdmin",
    "roles/resourcemanager.projectIamAdmin",
    "roles/secretmanager.admin",
    "roles/secretmanager.secretAccessor",
    "roles/storage.admin",
    "roles/storage.objectAdmin",
}
# Losing one of these loses nothing that an apply can't bring back.
HARMLESS_TO_DELETE = re.compile(
    r"_iam_(member|binding)$|^(null_resource|terraform_data|time_\w+)$"
)
# The same as in the module's variables.tf. MAX_TOKENS and TOKEN_TTL_SECONDS are fine.
SECRET_NAME = re.compile(
    r"(?i)(password|passwd|secret|token|credentials?|database_url"
    r"|(api|private|secret|access|signing|encryption|stripe)_?key)$"
)
PASSWORD_IN_URL = re.compile(r"://[^/\s:@]*:[^/\s@]+@")
# Setting => the value that protects. Backups and versioning are added in `protections`.
PROTECTIONS = {
    "deletion_protection": True,
    "deletion_protection_enabled": True,
    "delete_protection_state": "DELETE_PROTECTION_ENABLED",
    "force_destroy": False,
    "public_access_prevention": "enforced",
    "uniform_bucket_level_access": True,
}
# Kind of finding, what it says, and what it's about. The last is compared, and never printed.
Finding = tuple[str, str, str]


def walk(value: Any) -> Iterator[dict[str, Any]]:
    """Every block in a resource, however deep."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def access_risks(kind: str, values: dict[str, Any]) -> Iterator[Finding]:
    members = {str(name) for name in values.get("members") or [values.get("member")]}
    role = str(values.get("role"))
    for name in members & EVERYONE:
        yield "open", "gives access to everyone on the internet", name + role
    if re.search(r"_(project|folder|organization)_iam_", kind) and role in BROAD_ROLES:
        text = "gives a strong role over a whole project. Give it on the one resource"
        yield "access", text, role + str(sorted(members))
    if role == "roles/iam.workloadIdentityUser":
        if any(re.search(r"^principalSet:.*/\*$", name) for name in members):
            yield "access", "lets everybody in the pool become this account", ""
    if kind.endswith("_iam_policy"):
        policy = json.loads(values.get("policy_data") or "{}")
        for binding in policy.get("bindings", []):
            yield from access_risks(kind.replace("_iam_policy", "_iam_member"), binding)
        text = "replaces all access that was given elsewhere. Use _iam_member"
        yield "access", text, ""
    if kind == "google_project_iam_binding":
        text = "removes everybody else from this role in the project. Use _iam_member"
        yield "access", text, role


def secret_risks(kind: str, values: dict[str, Any], unknown: Any) -> Iterator[Finding]:
    if kind == "google_service_account_key":
        text = "creates a key that never expires. Use workload identity"
        yield "secret", text, ""
    if kind == "google_secret_manager_secret_version":
        if values.get("secret_data") or unknown.get("secret_data"):
            text = "writes a secret value into the state. Use secret_data_wo"
            yield "secret", text, ""
    if kind.startswith("google_cloud_run"):
        for block in walk(values):
            name, value = str(block.get("name")), str(block.get("value") or "")
            if not {"value_source", "value_from"} & set(block) or not value:
                continue
            if SECRET_NAME.search(name) or PASSWORD_IN_URL.search(value):
                text = (
                    "has a secret as plain text in the environment. Use Secret Manager"
                )
                yield "secret", text, name


def open_risks(kind: str, values: dict[str, Any], unknown: Any) -> Iterator[Finding]:
    if kind == "google_compute_firewall" and values.get("direction") != "EGRESS":
        if set(values.get("source_ranges") or []) & ANYWHERE:
            for rule in values.get("allow") or []:
                for port in rule.get("ports") or ["all"]:
                    about = f"{rule.get('protocol')} {port}"
                    yield "open", "lets the whole internet in", about
    if values.get("invoker_iam_disabled") is True:
        yield "open", "lets everyone call the service", ""
    for block in walk(values):
        networks = block.get("authorized_networks") or []
        if any(network.get("value") in ANYWHERE for network in networks):
            yield "open", "lets the whole internet reach the database", ""
    if kind == "google_iam_workload_identity_pool_provider":
        if not values.get("attribute_condition") and not unknown.get(
            "attribute_condition"
        ):
            yield "open", "has no condition on who may sign in", ""


def risks(kind: str, values: dict[str, Any], unknown: Any) -> set[Finding]:
    """What is dangerous about a resource with these values."""
    found = {*secret_risks(kind, values, unknown), *open_risks(kind, values, unknown)}
    return found | set(access_risks(kind, values)) if "_iam_" in kind else found


def protections(value: Any, path: str = "") -> set[str]:
    """The settings that protect the resource now, however deep they are."""
    found: set[str] = set()
    if isinstance(value, dict):
        for name, child in value.items():
            inside = f"{path}.{name}" if path else name
            if name in PROTECTIONS and child == PROTECTIONS[name]:
                found.add(inside)
            elif child is True and re.search(r"backup_config|versioning", path):
                found.add(inside)
            found |= protections(child, inside)
    elif isinstance(value, list):
        for child in value:
            found |= protections(child, path)
    return found


def unknown_names(value: Any) -> set[str]:
    """The settings that are known only after the apply."""
    return {
        name for block in walk(value) for name, child in block.items() if child is True
    }


def findings(resource: dict[str, Any]) -> set[Finding]:
    change, kind = resource["change"], resource["type"]
    actions = set(change["actions"])
    before, after = change.get("before") or {}, change.get("after") or {}
    unknown = change.get("after_unknown") or {}
    found: set[Finding] = set()
    if "delete" in actions and not HARMLESS_TO_DELETE.search(kind):
        if "create" in actions:
            found.add(("replaced", "is replaced: deleted and made again", ""))
        else:
            found.add(("deleted", "is deleted", ""))
    if "forget" in actions:
        text = "leaves Terraform's control, and goes on running"
        found.add(("forgotten", text, ""))
    if actions & {"create", "update"}:
        # Only what this change brings. What was there before has been decided already.
        found |= risks(kind, after, unknown) - (
            risks(kind, before, {}) if before else set()
        )
        condition = before.get("attribute_condition")
        if condition and after.get("attribute_condition") not in (None, "", condition):
            text = "changes the condition on who may sign in"
            found.add(("open", text, ""))
        for name in protections(before) - protections(after):
            if name.split(".")[-1] not in unknown_names(unknown):
                found.add(("unprotected", f"loses the protection {name}", ""))
        if not before and kind.startswith("google_sql_database_instance"):
            if after.get("deletion_protection") is False:
                text = "is created without protection from deletion"
                found.add(("unprotected", text, ""))
    return found


def problems(plan: dict[str, Any]) -> dict[tuple[str, str], set[str]]:
    """(Kind of finding, address) => what is wrong."""
    found: dict[tuple[str, str], set[str]] = {}
    for resource in plan.get("resource_changes", []):
        for kind, text, _ in findings(resource):
            found.setdefault((kind, resource["address"]), set()).add(text)
    return found


def moved(plan: dict[str, Any], approved: dict[str, Any]) -> list[str]:
    """Addresses whose planned change isn't the one that was approved."""
    fresh, old = (
        {
            resource["address"]: resource["change"]
            for resource in document.get("resource_changes", [])
            if resource["change"]["actions"] not in (["no-op"], ["read"])
        }
        for document in (plan, approved)
    )
    return sorted(name for name in {*fresh, *old} if fresh.get(name) != old.get(name))


def read_approvals(path: Path | None) -> set[tuple[str, str]]:
    approved: set[tuple[str, str]] = set()
    if path is None or not path.exists():
        return approved
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        finding, _, reason = line.partition(" #")
        kind, _, address = finding.strip().partition(" ")
        if not address or not reason.strip():
            raise SystemExit(f"{path}:{number}: write `kind address  # reason`.")
        approved.add((kind, address.strip()))
    return approved


def read_plan(text: str) -> dict[str, Any]:
    plan: dict[str, Any] = json.loads(text)
    if str(plan.get("format_version", "")).split(".")[0] != "1":
        raise SystemExit(
            "This isn't the output of `terraform show -json`, or its format is new."
        )
    if plan.get("errored") or plan.get("complete") is False:
        raise SystemExit("The plan failed or is incomplete.")
    return plan


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--approved",
        type=Path,
        help="file with approved findings and reasons. It may be missing",
    )
    parser.add_argument(
        "--refuse-unused",
        action="store_true",
        help="fail on approvals that match nothing. For pull requests, so that none stays behind",
    )
    parser.add_argument(
        "--same-as",
        type=Path,
        help="JSON of the approved plan: compare, and do no more",
    )
    args = parser.parse_args(argv)

    plan = read_plan(sys.stdin.read())
    if args.same_as:
        names = moved(plan, read_plan(args.same_as.read_text(encoding="utf-8")))
        for name in names:
            print(f"STOP: {name} has changed since the plan was approved. Plan again.")
        return int(bool(names))

    approved, found = read_approvals(args.approved), problems(plan)
    for (kind, address), texts in sorted(found.items()):
        word = "approved" if (kind, address) in approved else "STOP"
        print(f"{word}: {kind} {address}  # {', and '.join(sorted(texts))}")
    unused = sorted(approved - set(found))
    for kind, address in unused:
        word = "STOP" if args.refuse_unused else "note"
        print(f"{word}: the approval `{kind} {address}` isn't needed. Remove it.")
    changes = [r["change"]["actions"] for r in plan.get("resource_changes", [])]
    count = sum(actions not in (["no-op"], ["read"]) for actions in changes)
    print(f"{count} resources change. {len(found)} findings need approval.")
    return int(bool(set(found) - approved) or bool(unused and args.refuse_unused))


if __name__ == "__main__":
    sys.exit(main())
