# Errors, logging, configuration and HTTP

The `UpstreamError`, configuration and HTTP client code below is tested against the templates in `assets/`.

## Errors

```ts
type Failure = "unreachable" | "status" | "malformed";

/** An upstream refused or couldn't complete a request. Never holds upstream text or a URL. */
export class UpstreamError extends Error {
  override readonly name = "UpstreamError";
  readonly kind: Failure;
  readonly status: number | undefined;

  constructor(kind: Failure, status?: number) {
    super(status === undefined ? `upstream ${kind}` : `upstream ${kind} ${status}`);
    this.kind = kind;
    this.status = status;
  }
}
```

- Add context with `new Error("load tenant", { cause: error })`. **Drop the cause when it could hold a credentialed URL, a token or upstream text:** `fetch` puts the whole URL, password included, in the message when the URL contains credentials.
- `instanceof` fails across two copies of a package and across a worker or an iframe. Where that can happen, match on a `kind` or `code` field.
- **Return a result instead of throwing** when failure is a normal outcome the caller must handle, such as a form that doesn't validate: `{ ok: true, value } | { ok: false, reason }`. Don't mix both styles in one function.
- Inside `try`, write `return await work()`. A plain `return work()` leaves the block before the promise rejects, so the `catch` never sees it.
- Handle errors in one place at the edge: the framework's error handler or a wrapper. It logs the detail with the request ID and returns the generic response.
- After an `uncaughtException` the process is in an unknown state. Log it and exit. Never install a handler that carries on.

## Logging

```ts
const log = pino();
log.level = config.LOG_LEVEL; // once the configuration has loaded
const requestLog = log.child({ requestId });
requestLog.info({ tenantId }, "sync started");
```

- Create the logger in `main.ts` and pass it in. A library takes one as an option, or logs nothing.
- Keep the message constant and put the values in the object, so logs can be grouped.
- Put the **request or call ID** on every line of a request path, with a child logger or `AsyncLocalStorage`.
- Never log a whole request, response, configuration or user object. Pick the fields. Pino's `redact` is a safety net for paths you know about, not a plan.
- `{ err: error }` logs the message, the stack, the cause and **every extra property** on the error. HTTP client errors often carry the request with its headers.

## Configuration and secrets

```ts
/** Holds a value that logs, templates and JSON show as REDACTED. */
export class Secret {
  readonly #value: string;

  constructor(value: string) {
    this.#value = value;
  }

  /** Returns the value. Call it only where the value is used. */
  reveal(): string {
    return this.#value;
  }

  toString(): string {
    return "REDACTED";
  }

  toJSON(): string {
    return "REDACTED";
  }

  [inspect.custom](): string {
    return "REDACTED";
  }
}

const Env = z.object({
  HOST: z.string().min(1).default("127.0.0.1"),
  PORT: z.coerce.number().int().min(1).max(65_535).default(8080),
  LOG_LEVEL: z.enum(["debug", "info", "warn", "error"]).default("info"),
  DATABASE_URL: z
    .string()
    .min(1)
    .transform((value) => new Secret(value)),
});

/** The service configuration, read once at startup. */
export type Config = z.infer<typeof Env>;

/** Reads the configuration, and names every missing or invalid variable at once. */
export function loadConfig(env: NodeJS.ProcessEnv): Config {
  const result = Env.safeParse(env);
  if (!result.success) {
    const names = result.error.issues.map((issue) => issue.path.join("."));
    throw new Error(`missing or invalid configuration: ${names.join(", ")}`);
  }
  return result.data;
}
```

`inspect` comes from `node:util`.

- `process.env` appears only in `main.ts`, which passes it in. Tests pass an object.
- `z.coerce.boolean()` turns the string `"false"` into `true`. Use `z.stringbool()`.
- Every variable has an entry in `.env.example` and in each environment's deploy config. Mention new ones in the PR.
- **Secrets never come from flags:** they show up in `ps` and shell history.
- `NEXT_PUBLIC_` and `VITE_` values are copied into the bundle **at build time**. They're public, and changing them needs a new build.

## HTTP clients

```ts
const response = await fetch(url, {
  signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
  redirect: "error", // never hand credentials to another host
});
if (!response.ok) {
  await response.body?.cancel();
  throw new UpstreamError("status", response.status);
}
```

- The timeout covers reading the body as well, as long as you read it with the same signal in force.
- **Cap what you read.** `response.json()` has no limit. Read the stream and stop when it's too long:

```ts
if (!response.body) return "";
const chunks: ReadableStream<Uint8Array> = response.body;
const decoder = new TextDecoder();
let size = 0;
let text = "";
for await (const chunk of chunks) {
  size += chunk.byteLength;
  if (size > MAX_BYTES) throw new UpstreamError("malformed");
  text += decoder.decode(chunk, { stream: true });
}
return text + decoder.decode();
```

- Parse the result with a schema. `as Tenant` on a response is a guess.
- Before a URL goes into a log or error, show only `url.origin` and `url.pathname`.
- Build query strings with `URLSearchParams`, and put `encodeURIComponent` around a value in a path.
- Retry with a limit, backoff and jitter, only for idempotent operations, and stop when the signal aborts. A retried payment or call needs an idempotency key.
- When the caller cancels, let the `AbortError` through. It isn't an upstream failure.

## HTTP servers

- Validate the body, the query and the path parameters with a schema before use. Limit the body size.
- Await everything a handler starts. An un-awaited rejection skips the framework's error handling and, by default, ends the process.
- Set security headers and an explicit CORS list. Never reflect the caller's origin with credentials allowed.
- On `SIGTERM`, stop accepting requests, finish the open ones and close the database pool, with a deadline (see `async.md`).

## Databases

- Use placeholders or the query builder. Never build SQL with a template string, except through a tag that binds the values.
- Scope every query to the tenant, on the server, from the session. Never from an ID in the request alone.
- Release a client in `finally`, and run a transaction on one client, not on the pool.
- `pg` returns `bigint` and `numeric` columns as strings, on purpose. Don't wrap them in `Number()` without checking the range.
