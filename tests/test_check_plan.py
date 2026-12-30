"""Tests for the sandhata-cloud-deploy check of Terraform plans."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-cloud-deploy/assets/scripts/check_plan.py"
spec = importlib.util.spec_from_file_location("check_plan", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

SQL = "google_sql_database_instance"
RUN = "google_cloud_run_v2_service"
ALLOW = [{"protocol": "tcp", "ports": ["22"]}]


def change(kind, actions, before=None, after=None):
    values = {"actions": actions, "before": before, "after": after}
    return {"address": f"{kind}.x", "type": kind, "change": values}


def create(kind, **after):
    return change(kind, ["create"], None, after)


def env(name, value):
    entry = {"name": name, "value": value, "value_source": []}
    return {"template": [{"containers": [{"env": [entry]}]}]}


def backup(**settings):
    return {"settings": [{"backup_configuration": [settings]}]}


def firewall(*ports):
    allow = [{"protocol": "tcp", "ports": list(ports)}]
    return {"allow": allow, "source_ranges": ["0.0.0.0/0"], "direction": "INGRESS"}


def update(kind, before, after):
    return change(kind, ["update"], before, after)


def policy(member):
    return json.dumps(
        {"bindings": [{"role": "roles/storage.objectViewer", "members": [member]}]}
    )


POOL = "google_iam_workload_identity_pool_provider"
EVERY_REPO = "principalSet://iam.googleapis.com/projects/1/locations/global/workloadIdentityPools/github/*"
BUCKET = "google_storage_bucket"
UNKNOWN = create("google_secret_manager_secret_version")
UNKNOWN["change"]["after_unknown"] = {"secret_data": True}
V1 = [
    {
        "spec": [
            {
                "containers": [
                    {"env": [{"name": "TOKEN", "value": "example", "value_from": []}]}
                ]
            }
        ]
    }
]

# (kind, words): change
DANGEROUS = {
    ("deleted", "is deleted"): change(SQL, ["delete"], {"name": "x"}),
    ("replaced", "deleted and made again"): change(SQL, ["delete", "create"], {}, {}),
    ("replaced", "made again"): change(SQL, ["create", "delete"], {}, {}),
    ("forgotten", "leaves Terraform's control"): change(SQL, ["forget"], {}),
    ("open", "everyone on the internet"): create(
        f"{RUN}_iam_member", member="allUsers", role="roles/run.invoker"
    ),
    ("open", "gives access to everyone"): create(
        f"{BUCKET}_iam_binding", members=["allAuthenticatedUsers"]
    ),
    ("access", "strong role"): create(
        "google_project_iam_member", member="user:a", role="roles/editor"
    ),
    ("access", "over a whole project"): create(
        "google_project_iam_member", member="user:a", role="roles/storage.admin"
    ),
    ("access", "everybody in the pool"): create(
        "google_service_account_iam_member",
        member=EVERY_REPO,
        role="roles/iam.workloadIdentityUser",
    ),
    ("access", "removes everybody else"): create(
        "google_project_iam_binding", members=["user:a"], role="roles/viewer"
    ),
    ("access", "replaces all access"): create(
        "google_project_iam_policy", policy_data="{}"
    ),
    ("secret", "never expires"): create("google_service_account_key"),
    ("secret", "into the state"): create(
        "google_secret_manager_secret_version", secret_data="example"
    ),
    ("secret", "Use secret_data_wo"): UNKNOWN,
    ("secret", "secret as plain text"): create(RUN, **env("DB_PASSWORD", "example")),
    ("secret", "as plain text in"): create("google_cloud_run_service", template=V1),
    ("secret", "plain text"): create(
        RUN, **env("QUEUE", "amqp://user:example@queue.invalid")
    ),
    ("open", "whole internet in"): create("google_compute_firewall", **firewall("22")),
    # Open already, and now a little more.
    ("open", "the whole internet in"): update(
        "google_compute_firewall", firewall("443"), firewall("443", "22")
    ),
    ("open", "call the service"): create(RUN, invoker_iam_disabled=True),
    ("open", "reach the database"): create(
        SQL,
        settings=[
            {"ip_configuration": [{"authorized_networks": [{"value": "0.0.0.0/0"}]}]}
        ],
    ),
    ("open", "access to everyone on"): update(
        f"{BUCKET}_iam_policy",
        {"policy_data": policy("user:a")},
        {"policy_data": policy("allUsers")},
    ),
    ("open", "changes the condition"): update(
        POOL, {"attribute_condition": "x"}, {"attribute_condition": "true"}
    ),
    ("open", "no condition"): update(
        POOL, {"attribute_condition": "x"}, {"attribute_condition": ""}
    ),
    ("unprotected", "protection deletion_protection"): update(
        SQL, {"deletion_protection": True}, {"deletion_protection": False}
    ),
    ("unprotected", "created without protection"): create(
        SQL, deletion_protection=False
    ),
    ("unprotected", "settings.deletion_protection_enabled"): update(
        SQL,
        {"settings": [{"deletion_protection_enabled": True}]},
        {"settings": [{"deletion_protection_enabled": False}]},
    ),
    ("unprotected", "delete_protection_state"): update(
        "google_firestore_database",
        {"delete_protection_state": "DELETE_PROTECTION_ENABLED"},
        {"delete_protection_state": "DELETE_PROTECTION_DISABLED"},
    ),
    ("unprotected", "force_destroy"): update(
        BUCKET, {"force_destroy": False}, {"force_destroy": True}
    ),
    ("unprotected", "versioning.enabled"): update(
        BUCKET,
        {"versioning": [{"enabled": True}]},
        {"versioning": [{"enabled": False}]},
    ),
    ("unprotected", "backup_configuration.enabled"): update(
        SQL, backup(enabled=True), backup(enabled=False)
    ),
    ("unprotected", "point_in_time"): update(
        SQL, backup(point_in_time_recovery_enabled=True), {"settings": []}
    ),
}
SOON_KNOWN = update(SQL, {"deletion_protection": True}, {})
SOON_KNOWN["change"]["after_unknown"] = {"deletion_protection": True}
FINE = [
    change(
        SQL, ["no-op"], {"deletion_protection": False}, {"deletion_protection": False}
    ),
    change("google_project_iam_member", ["delete"], {"role": "roles/viewer"}),
    change("terraform_data", ["delete", "create"], {}, {}),
    create(
        f"{RUN}_iam_member",
        member="serviceAccount:web@example",
        role="roles/run.invoker",
    ),
    create(
        "google_secret_manager_secret_iam_member",
        member="user:a",
        role="roles/secretmanager.secretAccessor",
    ),
    create(
        "google_secret_manager_secret_version",
        secret_data=None,
        secret_data_wo_version=1,
    ),
    create("google_compute_firewall", allow=ALLOW, source_ranges=["10.0.0.0/8"]),
    create(
        "google_compute_firewall",
        allow=ALLOW,
        source_ranges=["0.0.0.0/0"],
        direction="EGRESS",
    ),
    create(RUN, **env("LOG_LEVEL", "info"), invoker_iam_disabled=False),
    create(RUN, **env("MAX_TOKENS", "4096")),
    create(RUN, **env("TOKEN_TTL_SECONDS", "60")),
    create(RUN, **env("DB_PASSWORD", "")),
    create(POOL, attribute_condition="x"),
    create(SQL, deletion_protection=True),
    SOON_KNOWN,
    # Public before, and still: this change didn't do it.
    update(RUN, {"invoker_iam_disabled": True}, {"invoker_iam_disabled": True}),
]


class CheckPlanTests(unittest.TestCase):
    def check(self, changes, *args, approvals=None, same_as=None, **plan):
        document = {"format_version": "1.2", "resource_changes": changes, **plan}
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            if approvals is not None:
                path.write_text(approvals)
                args = (*args, f"--approved={path}")
            if same_as is not None:
                path.write_text(
                    json.dumps({"format_version": "1.2", "resource_changes": same_as})
                )
                args = (*args, f"--same-as={path}")
            with (
                contextlib.redirect_stdout(out),
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(document))),
            ):
                code = check.main(args)
        return code, out.getvalue()

    def test_stops_dangerous_changes(self):
        for (kind, words), planned in DANGEROUS.items():
            with self.subTest(words):
                code, out = self.check([planned])
                self.assertEqual(code, 1)
                self.assertIn(f"STOP: {kind} {planned['address']}", out)
                self.assertIn(words, out)
                self.assertNotIn("example", out)  # never the values

    def test_accepts_ordinary_changes(self):
        for planned in FINE:
            with self.subTest(planned):
                self.assertEqual(self.check([planned])[0], 0)

    def test_approvals(self):
        deletion = change(SQL, ["delete"], {})
        approvals = f"# comment\n\ndeleted {SQL}.x  # moved, issue 1\n"
        code, out = self.check([deletion], "--refuse-unused", approvals=approvals)
        self.assertEqual(code, 0)
        self.assertIn(f"approved: deleted {SQL}.x", out)
        # An approval of one thing isn't an approval of another at the same address.
        opened = create(SQL, deletion_protection=False)
        self.assertEqual(self.check([opened], approvals=approvals)[0], 1)

    def test_approvals_for_keys_with_a_hash(self):
        deletion = {**change(SQL, ["delete"], {}), "address": 'x.y["a#b"]'}
        self.assertEqual(
            self.check([deletion], approvals='deleted x.y["a#b"] # why\n')[0], 0
        )

    def test_an_approval_needs_a_kind_and_a_reason(self):
        for line in (f"deleted {SQL}.x", f"deleted {SQL}.x #", f"{SQL}.x # why"):
            with self.assertRaisesRegex(SystemExit, "1: write `kind address"):
                self.check([], approvals=line)

    def test_unused_approvals(self):
        self.assertEqual(self.check([], approvals="deleted a.b # why\n")[0], 0)
        self.assertEqual(
            self.check([], "--refuse-unused", approvals="deleted a.b # why\n")[0], 1
        )

    def test_the_approvals_file_may_be_missing(self):
        self.assertEqual(
            self.check([], "--approved=/no/such/file", "--refuse-unused")[0], 0
        )

    def test_finds_what_moved_since_the_approval(self):
        approved = update(
            RUN, {"image": "3", "ingress": "a"}, {"image": "3", "ingress": "b"}
        )
        deployed = update(
            RUN, {"image": "4", "ingress": "a"}, {"image": "4", "ingress": "b"}
        )
        quiet = change(SQL, ["no-op"], {"size": 1}, {"size": 1})
        self.assertEqual(self.check([approved, quiet], same_as=[approved])[0], 0)
        for fresh in ([deployed], []):
            code, out = self.check(fresh, same_as=[approved])
            self.assertEqual(code, 1)
            self.assertIn(f"STOP: {RUN}.x has changed since", out)

    def test_refuses_what_is_not_a_whole_plan(self):
        for plan in ({"format_version": "2.0"}, {"errored": True}, {"complete": False}):
            with self.assertRaises(SystemExit):
                self.check([], **plan)


if __name__ == "__main__":
    unittest.main()
