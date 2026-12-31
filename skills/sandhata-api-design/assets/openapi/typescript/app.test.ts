import { Writable } from "node:stream";
import { expect, test, vi } from "vitest";

import { buildApp, RefusedError } from "./app.ts";

const key = { "idempotency-key": "k" };
const good = { amount: 1, currency: "EUR" };
const create = { method: "POST", url: "/v1/invoices", headers: key } as const;
const json = { ...key, "content-type": "application/json" };

/** The app, and what it writes to its log. */
async function start() {
  const lines: string[] = [];
  const stream = new Writable({
    write(line, _encoding, done) {
      lines.push(String(line));
      done();
    },
  });
  return { app: await buildApp({ stream }), log: () => lines.join("") };
}

test.for([
  { name: "an unknown path", request: { url: "/nothing" }, status: 404 },
  { name: "another method", request: { method: "DELETE", url: "/v1/invoices" }, status: 404 },
  { name: "a URL that can't be read", request: { url: "/v1/%zzhunter2" }, status: 400 },
  { name: "a bad query", request: { url: "/v1/invoices?limit=hunter2" }, status: 400 },
  { name: "a limit that's too high", request: { url: "/v1/invoices?limit=101" }, status: 400 },
  {
    name: "a bad field",
    request: { ...create, payload: { ...good, amount: "hunter2" } },
    status: 400,
  },
  { name: "nothing to pay", request: { ...create, payload: { ...good, amount: 0 } }, status: 400 },
  { name: "no key", request: { ...create, headers: {}, payload: good }, status: 400 },
  {
    name: "an empty key",
    request: { ...create, headers: { "idempotency-key": "" }, payload: good },
    status: 400,
  },
  { name: "broken JSON", request: { ...create, headers: json, payload: "{hunter2" }, status: 400 },
  {
    name: "another content type",
    request: { ...create, headers: { ...key, "content-type": "text/csv" }, payload: "hunter2" },
    status: 415,
  },
  {
    name: "a body that's too large",
    request: { ...create, headers: json, payload: "9".repeat(2_000_000) },
    status: 413,
  },
] as const)("the documented error for $name", async ({ request, status }) => {
  const { app, log } = await start();
  const answer = await app.inject(request);
  expect(answer.statusCode).toBe(status);
  expect(String(answer.headers["content-type"])).toMatch(/^application\/problem\+json/);
  expect(Object.keys(answer.json()).sort()).toEqual(["request_id", "status", "title", "type"]);
  expect(answer.body).not.toMatch(/hunter2/);
  expect(log()).toContain(answer.json<{ request_id: string }>().request_id);
  expect(log()).not.toMatch(/hunter2|remoteAddress/);
});

test.for([
  { name: "a crash", error: new Error("hunter2"), status: 500 },
  {
    name: "a provider's refusal",
    error: Object.assign(new Error("hunter2"), { code: "api_key_expired", statusCode: 401 }),
    status: 500,
  },
  { name: "a provider that fails", error: new RefusedError(502, "hunter2"), status: 502 },
  { name: "our own refusal", error: new RefusedError(409, "hunter2"), status: 409 },
  { name: "an unusual status", error: new RefusedError(499, "hunter2"), status: 499 },
])("$name gives $status, and the log has its request ID", async ({ error, status }) => {
  const { app, log } = await start();
  app.get("/throws", () => {
    throw error;
  });
  const answer = await app.inject("/throws");
  expect(answer.statusCode).toBe(status);
  expect(answer.body).not.toMatch(/hunter2/);
  expect(log()).toContain(answer.json<{ request_id: string }>().request_id);
  expect(log()).toContain("hunter2"); // the cause
  expect(log().includes('"level":50')).toBe(status >= 500);
});

test("a provider's error is logged without the request that it carries", async () => {
  const { app, log } = await start();
  const request = { headers: { authorization: "Bearer hunter3" }, data: "hunter3" };
  app.get("/provider", () => {
    throw Object.assign(new Error("refused by provider"), { config: request, statusCode: 401 });
  });
  app.get("/object", () => {
    // eslint-disable-next-line @typescript-eslint/only-throw-error -- a library may do it
    throw request;
  });
  for (const url of ["/provider", "/object"]) {
    const answer = await app.inject(url);
    expect(answer.statusCode).toBe(500);
    expect(log()).toContain(answer.json<{ request_id: string }>().request_id);
  }
  expect(log()).toContain("refused by provider");
  expect(log()).not.toContain("hunter3");
});

test("the command prints the contract with every operation, and nothing else", async () => {
  const write = vi.spyOn(process.stdout, "write").mockReturnValue(true);
  await import("./openapi.ts");
  const printed = write.mock.calls.map(([text]) => String(text)).join("");
  write.mockRestore();
  // ADAPT: a route that the plugin missed isn't documented, and nothing else tells you.
  expect(JSON.parse(printed)).toMatchObject({ paths: { "/v1/invoices": { get: {}, post: {} } } });
});

test("a valid request works", async () => {
  const { app } = await start();
  const list = await app.inject("/v1/invoices");
  expect(list.json()).toEqual({ items: [], next_cursor: null });
  const answer = await app.inject({ ...create, payload: good });
  expect(answer.statusCode).toBe(201);
});
