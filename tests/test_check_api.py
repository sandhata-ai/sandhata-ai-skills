"""Tests for the sandhata-api-design contract check, with a stand-in for oasdiff."""

import contextlib
import copy
import importlib.util
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sandhata-api-design/assets/scripts/check_api.py"
spec = importlib.util.spec_from_file_location("check_api", SCRIPT)
api = importlib.util.module_from_spec(spec)
sys.modules["check_api"] = api
spec.loader.exec_module(api)

ERRORS = {"4XX": {"description": "x", "content": {api.PROBLEM: {"schema": {}}}}}
LIMIT = {"name": "limit", "in": "query", "schema": {"type": "integer", "maximum": 100}}
KEY = {"name": "Idempotency-Key", "in": "header", "schema": {"type": "string"}}


def answer(schema):
    return {"description": "x", "content": {"application/json": {"schema": schema}}}


GOOD = {
    "openapi": "3.1.0",
    "security": [{"bearer": []}],
    "paths": {
        "/v1/invoices": {
            "get": {
                "operationId": "invoices.list",
                "parameters": [{"$ref": "#/components/parameters/limit"}],
                "responses": ERRORS
                | {"200": answer({"$ref": "#/components/schemas/Page"})},
            },
            "post": {
                "operationId": "invoices.create",
                "parameters": [KEY],
                "responses": ERRORS
                | {"201": answer({"$ref": "#/components/schemas/Invoice"})},
            },
        },
        "/v1/invoices/{id}": {
            "parameters": [{"name": "id", "in": "path"}],
            "get": {
                "operationId": "invoices.get",
                "responses": ERRORS
                | {"200": answer({"$ref": "#/components/schemas/Invoice"})},
            },
        },
    },
    "components": {
        "parameters": {"limit": LIMIT},
        "schemas": {
            "Page": {
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {"$ref": "#/components/schemas/Invoice"},
                    }
                }
            },
            "Invoice": {
                "properties": {
                    "amount": {"type": "integer"},
                    "lines": {"type": "array", "items": {"type": "object"}},
                }
            },
        },
    },
}


class LintTests(unittest.TestCase):
    def names(self, change):
        doc = copy.deepcopy(GOOD)
        paths = doc["paths"]["/v1/invoices"]
        change(doc, paths["get"], paths["post"])
        return [name for name, _ in api.lint(doc)]

    def test_accepts_a_good_contract(self):
        self.assertEqual(self.names(lambda doc, get, post: None), [])

    def test_operation_ids(self):
        self.assertEqual(
            self.names(lambda d, g, p: g.pop("operationId")),
            ["no-id GET /v1/invoices"],
        )
        self.assertEqual(
            self.names(lambda d, g, p: p.update(operationId="invoices.list")),
            ["same-id POST /v1/invoices"],
        )

    def test_public_operations(self):
        for security in ([], [{}], [{"bearer": []}, {}]):
            self.assertEqual(
                self.names(lambda d, g, p, s=security: g.update(security=s)),
                ["public GET /v1/invoices"],
            )
        self.assertEqual(len(self.names(lambda d, g, p: d.pop("security"))), 3)

    def test_posts_take_a_key(self):
        self.assertEqual(
            self.names(lambda d, g, p: p.pop("parameters")),
            ["no-key POST /v1/invoices"],
        )

    def test_errors_have_one_shape(self):
        self.assertEqual(
            self.names(lambda d, g, p: g["responses"].pop("4XX")),
            ["no-errors GET /v1/invoices"],
        )
        self.assertEqual(
            self.names(lambda d, g, p: g["responses"].update({"422": answer({})})),
            ["error-shape GET /v1/invoices 422"],
        )
        default = {"default": ERRORS["4XX"], "204": {"description": "x"}}
        self.assertEqual(self.names(lambda d, g, p: g.update(responses=default)), [])

    def test_lists(self):
        for schema in (
            {"type": "array"},
            {"type": ["array", "null"]},
            {"anyOf": [{"type": "array"}, {"type": "null"}]},
        ):
            self.assertEqual(
                self.names(
                    lambda d, g, p, s=schema: g["responses"].update({"200": answer(s)})
                ),
                ["bare-list GET /v1/invoices"],
            )
        charset = {"application/json; charset=utf-8": {"schema": {"type": "array"}}}
        self.assertEqual(
            self.names(lambda d, g, p: g["responses"]["200"].update(content=charset)),
            ["bare-list GET /v1/invoices"],
        )

    def test_limits(self):
        def with_parameter(**limit):
            limit = {"name": "limit", "in": "query"} | limit
            return self.names(lambda d, g, p: g.update(parameters=[limit]))

        whole = ["whole-list GET /v1/invoices"]
        self.assertEqual(self.names(lambda d, g, p: g.update(parameters=[])), whole)
        self.assertEqual(with_parameter(), whole)
        words = {"type": "integer", "description": "maximum rows"}
        self.assertEqual(with_parameter(schema=words), whole)
        self.assertEqual(with_parameter(schema={"exclusiveMaximum": 101}), [])
        either = {"anyOf": [{"type": "integer", "maximum": 9}, {"type": "null"}]}
        self.assertEqual(with_parameter(name="pageSize", schema=either), [])
        cursor = {"name": "cursor", "in": "query"}
        self.assertEqual(
            self.names(lambda d, g, p: g.update(parameters=[cursor, LIMIT])), []
        )

    def test_lists_inside_other_schemas(self):
        def answer_with(items):
            page = {"allOf": [{"properties": {"found": {"items": items}}}]}
            return self.names(
                lambda d, g, p: g.update(
                    parameters=[], responses=ERRORS | {"200": answer(page)}
                )
            )

        self.assertEqual(answer_with({"type": "string"}), [])
        self.assertEqual(
            answer_with({"properties": {}}), ["whole-list GET /v1/invoices"]
        )

    def test_answers_are_documented(self):
        for content in ({}, {"content": {"application/json": {"schema": {}}}}):
            self.assertEqual(
                self.names(
                    lambda d, g, p, c=content: p["responses"].update({"201": c})
                ),
                ["no-answer POST /v1/invoices 201"],
            )
        file = {"content": {"text/csv": {}}}
        self.assertEqual(
            self.names(lambda d, g, p: g["responses"].update({"200": file})), []
        )

    def test_answers_without_a_body(self):
        for method in ("head", "options"):
            contract = copy.deepcopy(GOOD)
            contract["paths"]["/v1/invoices"][method] = {
                "operationId": method,
                "responses": {"200": {"description": "x"}},
            }
            self.assertEqual(list(api.lint(contract)), [])

    def test_money(self):
        number = {"anyOf": [{"type": "number"}, {"type": "null"}]}
        nested = {"properties": {"unitPrice": number, "ratio": number}}
        found = self.names(
            lambda d, g, p: d["components"]["schemas"].update(
                New={"properties": {"amount_due": number, "line": nested}}
            )
        )
        self.assertEqual(found, ["number New.amount_due", "number New.line.unitPrice"])

    def test_money_in_other_places(self):
        price = {"properties": {"price": {"type": "number"}}}
        body = {"content": {"application/json": {"schema": {"items": price}}}}
        self.assertEqual(
            self.names(lambda d, g, p: p.update(requestBody=body)),
            ["number POST /v1/invoices.price"],
        )
        decimal = {"anyOf": [{"type": "number"}, {"type": "string"}]}
        fine = {
            "properties": {"price": decimal},
            "example": {"properties": {"price": {"type": "number"}}},
        }
        self.assertEqual(
            self.names(lambda d, g, p: d["components"]["schemas"].update(New=fine)), []
        )

    def test_unusual_but_valid_files(self):
        schemas = {
            "Pet": {"oneOf": [{"$ref": "#/components/schemas/Cat"}]},
            "Cat": {"allOf": [{"$ref": "#/components/schemas/Pet"}], "type": "object"},
            "Any": True,
            "Second": {"$ref": "#/components/schemas/Pet/oneOf/0"},
            "Total": {"properties": {"total": {"$ref": "#/components/schemas/Any"}}},
        }

        def change(d, g, p):
            d["components"]["schemas"].update(schemas)
            pets = {"properties": {"pets": {"$ref": "#/components/schemas/Second"}}}
            p["responses"]["201"] = answer(pets)
            g["responses"]["200"] = answer(pets)

        self.assertEqual(self.names(change), [])

    def test_references_that_cannot_be_followed(self):
        for ref in (
            "other.json#/Page",
            "#/components/schemas/Loop",
            "#/components/schemas/Nothing",
            "#/security/7",
        ):
            doc = copy.deepcopy(GOOD)
            doc["components"]["schemas"]["Loop"] = {"$ref": ref}
            doc["components"]["schemas"]["Page"] = {"$ref": ref}
            with self.assertRaises(api.CannotCheckError):
                list(api.lint(doc))


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("tag", "empty")
        self.file = Path("api/openapi.json")
        self.file.parent.mkdir()
        self.file.write_text(json.dumps(GOOD))
        self.git("add", ".")
        self.git("commit", "-q", "-m", "contract")
        self.oasdiff("[]")

    def git(self, *words):
        who = ["-c", "user.name=T", "-c", "user.email=t@example.test"]
        subprocess.run(["git", *who, *words], check=True, capture_output=True)

    def oasdiff(self, output, code=0):
        fake = Path("fake.py")
        fake.write_text(
            "import sys, pathlib\n"
            "before = pathlib.Path(sys.argv[2]).read_text()\n"
            "pathlib.Path('seen.txt').write_text(before + ' '.join(sys.argv))\n"
            f"print({output!r}); sys.exit({code})\n"
        )
        patch = mock.patch.dict(os.environ, OASDIFF=f"{sys.executable} fake.py")
        patch.start()
        self.addCleanup(patch.stop)

    def check(self, *words, base="main"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = api.main([str(self.file), "--base", base, *words])
        return code, out.getvalue()

    def allow(self, text):
        Path("api-check.json").write_text(json.dumps({"allowed": text}))

    def test_a_good_file(self):
        self.assertEqual(self.check(), (0, "api/openapi.json: OK\n"))
        seen = Path("seen.txt").read_text()
        self.assertTrue(seen.startswith(json.dumps(GOOD)))
        self.assertIn("--severity-levels", seen)

    def test_a_new_file_has_nothing_to_break(self):
        code, out = self.check(base="empty")
        self.assertEqual(code, 1)
        self.assertIn("[new-file api/openapi.json]", out)
        self.allow({"new-file api/openapi.json": "the first version"})
        self.assertEqual(self.check(base="empty")[0], 0)
        self.assertFalse(Path("seen.txt").exists())

    def test_a_break_fails_until_it_is_explained(self):
        change = {"operation": "GET", "path": "/a", "text": "gone", "fingerprint": "f1"}
        self.oasdiff(json.dumps([change]))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[break f1] GET /a: gone", out)
        self.allow({"break f1": "no client uses it: see the access log"})
        self.assertEqual(self.check()[0], 0)

    def test_a_break_in_a_shared_part_is_readable(self):
        change = {"section": "components", "text": "type changed", "fingerprint": "f2"}
        self.oasdiff(json.dumps([change]))
        self.assertIn("[break f2] components: type changed", self.check()[1])

    def test_what_oasdiff_keeps_quiet_about_is_found(self):
        old = copy.deepcopy(GOOD)
        old["webhooks"] = {"paid": {"post": {}}, "sent": {"post": {}}}
        old["paths"]["/v1/old/{a}"] = {"get": {}}
        new = copy.deepcopy(GOOD)
        new["webhooks"] = {"sent": {"post": {}}}
        new["paths"]["/v1/invoices/{number}"] = new["paths"].pop("/v1/invoices/{id}")
        Path("new.json").write_text(json.dumps(new), encoding="utf-8")
        reported = {"operation": "GET", "path": "/v1/old/{a}", "text": "x"}
        for output, expected in (
            ([], ["gone GET /v1/old/{a}", "gone POST webhook:paid"]),
            ([reported | {"fingerprint": "f"}], ["break f", "gone POST webhook:paid"]),
        ):
            done = subprocess.CompletedProcess([], 0, json.dumps(output), "")
            with mock.patch.object(api, "run", return_value=done):
                found = list(api.breaking(Path("new.json"), json.dumps(old)))
            self.assertEqual([name for name, _ in found], expected)

    def test_an_old_exception_is_only_mentioned(self):
        self.allow({"public GET /old": "why"})
        code, out = self.check()
        self.assertEqual(code, 0)
        self.assertIn("Not needed any more", out)

    def test_an_exception_needs_a_reason(self):
        self.allow({"public GET /health": " "})
        self.assertEqual(self.check()[0], 2)

    def test_it_never_passes_when_it_could_not_check(self):
        self.assertEqual(self.check(base="no-such-branch")[0], 2)
        for output, code in (("[]", 102), ("oops", 0), ('[{"id": 1}]', 0)):
            self.oasdiff(output, code)
            self.assertEqual(self.check()[0], 2, output)
        with mock.patch.dict(os.environ, OASDIFF="/no/such/program"):
            self.assertEqual(self.check()[0], 2)
        for text in ("openapi: 3.1.0", "[]", '{"openapi": "3.1.0", "paths": {}}'):
            self.file.write_text(text)
            self.assertEqual(self.check()[0], 2, text)

    def test_it_runs_as_a_program(self):
        with (
            mock.patch.object(
                sys, "argv", ["check_api.py", "none.json", "--base", "main"]
            ),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as caught,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(caught.exception.code, 2)

    def test_git_that_fails_half_way(self):
        real = api.run
        for word in ("ls-tree", "show"):

            def fail(*command, stop=word):
                if stop in command:
                    return subprocess.CompletedProcess(command, 1, "", "broken")
                return real(*command)

            with mock.patch.object(api, "run", fail):
                self.assertEqual(self.check()[0], 2)


if __name__ == "__main__":
    unittest.main()
