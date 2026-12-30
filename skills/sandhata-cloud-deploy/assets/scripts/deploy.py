#!/usr/bin/env python3
"""Deploy an image to Cloud Run in steps, and go back by itself if users get errors.

  python scripts/deploy.py deploy --project P --region R --service api --migrate-job api-migrate \\
      --image europe-west1-docker.pkg.dev/P/apps/api@sha256:...
  python scripts/deploy.py rollback --project P --region R --service api --to api-00041-abc

Deploy: run the migrations, start the new revision without traffic, check it at an address of its own if
it can be reached from here, then move traffic to it step by step. At each step it asks Cloud Monitoring
how many requests *to the new revision* failed. If anything goes wrong after traffic began to move, all
of it goes back to the revision that served before. The migrations stay: they have to suit the previous
release.

It acts as whoever `gcloud` is signed in as, who needs roles/run.developer and roles/monitoring.viewer.
For a service that asks for a login, put an identity token into IDENTITY_TOKEN.

In CI, start it with `exec`: a cancelled job signals the shell, which doesn't pass it on.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

TAG = "candidate"
MONITORING = "https://monitoring.googleapis.com"


class Failed(Exception):
    """A step didn't work. The message says which."""


class Service:
    def __init__(self, project: str, region: str, name: str) -> None:
        self.name = name
        self.project = project
        self.where = [f"--project={project}", f"--region={region}"]

    def gcloud(self, *args: str) -> str:
        command = ["gcloud", "run", *args, *self.where, "--quiet"]
        print("+", shlex.join(command), flush=True)
        done = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=False)
        if done.returncode:
            raise Failed(f"`gcloud run {' '.join(args[:3])}` failed")
        return done.stdout

    def describe(self) -> dict[str, Any]:
        described: dict[str, Any] = json.loads(
            self.gcloud("services", "describe", self.name, "--format=json")
        )
        return described

    def traffic(self) -> dict[str, int]:
        """Revision => percent, for those that have any."""
        shares: dict[str, int] = {}
        for target in self.describe()["status"].get("traffic", []):
            if target.get("percent"):
                name = target["revisionName"]
                shares[name] = shares.get(name, 0) + target["percent"]
        return shares

    def send(self, shares: dict[str, int]) -> None:
        split = ",".join(
            f"{name}={percent}" for name, percent in shares.items() if percent
        )
        self.gcloud("services", "update-traffic", self.name, f"--to-revisions={split}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect counts as a failure: a sign-in page isn't health."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def ask(url: str, token: str | None) -> tuple[int, bytes]:
    """Status and body of the answer. Status 0 if there is none."""
    if not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", url):
        raise Failed(f"{url} has to start with https://")
    request = urllib.request.Request(url)  # noqa: S310 - checked above
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.build_opener(NoRedirect).open(
            request, timeout=10
        ) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, b""
    except OSError as error:
        return 0, str(error).encode()


def check(url: str, tries: int = 10, wait: float = 3) -> None:
    """Ask until the answer is 200."""
    for attempt in range(tries):
        if attempt:
            time.sleep(wait)
        status, body = ask(url, os.environ.get("IDENTITY_TOKEN"))
        if status == 200:
            print(f"ok: {url}", flush=True)
            return
    problem = f"status {status}" if status else body.decode()
    raise Failed(f"{url} isn't healthy: {problem}")


def count_requests(service: Service, revision: str, since: str) -> dict[str, int]:
    """Status code => requests to this revision, from Cloud Monitoring. About 3 minutes late."""
    labels = {"service_name": service.name, "revision_name": revision}
    query = {
        "filter": 'metric.type="run.googleapis.com/request_count" AND '
        'resource.type="cloud_run_revision"'
        + "".join(f' AND resource.labels.{k}="{v}"' for k, v in labels.items()),
        "interval.startTime": since,
        "interval.endTime": now(),
        "view": "FULL",
    }
    url = f"{MONITORING}/v3/projects/{service.project}/timeSeries?{urllib.parse.urlencode(query)}"
    for attempt in range(3):
        if attempt:
            time.sleep(5)
        token = subprocess.run(
            ["gcloud", "auth", "print-access-token"],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        ).stdout.strip()
        status, body = ask(url, token)
        if token and status == 200:
            break
    else:
        raise Failed(f"can't read the errors of {revision}: status {status}")
    counts: dict[str, int] = {}
    for series in json.loads(body).get("timeSeries", []):
        code = series["metric"]["labels"]["response_code"]
        points = sum(int(point["value"]["int64Value"]) for point in series["points"])
        counts[code] = counts.get(code, 0) + points
    return counts


def check_errors(
    service: Service, revision: str, since: str, args: argparse.Namespace
) -> None:
    """Fail if too many requests to this revision ended in a 5xx, or if none reached it."""
    counts = count_requests(service, revision, since)
    total = sum(counts.values())
    bad = sum(count for code, count in counts.items() if code.startswith("5"))
    print(f"{revision}: {bad} of {total} requests failed", flush=True)
    if bad * 100 > total * args.max_errors:
        raise Failed(f"{bad} of {total} requests to {revision} failed")
    if not total and not (args.check or args.allow_no_requests):
        # Requests that no instance took aren't counted, so this can also be a complete failure.
        raise Failed(
            f"no request reached {revision}. For a quiet service, use --allow-no-requests, or --check"
        )


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def checks(args: argparse.Namespace) -> None:
    if args.public_url:
        check(args.public_url.rstrip("/") + args.health_path)
    if args.check and subprocess.run(shlex.split(args.check), check=False).returncode:
        raise Failed(f"the check `{args.check}` failed")


def can_check_tag(described: dict[str, Any], args: argparse.Namespace) -> bool:
    """Can a single revision be reached from here? Finds out before the migrations run."""
    notes = described["metadata"].get("annotations", {})
    closed = (
        notes.get("run.googleapis.com/ingress", "all") != "all"
        or notes.get("run.googleapis.com/default-url-disabled") == "true"
    )
    if args.tag_check == "never" or (args.tag_check == "auto" and closed):
        if not (args.error_check or args.public_url or args.check):
            raise Failed("nothing would check the new revision")
        print("The new revision isn't checked before it gets traffic.", flush=True)
        return False
    url = described["status"]["url"] + args.health_path
    status, _ = ask(url, os.environ.get("IDENTITY_TOKEN"))
    if status == 404:
        raise Failed(
            f"{url} isn't found: it's closed to you, or the release that runs now hasn't got this path. "
            "Use --health-path, or --tag-check never for the first deploy"
        )
    if status in (0, 401, 403):
        raise Failed(f"can't call {url} from here: status {status}. See IDENTITY_TOKEN")
    return True


def start_candidate(
    service: Service, args: argparse.Namespace, tag_check: bool, last: str
) -> str:
    """Start the new revision without traffic, check it, and return its name."""
    # Not with --tag here: gcloud would then write a revision name into the service, and the next change
    # by Terraform would send the same name again, which Cloud Run refuses.
    service.gcloud("deploy", service.name, f"--image={args.image}", "--no-traffic")
    status = service.describe()["status"]
    new: str = status["latestCreatedRevisionName"]
    if new == last:
        raise Failed("no new revision was made")
    if status.get("latestReadyRevisionName") != new:
        raise Failed(f"{new} isn't ready")
    if tag_check:
        service.gcloud(
            "services", "update-traffic", service.name, f"--update-tags={TAG}={new}"
        )
        targets = service.describe()["status"]["traffic"]
        tagged = [target for target in targets if target.get("tag") == TAG]
        if not tagged or tagged[0]["revisionName"] != new:
            raise Failed(f"{new} has no address of its own")
        check(tagged[0]["url"] + args.health_path)
    return new


def go_back(service: Service, old: str) -> None:
    # A second signal must not stop this half way.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    print(f"Going back to {old}.", flush=True)
    for attempt in range(3):
        if attempt:
            time.sleep(3)
        try:
            service.send({old: 100})
            if service.traffic() == {old: 100}:
                return
        except Failed as problem:
            print(problem, file=sys.stderr, flush=True)
    raise Failed("TRAFFIC MAY STILL REACH THE NEW REVISION. Roll back by hand")


def deploy(service: Service, args: argparse.Namespace) -> None:
    described = service.describe()
    before = service.traffic()
    if len(before) != 1:
        raise Failed(
            f"traffic is split: {before}. Finish that deploy or roll it back first"
        )
    (old,) = before
    tag_check = can_check_tag(described, args)

    if args.migrate_job:
        service.gcloud("jobs", "update", args.migrate_job, f"--image={args.image}")
        service.gcloud("jobs", "execute", args.migrate_job, "--wait")
    last = described["status"]["latestCreatedRevisionName"]
    new = start_candidate(service, args, tag_check, last)

    if tag_check and args.error_check:
        # Monitoring samples once a minute. The check above must not count as a user's request.
        time.sleep(90)
    if args.undo_file:
        args.undo_file.write_text(old, encoding="utf-8")
    since = now()
    try:
        for percent in args.steps:
            service.send({new: percent, old: 100 - percent})
            time.sleep(args.pause)
            checks(args)
            if args.error_check:
                check_errors(service, new, since, args)
        if service.traffic() != {new: 100}:
            raise Failed(
                "the traffic isn't where it should be. Is another deploy running?"
            )
    except BaseException:  # also when the job is cancelled
        go_back(service, old)
        forget(args)
        raise
    forget(args)
    undo = ["rollback", *service.where, f"--service={service.name}", f"--to={old}"]
    print(
        f"{new} serves all traffic. To go back:\n  python scripts/deploy.py {shlex.join(undo)}"
    )


def forget(args: argparse.Namespace) -> None:
    """The traffic is where it should be. The file stays only if this process is killed or can't go back."""
    if args.undo_file:
        args.undo_file.unlink()


def rollback(service: Service, args: argparse.Namespace) -> None:
    service.send({args.to: 100})
    if service.traffic() != {args.to: 100}:
        raise Failed("the traffic didn't move")
    checks(args)
    print(f"{args.to} serves all traffic.")


def by_digest(image: str) -> str:
    if not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise argparse.ArgumentTypeError("name the image by digest (...@sha256:...)")
    return image


def rising(text: str) -> list[int]:
    try:
        numbers = [int(number) for number in text.split(",")]
    except ValueError:
        numbers = []
    if (
        not numbers
        or numbers != sorted(set(numbers))
        or numbers[0] < 1
        or numbers[-1] != 100
    ):
        raise argparse.ArgumentTypeError(
            "use rising percentages up to 100, such as 10,50,100"
        )
    return numbers


def parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", required=True)
    common.add_argument("--region", required=True)
    common.add_argument("--service", required=True)
    common.add_argument("--health-path", default="/ready")
    common.add_argument(
        "--public-url",
        help="the address that users have, checked after each step. While traffic is split, the old "
        "revision may answer",
    )
    common.add_argument(
        "--check",
        help="a command that fails if something is wrong, run after each step",
    )
    new = commands.add_parser("deploy", parents=[common])
    new.add_argument("--image", required=True, type=by_digest)
    new.add_argument("--migrate-job", help="the Cloud Run job that runs the migrations")
    new.add_argument(
        "--steps", type=rising, default=[10, 50, 100], help="such as 10,50,100"
    )
    new.add_argument(
        "--pause",
        type=float,
        default=300,
        help="seconds at each step, then the checks. Monitoring is about 3 minutes late",
    )
    new.add_argument(
        "--tag-check",
        choices=["auto", "always", "never"],
        default="auto",
        help="check the revision at its own address first. auto: if the service is open to the internet",
    )
    new.add_argument(
        "--max-errors",
        type=float,
        default=2,
        help="percent of the new revision's requests that may fail",
    )
    new.add_argument(
        "--allow-no-requests",
        action="store_true",
        help="go on if nobody has used the new revision, such as in a test environment",
    )
    new.add_argument(
        "--no-error-check",
        dest="error_check",
        action="store_false",
        help="don't ask Cloud Monitoring",
    )
    new.add_argument(
        "--undo-file",
        type=Path,
        help="holds the old revision's name while traffic is moving, for a clean-up step",
    )
    old = commands.add_parser("rollback", parents=[common])
    old.add_argument(
        "--to", required=True, help="a name from `gcloud run revisions list`"
    )
    return parser.parse_args(argv)


def stop(number: int, frame: object) -> None:
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    args = parse(argv)
    # A cancelled CI job sends these. They have to reach the code that brings the traffic back.
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)  # Python leaves it off in a background process
    service = Service(args.project, args.region, args.service)
    try:
        (deploy if args.command == "deploy" else rollback)(service, args)
    except Failed as problem:
        print(f"FAILED: {problem}.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("FAILED: cancelled.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
