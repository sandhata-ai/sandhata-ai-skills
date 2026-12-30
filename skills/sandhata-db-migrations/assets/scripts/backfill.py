#!/usr/bin/env python3
"""Fill a new column in small steps, while the service keeps running.

  python scripts/backfill.py --dry-run
  python scripts/backfill.py --size 1000 --pause 0.1

Run it after the release that writes the new column for every new row. It can stop at any time:
start it again and it goes on, because it skips rows that are done. Exits with 1 if any are left.
"""

import argparse
import os
import re
import sys
import time
from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

LOCAL = {"localhost", "127.0.0.1", "::1"}
START = (
    0  # ADAPT: lower than every key. For a uuid: "00000000-0000-0000-0000-000000000000"
)
# ADAPT: the table, the key and the change. Keep `status is null`: it makes repeating harmless, and
# never overwrites what the service has written meanwhile.
STEP = "select id from invoices where id > %(after)s order by id limit %(size)s"
FILL = """
    update invoices set status = case when paid then 'paid' else 'open' end
    where id > %(after)s and id <= %(upto)s and status is null
"""
LEFT = "select count(*) from invoices where status is null"


def checked_url() -> str:
    """Read the address that env.py uses, with the same check. Never print it: it has a password."""
    url = re.sub(
        r"^postgresql\+\w+:", "postgresql:", os.environ["MIGRATION_DATABASE_URL"]
    )
    try:
        parts = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        raise SystemExit("MIGRATION_DATABASE_URL isn't a Postgres address.") from None
    host = parts.get("host")
    if {"hostaddr", "service"} & set(parts) or {"PGHOSTADDR", "PGSERVICE"} & set(
        os.environ
    ):
        raise SystemExit(
            "Put the host in the address itself, so that it can be checked."
        )
    if not host:
        raise SystemExit("MIGRATION_DATABASE_URL has to name the host.")
    if host not in LOCAL and os.environ.get("MIGRATE_ALLOW_HOST") != host:
        raise SystemExit(
            f"Refusing to change {host}. To allow it, set MIGRATE_ALLOW_HOST."
        )
    return url


def backfill(
    conn: psycopg.Connection[Any], size: int, pause: float, after: Any = START
) -> int:
    """Fill every row, and return how many were changed. `conn` must be in autocommit mode."""
    changed = 0
    while True:
        # Each step commits by itself, so its row locks last for milliseconds.
        with conn.transaction():
            keys = conn.execute(STEP, {"after": after, "size": size}).fetchall()
            if not keys:
                return changed
            upto = keys[-1][0]
            changed += conn.execute(FILL, {"after": after, "upto": upto}).rowcount
        print(f"done up to {upto}, {changed} rows changed", flush=True)
        after = upto
        time.sleep(pause)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="only count the rows to fill"
    )
    parser.add_argument("--size", type=int, default=1000, help="rows per step")
    parser.add_argument(
        "--pause", type=float, default=0.1, help="seconds between steps"
    )
    args = parser.parse_args(argv)

    with psycopg.connect(checked_url(), autocommit=True) as conn:
        print("database:", conn.info.dbname, "on", conn.info.host)
        conn.execute("set lock_timeout = '5s'")
        conn.execute(
            "set row_security = off"
        )  # an error, where policies would hide rows
        if not args.dry_run:
            backfill(conn, args.size, args.pause)
        row = conn.execute(LEFT).fetchone()
    left = row[0] if row else 0
    print(f"{left} rows to fill")
    return 1 if left and not args.dry_run else 0


if __name__ == "__main__":
    sys.exit(main())
