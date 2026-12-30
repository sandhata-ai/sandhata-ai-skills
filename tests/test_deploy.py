"""Tests for the sandhata-cloud-deploy script, with a stand-in for gcloud and a local web server."""

import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-cloud-deploy/assets/scripts/deploy.py"
spec = importlib.util.spec_from_file_location("deploy", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)
IMAGE = "example.invalid/apps/api@sha256:" + "a" * 64

# Behaves like gcloud, as far as the script uses it. Its state is a JSON file in FAKE_STATE.
GCLOUD = """#!PYTHON
import json, os, pathlib, sys
here = pathlib.Path(os.environ["FAKE_STATE"])
state = json.loads((here / "state.json").read_text())
args = sys.argv[1:]
with (here / "log").open("a") as log:
    log.write(" ".join(args) + "\\n")
flags = dict(a[2:].split("=", 1) for a in args if a.startswith("--") and "=" in a)
if any(text in " ".join(args) for text in state["fail"]):
    sys.exit("gcloud: refused")
if args[0] == "auth":
    print("token")
elif args[:2] == ["run", "deploy"]:
    if state["new"]:
        state["created"] = state["new"]
        state["ready"] = state["new"] if state["starts"] else state["ready"]
elif args[1:3] == ["services", "update-traffic"]:
    if "update-tags" in flags:
        state["tag"] = flags["update-tags"].split("=")[1] if state["tags"] else ""
    elif not state["stuck"]:
        pairs = (pair.split("=") for pair in flags["to-revisions"].split(","))
        state["traffic"] = {name: int(percent) for name, percent in pairs}
        state["stuck"] = "api-2" in state["traffic"] and state["sticks"]
elif args[1:3] == ["services", "describe"]:
    targets = [{"revisionName": n, "percent": p} for n, p in state["traffic"].items()]
    if state["tag"]:
        targets.append({"revisionName": state["tag"], "tag": "candidate", "url": state["url"] + "/tag"})
    print(json.dumps({
        "metadata": {"annotations": state["notes"]},
        "status": {
            "url": state["url"], "latestCreatedRevisionName": state["created"],
            "latestReadyRevisionName": state["ready"], "traffic": targets}}))
(here / "state.json").write_text(json.dumps(state))
""".replace("PYTHON", sys.executable)
OPEN = {"run.googleapis.com/ingress": "all"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/v3/"):
            self.server.queries.append(self.path)
            body = [
                {
                    "metric": {"labels": {"response_code": code}},
                    "points": [{"value": {"int64Value": str(count)}}],
                }
                for code, count in self.server.requests.items()
            ]
            body = json.dumps({"timeSeries": body} if body else {}).encode()
        else:
            self.server.seen.append((self.path, self.headers.get("Authorization")))
            body = b""
        status = self.server.answers.get(self.path.split("?")[0], 200)
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/signin")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class DeployTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One for all tests: macOS scans each new program, which takes a while.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.bin = tmp.name
        gcloud = Path(tmp.name) / "gcloud"
        gcloud.write_text(GCLOUD)
        gcloud.chmod(0o755)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.web = HTTPServer(("127.0.0.1", 0), Handler)
        self.web.answers, self.web.seen, self.web.queries = {}, [], []
        self.web.requests = {"200": 98, "404": 1, "500": 1}
        threading.Thread(
            target=self.web.serve_forever, args=(0.01,), daemon=True
        ).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.url = f"http://127.0.0.1:{self.web.server_port}"
        self.reset()
        self.undo = self.dir / "undo"
        self.sleep = lambda seconds: None
        for number in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        path = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_STATE": str(self.dir),
        }
        for patch in (
            mock.patch.dict(os.environ, path),
            mock.patch.object(script, "MONITORING", self.url),
            mock.patch.object(
                script.time, "sleep", lambda seconds: self.sleep(seconds)
            ),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("IDENTITY_TOKEN", None)

    def reset(self, **changes):
        (self.dir / "log").unlink(missing_ok=True)
        state = {
            "traffic": {"api-1": 100},
            "created": "api-1",
            "ready": "api-1",
            "new": "api-2",
            "starts": True,
            "tag": "",
            "tags": True,
            "stuck": False,
            "sticks": False,
            "url": self.url,
            "fail": [],
            "notes": OPEN,
        }
        (self.dir / "state.json").write_text(json.dumps({**state, **changes}))

    def arguments(self, command, *args):
        return [command, "--project=p", "--region=r", "--service=api", *args]

    def run_script(self, *args, code=0, says=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                result = script.main(self.arguments(*args))
            except SystemExit as error:
                result = error.code
        self.assertEqual(result, code, out.getvalue())
        self.assertIn(says, out.getvalue())

    def deploy(self, *args, **kwargs):
        self.run_script(
            "deploy", f"--image={IMAGE}", f"--undo-file={self.undo}", *args, **kwargs
        )

    def traffic(self):
        return json.loads((self.dir / "state.json").read_text())["traffic"]

    def calls(self, *words):
        path = self.dir / "log"
        lines = path.read_text().splitlines() if path.exists() else []
        return [line for line in lines if all(word in line for word in words)]

    def assert_went_back(self):
        self.assertEqual(self.traffic(), {"api-1": 100})
        self.assertFalse(self.undo.exists())

    def test_moves_traffic_in_steps_after_migration_and_check(self):
        self.deploy(
            "--migrate-job=api-migrate",
            f"--public-url={self.url}",
            says="rollback --project=p",
        )
        self.assertEqual(self.traffic(), {"api-2": 100})
        log = (self.dir / "log").read_text()
        order = [
            "jobs update",
            "jobs execute",
            "run deploy",
            "update-tags=candidate=api-2",
            "api-2=10,api-1=90",
            "api-2=50,api-1=50",
            "api-2=100",
        ]
        self.assertEqual(sorted(order, key=log.index), order)
        self.assertTrue(
            self.calls("jobs update", IMAGE)
            and self.calls("run deploy", IMAGE, "--no-traffic")
        )
        self.assertEqual(
            [path for path, _ in self.web.seen],
            ["/ready", "/tag/ready"] + ["/ready"] * 3,
        )
        self.assertEqual(len(self.web.queries), 3)
        self.assertIn("api-2", self.web.queries[0])
        self.assertFalse(self.undo.exists())

    def test_never_gives_the_revision_a_name(self):
        # Terraform would send the name again with other settings, and Cloud Run would refuse.
        self.deploy()
        self.assertEqual(self.calls("run deploy", "--tag"), [])

    def test_failed_migration_deploys_nothing(self):
        self.reset(fail=["jobs execute"])
        self.deploy(
            "--migrate-job=api-migrate", code=1, says="jobs execute api-migrate` failed"
        )
        self.assertEqual(self.calls("run deploy"), [])

    def test_unhealthy_revision_gets_no_traffic(self):
        for status in (503, 302, 204):  # a redirect may lead to a sign-in page
            self.reset()
            self.web.answers["/tag/ready"] = status
            self.deploy(code=1, says=f"status {status}")
            self.assertEqual(self.calls("to-revisions"), [])

    def test_revision_that_does_not_start_or_is_not_made(self):
        for changes, says in (
            ({"starts": False}, "api-2 isn't ready"),
            ({"new": ""}, "no new revision"),
            # Terraform changed a setting earlier: that revision isn't this deploy's.
            ({"new": "", "created": "api-tf", "ready": "api-tf"}, "no new revision"),
            ({"tags": False}, "no address of its own"),
        ):
            self.reset(**changes)
            self.deploy(code=1, says=says)
            self.assertEqual(self.calls("to-revisions"), [])

    def test_goes_back_when_the_new_revision_gives_errors(self):
        # The old revision answers the public address, so only the numbers of the new one show it.
        self.web.requests = {"200": 95, "500": 3, "503": 2}
        self.deploy(
            f"--public-url={self.url}", code=1, says="5 of 100 requests to api-2 failed"
        )
        self.assert_went_back()
        self.assertEqual(self.calls("api-2=50"), [])
        self.reset()
        self.deploy("--max-errors=5")

    def test_goes_back_when_nobody_reached_the_new_revision(self):
        self.web.requests = {}
        self.deploy(code=1, says="no request reached api-2")
        self.assert_went_back()
        for option in ("--allow-no-requests", "--check=true"):
            self.reset()
            self.deploy(option, says="serves all traffic")

    def test_its_own_check_does_not_count_as_a_request(self):
        waits = []
        self.sleep = waits.append
        self.deploy()
        self.assertEqual(waits, [90, 300, 300, 300])

    def test_asks_monitoring_again(self):
        path = "/v3/projects/p/timeSeries"
        self.web.answers[path] = 503
        self.sleep = lambda seconds: (
            self.web.answers.pop(path, None) if seconds == 5 else None
        )
        self.deploy(says="serves all traffic")

    def test_goes_back_when_it_cannot_read_the_errors(self):
        self.web.answers["/v3/projects/p/timeSeries"] = 403
        self.deploy(code=1, says="can't read the errors of api-2: status 403")
        self.assert_went_back()
        self.reset(fail=["print-access-token"])
        self.deploy(code=1, says="can't read the errors")

    def test_goes_back_when_another_check_fails(self):
        self.deploy("--check=false", code=1, says="the check `false` failed")
        self.assert_went_back()
        self.reset()
        self.deploy("--public-url=http://localhost:1", code=1, says="isn't healthy")
        self.assert_went_back()

    def test_notices_traffic_that_did_not_move(self):
        self.reset(stuck=True)
        self.deploy(code=1, says="the traffic isn't where it should be")
        self.run_script("rollback", "--to=api-0", code=1, says="didn't move")

    def test_tries_again_to_go_back_and_says_if_it_cannot(self):
        self.reset(fail=["api-2=50", "api-1=100"])
        self.deploy(code=1, says="Roll back by hand")
        self.assertEqual(len(self.calls("api-1=100")), 3)
        self.assertEqual(self.undo.read_text(), "api-1")  # for the clean-up step

    def test_does_not_believe_that_it_went_back(self):
        self.reset(sticks=True)
        self.deploy("--check=false", code=1, says="Roll back by hand")

    def test_other_ways_to_check(self):
        args = [f"--image={IMAGE}", "--steps=100", "--no-error-check"]
        self.run_script("deploy", *args, says="serves all traffic")
        self.assertEqual(self.web.queries, [])
        self.reset()
        self.run_script("deploy", *args, "--check=false", code=1, says="Going back")

    def test_goes_back_when_cancelled(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            self.reset()
            # Before and after traffic began to move.
            for moment, sent in ((90, 0), (300, 1)):
                self.reset()
                self.sleep = lambda seconds, number=number, moment=moment: (
                    os.kill(os.getpid(), number) if seconds == moment else None
                )
                self.deploy(code=1, says="cancelled")
                self.assert_went_back()
                self.assertEqual(len(self.calls("api-1=100")), sent)

    def test_goes_back_when_the_ci_job_is_cancelled(self):
        # A runner signals the shell of the step only, so the step has to use `exec`.
        step = self.dir / "step.sh"
        args = self.arguments(
            "deploy", f"--image={IMAGE}", "--pause=60", "--tag-check=never"
        )
        step.write_text(f"exec '{sys.executable}' '{SCRIPT}' {' '.join(args)}\n")
        with subprocess.Popen(
            ["bash", "-e", str(step)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ) as shell:
            deadline = time.monotonic() + 20
            while (
                self.traffic_or_none() != {"api-2": 10, "api-1": 90}
                and time.monotonic() < deadline
            ):
                threading.Event().wait(0.05)
            threading.Event().wait(0.3)
            shell.send_signal(signal.SIGINT)
            out, _ = shell.communicate(timeout=20)
        self.assertEqual(shell.returncode, 1, out)
        self.assertEqual(self.traffic(), {"api-1": 100})

    def traffic_or_none(self):
        try:
            return self.traffic()
        except json.JSONDecodeError:  # just being written
            return None

    def test_refuses_to_start_while_traffic_is_split(self):
        self.reset(traffic={"api-1": 90, "api-0": 10})
        self.deploy(code=1, says="traffic is split")
        self.assertEqual(self.calls("run deploy"), [])

    def test_service_that_cannot_be_reached_from_here(self):
        for notes in (
            {"run.googleapis.com/ingress": "internal"},
            {"run.googleapis.com/default-url-disabled": "true"},
        ):
            self.reset(notes=notes)
            self.deploy(says="isn't checked before it gets traffic")
            self.assertEqual(self.web.seen, [])
            self.reset(notes=notes)
            self.deploy(
                "--no-error-check",
                "--migrate-job=m",
                code=1,
                says="nothing would check",
            )
            self.assertEqual(self.calls("jobs"), [])
        self.deploy("--tag-check=always")
        self.assertEqual(len(self.web.seen), 2)

    def test_finds_out_before_the_migration_that_it_may_not_call(self):
        for status, says in ((403, "See IDENTITY_TOKEN"), (404, "--health-path")):
            self.web.answers["/ready"] = status
            self.deploy("--migrate-job=m", code=1, says=says)
            self.assertEqual(self.calls("jobs"), [])

    def test_a_broken_release_can_be_replaced(self):
        self.web.answers["/ready"] = 500
        self.deploy()

    def test_sends_the_identity_token(self):
        with mock.patch.dict(os.environ, IDENTITY_TOKEN="example"):
            self.deploy()
        self.assertEqual(
            self.web.seen,
            [("/ready", "Bearer example"), ("/tag/ready", "Bearer example")],
        )

    def test_rollback(self):
        self.reset(traffic={"api-2": 100})
        self.run_script(
            "rollback",
            "--to=api-1",
            f"--public-url={self.url}",
            says="api-1 serves all",
        )
        self.assertEqual(self.traffic(), {"api-1": 100})

    def test_refuses_unsafe_arguments(self):
        for args, says in (
            (["--image=example.invalid/api:latest"], "by digest"),
            ([f"--image={IMAGE}", "--steps=50"], "rising percentages"),
            ([f"--image={IMAGE}", "--steps=50,10"], "rising percentages"),
            ([f"--image={IMAGE}", "--steps=x"], "rising percentages"),
        ):
            self.run_script("deploy", *args, code=2, says=says)
        self.run_script(
            "rollback", "--to=api-1", "--public-url=file:///etc", code=1, says="https"
        )


if __name__ == "__main__":
    unittest.main()
