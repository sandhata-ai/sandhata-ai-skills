# Setting up the OpenAPI file

Read this when a repository has no OpenAPI file, or when the file is written by hand.

**Every repository that serves an HTTP API keeps an `openapi.json`, made from its code.** "Swagger" is the old name of the format, and today a set of tools for it. Use version 3.1. All the generators here can write it, and `@fastify/swagger` does so only if you set it, as the sample does. 3.2 is out, but the tools that read the file don't all know it yet.

What it costs: an afternoon to set up, then nothing for each change, because the types that the code needs anyway are the documentation. A file that people edit by hand is wrong within weeks, so don't start one.

## The five steps

1. **Generate it** with one command that needs no database, network or secret. If the app can't be built without them, move that work out of the constructor. That's the hardest part in an old service.
2. **Commit it** as `openapi.json`, so that reviewers see each change.
3. **Fail CI when it doesn't match the code:** generate it again and compare.
4. **Compare it with main** with `check_api.py`. `assets/workflows/api.yml` does steps 3 and 4.
5. **Test the error answers.** This is where generated files are wrong: see below.

| Stack | Generator | Command | Sample |
|---|---|---|---|
| Python, FastAPI | built in | `python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))'` | `assets/python/problems.py` |
| TypeScript, Fastify | `@fastify/swagger` with Zod schemas | `node openapi.ts` | `assets/openapi/typescript/` |
| Go, `net/http` | `huma` | `go run ./cmd/openapi` | `assets/openapi/go/` |
| Rust, axum | `utoipa` with `utoipa-axum` | `cargo run --bin openapi` | `assets/openapi/rust/` |

Each sample is a small service with two operations, the command, and tests. Copy the pattern, not the service. **Two things are only described:** the sign-in isn't checked (`sandhata-access-control`), and the idempotency key is required but not used (`repeats.md`). What to install:

```bash
npm install fastify @fastify/swagger fastify-type-provider-zod zod pino openapi-types
go get github.com/danielgtaylor/huma/v2
cargo add axum --features macros && cargo add utoipa --features axum_extras,uuid && cargo add utoipa-axum
cargo add uuid --features serde,v4 && cargo add tower-http --features catch-panic && cargo add tracing
```

**Another framework?** Keep it, and find the generator that reads its types or schemas: `@nestjs/swagger` for NestJS, `@hono/zod-openapi` for Hono, `zod-openapi` for Express or Next.js route handlers. We haven't tested these. Prefer one that also *checks* the input against the same definition. A generator that reads comments, as `swag` does for Go, can say anything.

**Leave `openapi.json` out of the formatter,** or its changes and the check in CI undo each other: `prettierignore` in `sandhata-typescript` has the line.

In the workflow, change the setup, the `paths` and the generate command:

```yaml
      - name: The committed contract matches the code
        run: |
          go run ./cmd/openapi > "$RUNNER_TEMP/now.json"
          diff openapi.json "$RUNNER_TEMP/now.json"
```

## What a generated file gets wrong

We ran all three samples, and compared what they answer with what the file says:

- **The default errors aren't the documented ones.** Fastify answers in its own JSON shape, and axum in plain text. Replace the error handler, and also what answers an unknown path, a method that isn't allowed, a URL that can't be read, and a crash. Each goes its own way in most frameworks: in Go a panic just closes the connection, and in axum a wrong method gets an empty answer.
- **Errors are missing from the file.** huma lists `422` and `500`, and not the `400`, `413` and `415` that it sends for a body. Add them.
- **A provider's error becomes ours.** Fastify answers with the `statusCode` of any error that has one, so an expired key at a provider tells *our* client `401`. The sample keeps the status only of Fastify's own errors and of its `RefusedError`.
- **An error after the answer has started** can't become a `500` any more. Close the connection, as the Go sample does. An error text after a `200` looks like success.
- **The request ID leads nowhere** if nothing logs it. The samples log each refusal and failure with the ID that the client gets. Mind what else gets logged: Fastify writes the full URL, the caller's address and every property of an error. With an HTTP client's error that includes our key to the provider. The sample leaves all of these out.
- **A refused value can come back in the answer.** huma and axum repeat what was sent, which may be a password. The samples leave it out, and test that.
- **Rust: the attributes only describe.** `maximum = 100` in utoipa checks nothing. Check it in the code. In Fastify and huma, the same definition does both.
- **Go: huma publishes its documentation and the file** at `/docs` and `/openapi.json` unless you switch them off, and adds a `$schema` field to answers.
- **Fastify: a route is missing from the file, without an error,** if it was registered before the plugin had loaded. That includes routes written below `register`. Put them in `after`, or in a plugin of their own.
- **Go: an empty list that was never made is sent as `null`,** also when the file says that it can't be. Write `[]Invoice{}`.
- **Null and absent:** say which one it is. In Rust, an `Option` counts as "may be absent" unless it's marked as required.

## The page with the documentation

Handy in development. In production, for an API that isn't public, switch it off or put it behind sign-in: it lists every endpoint. The committed file is enough for colleagues, and their editor shows it.

## An existing service without a file

Don't hold up an unrelated PR for this. Make it a task of its own: steps 1 to 3 first, with the service as it is. Then add `check_api.py`, and explain what's there today in `api-check.json`. Generating the file mustn't change an answer: compare a few real ones before and after, from a test environment.

Too large for one go? Start with the endpoints that other teams or customers use. Say in the file's description which ones are missing.

## Not HTTP requests and answers

- **WebSockets, queues and event streams:** AsyncAPI, or a versioned JSON Schema for each message.
- **GraphQL and gRPC** have a schema of their own. Commit it, and compare it with main in the same way.
- **Webhooks that we send** belong in the OpenAPI file, under `webhooks`.
- **A web app that only serves its own pages,** with server actions and no API for others, needs none.
