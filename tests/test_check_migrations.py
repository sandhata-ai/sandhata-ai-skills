"""Tests for the sandhata-db-migrations CI check, with stand-ins for Alembic and squawk."""

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-db-migrations/assets/scripts/check_migrations.py"
spec = importlib.util.spec_from_file_location("check_migrations", SCRIPT)
check = importlib.util.module_from_spec(spec)
sys.modules["check_migrations"] = check
spec.loader.exec_module(check)


def migration(revision, *parents):
    return check.Migration(f"{revision}.py", revision, parents)


ONE, TWO = migration("1"), migration("2", "1")


class CompareTests(unittest.TestCase):
    def assert_problem(self, words, base, ours):
        self.assertIn(words, "\n".join(check.compare(base, ours)))

    def test_accepts_a_line(self):
        self.assertEqual(check.compare([], [ONE, TWO]), [])
        self.assertEqual(check.compare([ONE], [ONE, TWO]), [])

    def test_names_the_new_parent_when_the_base_moved_on(self):
        self.assert_problem(
            "Set down_revision to '2'", [ONE, TWO], [ONE, migration("3", "1")]
        )

    def test_refuses_to_merge_what_has_not_shipped(self):
        ours = [ONE, TWO, migration("3", "1"), migration("4", "2", "3")]
        self.assert_problem("haven't both shipped", [ONE, TWO], ours)

    def test_accepts_a_merge_of_shipped_branches(self):
        base = [ONE, TWO, migration("3", "1")]
        self.assertEqual(check.compare(base, [*base, migration("4", "2", "3")]), [])

    def test_refuses_two_heads_a_repeated_revision_and_a_missing_parent(self):
        self.assert_problem(
            "more than one last", [ONE], [ONE, TWO, migration("3", "1")]
        )
        twice = check.Migration("other.py", "2", ("1",))
        self.assert_problem("same revision as 2.py", [ONE], [ONE, TWO, twice])
        self.assert_problem("doesn't exist", [ONE], [ONE, migration("3", "9")])


class ParseTests(unittest.TestCase):
    def test_reads_every_form(self):
        for source, parents in (
            ('revision = "2"\ndown_revision = None', ()),
            ('revision: str = "2"\ndown_revision: str | None = "1"', ("1",)),
            ('revision = "2"\ndown_revision = ("1", "3")', ("1", "3")),
        ):
            self.assertEqual(check.parse("x", source).parents, parents)
        self.assertIsNone(check.parse("x", "import os"))


class StatementTests(unittest.TestCase):
    def test_finds_changes_of_many_rows(self):
        for sql in (
            "update invoices set paid = true",
            "UPDATE\n    invoices\nSET paid = true",
            'update "Invoices" set paid = true',
            "update only billing.invoices set paid = true",
            "with x as (select 1) update invoices set paid = true",
            "do $$ begin update invoices set paid = true; end $$",
            "do $$ begin perform 1; delete from invoices; end $$",
            "delete from invoices",
            "create function f() returns int as 'select 1' language sql;\n"
            "update invoices set a = 1;\n"
            "create function g() returns int language sql as $$ select 1 $$",
            "merge into invoices using x on true when matched then delete",
            "-- it's fine\nupdate invoices set note = 'a; b'",
            "-- rows: 3\nupdate customers set a = 1;\nupdate invoices set paid = true",
        ):
            with self.subTest(sql):
                self.assertEqual(len(check.unsafe_statements(sql)), 1)

    def test_finds_statements_that_block(self):
        for sql in (
            "vacuum full invoices",
            "vacuum (analyze, full) invoices",
            "cluster invoices",
            "truncate invoices",
            "lock table invoices",
            "reindex table invoices",
            "refresh materialized view totals",
            "alter table invoices\n  attach partition p for values in (1)",
            "set lock_timeout = 0",
            "set lock_timeout = '0'",
            "set lock_timeout = 0 -- no limit",
            "set session lock_timeout to '0s'",
            "set local lock_timeout to default",
        ):
            with self.subTest(sql):
                self.assertEqual(len(check.unsafe_statements(sql)), 1)
                self.assertEqual(
                    check.unsafe_statements(f"-- blocks: empty table;\n\n{sql}"), []
                )

    def test_accepts_the_rest(self):
        for sql in (
            "UPDATE alembic_version SET version_num='2' WHERE alembic_version.version_num = '1'",
            "UPDATE ops.alembic_version SET version_num='2'",
            "-- rows: 3, a lookup table;\n\nupdate customers set a = 1",
            "-- rows: 3\n-- and why\nupdate customers set a = 1",
            "-- update invoices set paid = true",
            "comment on table t is 'please update invoices'",
            "select 1 from invoices for update skip locked",
            "select 1 from invoices for no key update of invoices",
            "alter table a add foreign key (b) references c on update cascade on delete set null",
            "insert into t values (1) on conflict (id) do update set a = 1",
            "create trigger t before insert or update on invoices execute function f()",
            "create trigger t before update of a on invoices execute function f()",
            "create policy p on invoices for update using (true)",
            "grant select, update on invoices to app",
            "create function f() returns trigger language plpgsql as $f$\n"
            "begin update invoices set a = 1; return new; end $f$",
            "reindex table concurrently invoices",
            "refresh materialized view concurrently totals",
            "set lock_timeout = '5s'",
            "alter table invoices add column truncate_at date",
        ):
            with self.subTest(sql):
                self.assertEqual(check.unsafe_statements(sql), [])

    def test_leaves_out_shipped_migrations(self):
        sql = "set x;\n-- Running upgrade 1 -> 2\n\na;\n-- Running upgrade 2, 3 -> 4\n\nb;\n"
        self.assertEqual(
            check.only_new(sql, {"4"}), "set x;\n-- Running upgrade 2, 3 -> 4\n\nb;\n"
        )


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.repo = Path(tmp.name)
        self.app = self.repo / "apps/api"  # not the top folder, as in many repositories
        (self.app / "alembic/versions").mkdir(parents=True)
        os.chdir(self.app)
        self.tool(
            "alembic_cmd", 'echo "$2" > start; cat printed.sql; exit "$(cat code)"'
        )
        self.tool("squawk", 'cat > linted.sql; exit "$(cat squawk_code)"')
        self.write("code", "0")
        self.write("squawk_code", "0")
        self.write("printed.sql", "")
        self.write(".gitignore", "*\n!alembic/versions/*.py\n!*/\n")
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def write(self, name, text):
        (self.app / name).write_text(text)

    def tool(self, name, body):
        self.write(name, f"#!/bin/sh\n{body}\n")
        (self.app / name).chmod(0o755)

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(
            ["git", *identity, "-c", "commit.gpgsign=false", *args],
            cwd=self.app,
            check=True,
        )

    def add(self, revision, *parents):
        text = f"revision = {revision!r}\ndown_revision = {parents or None!r}\n"
        self.write(f"alembic/versions/{revision}.py", text)

    def ship(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def check(self, code, words="", base="main"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            result = check.main(
                ["--base", base, "--alembic", "./alembic_cmd", "--squawk", "./squawk"]
            )
        self.assertIn(words, out.getvalue())
        self.assertEqual(result, code, out.getvalue())

    def test_the_first_migrations_in_a_repository(self):
        self.add("1")
        self.check(0)
        self.assertEqual((self.app / "start").read_text().strip(), "base:head")

    def test_a_new_migration_is_linted_from_the_last_shipped_one(self):
        self.add("1")
        self.ship()
        self.add("2", "1")
        self.check(0)
        self.assertEqual((self.app / "start").read_text().strip(), "1:head")
        self.write("squawk_code", "1")
        self.check(1)
        self.write("squawk_code", "0")
        self.write(
            "printed.sql", "-- Running upgrade 1 -> 2\n\ndelete from invoices;\n"
        )
        self.check(1, "row locks last")

    def test_a_shipped_migration_is_changed_or_removed(self):
        self.add("1")
        self.add("2", "1")
        self.ship()
        self.write(
            "alembic/versions/1.py", 'revision = "1"\ndown_revision = None\n# x\n'
        )
        self.check(1, "alembic/versions/1.py: was changed after it shipped")
        self.add("1")
        (self.app / "alembic/versions/2.py").unlink()
        self.check(1, "2.py: was removed after it shipped")

    def test_a_branch_behind_the_base_without_migrations_of_its_own(self):
        self.add("1")
        self.ship()
        self.git("checkout", "-q", "-b", "feature")
        self.git("checkout", "-q", "main")
        self.add("2", "1")
        self.ship()
        self.git("checkout", "-q", "feature")
        self.check(0, "No new migrations")

    def test_a_migration_that_cannot_be_printed(self):
        self.add("1")
        self.write("code", "1")
        self.check(1, "can't be printed as SQL")

    def test_no_migrations_and_an_unknown_base(self):
        self.check(1, "There are no migrations")
        with self.assertRaises(SystemExit) as raised:
            self.check(1, base="missing")
        self.assertIn("git rev-parse failed", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
