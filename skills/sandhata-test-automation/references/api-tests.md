# API and contract tests

## Tools
Use the repo's test runner with a real HTTP client against the running app: `pytest` with `httpx`, Vitest with `fetch`, or Playwright's `request`, where browser tests already exist. An in-process client such as FastAPI's `TestClient` is fine for most cases, but it skips the web server, the proxy and real sockets.

## What to test for each endpoint

| Case | Expect |
|---|---|
| Valid request | Right status, right body, **and the change was saved** |
| Not signed in, expired or malformed token | 401, nothing changed |
| Signed in, wrong role | 403, nothing changed |
| **Another tenant's record** | 404 (or 403, whichever the API uses throughout), nothing changed |
| Another tenant's ID **inside the body, a filter or a nested object** | Refused, not silently used |
| Missing, wrong, extra and oversized fields | 4xx in the app's normal error shape, never a 500 |
| Same request twice, or at the same time | One effect, where the API promises that |
| List endpoints | Only this tenant's rows; page limits hold; order is stable |
| A dependency fails or is slow | The documented error, within the time limit, with no internals in it |

**Drive the auth cases from a table of all routes,** so that a new endpoint can't be forgotten: read the routes from the framework or the OpenAPI schema, and fail for any route that's neither tested nor on a short list of public ones.

```python
@pytest.mark.parametrize("route", protected_routes(app), ids=str)
def test_refuses_a_request_without_a_session(client, route):
    assert client.request(route.method, route.example_url).status_code == 401
```

## Checking against the schema
[Schemathesis](https://schemathesis.readthedocs.io/) reads the OpenAPI schema and sends valid and invalid requests to every operation. It's good at finding 500s, undocumented answers and endpoints that forget to check the token.

```bash
API_TEST_TOKEN=<token of a test user> uvx schemathesis@4.36.5 run http://127.0.0.1:8000/openapi.json
```

- **It creates, changes and deletes data.** Throwaway instance only. Copy `assets/schemathesis.toml`, and disable operations that reach people or cost money.
- **It finds missing sign-in only for operations that declare their security scheme in the schema.** An endpoint that forgot both looks public. That's why the table of routes above is still needed.
- It knows nothing about tenants. Write those tests yourself, starting from the template in `sandhata-access-control`.
- **Read the summary, not only the exit code.** If nearly everything returned 401 or 404, it tested little, and it still exits with 0. The template's `fail-on = ["missing_auth"]` turns the 401 case into a failure. Exit code 2 means it couldn't do its job.
- A failure can mean that the schema is wrong and not the code. For example, JSON Schema counts `1.0` as an integer and a strict parser doesn't. Fix whichever is wrong. Switch off a check only for one operation, with the reason.
- Record the seed it prints, so that a failure can be repeated with `--seed`.

## Contracts between services
- **One repo, or one team that deploys both together:** generate the client's types from the OpenAPI schema, fail CI when the committed schema is out of date, and stop there.
- **Separate teams or releases:** compare the new schema with the released one, and block breaking changes: a removed field, a new required input, a narrower type. `sandhata-api-design` has a check for CI that does this.
- **Many consumers with different needs:** consumer-driven contracts, such as Pact. It's only worth running its broker if both sides keep to it.
- A hand-written mock of another service goes out of date unnoticed. Check it against the real schema or a recorded response.

## Webhooks
**Receiving:** a valid signature; a wrong, missing or old one; the body changed after signing; the same event twice; events in the wrong order; an unknown event type. Sign the test payloads with a key made in the test.

**Sending:** point it at a local server that answers 200, 500 and not at all. Check the signature, the retries, that they stop, and that private network addresses are refused.

## Streams and WebSockets
Test the token check at connection and again when it expires, a client that disconnects half-way, a client that reads slowly, messages that are malformed or too big, and that one tenant never receives another's messages. Give every read a time limit, or a missing message hangs the suite.

## Data
- Build records with small factory functions that have sensible defaults, and state only what matters to the test.
- Run the real migrations on an empty database, once per run. Give each parallel worker its own database or schema.
- Generate keys, passwords and tokens in the test.
