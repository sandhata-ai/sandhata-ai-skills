# Designing an endpoint

The repository's own style comes first. Use this where it has none.

## Paths and methods

| Want to | Use | Answer |
|---|---|---|
| Read one | `GET /v1/invoices/{id}` | `200`, or `404` |
| List | `GET /v1/invoices?status=open&limit=50` | `200` with an object |
| Create | `POST /v1/invoices` | `201`, the new record, and `Location` |
| Replace, or create at a known ID | `PUT /v1/invoices/{id}` | `200` or `201` |
| Change some fields | `PATCH /v1/invoices/{id}` | `200` and the whole record |
| Remove | `DELETE /v1/invoices/{id}` | `204`. Decide what a second one gives, `204` or `404`, and keep to it |
| Do something that isn't a field | `POST /v1/invoices/{id}/refunds` | `201`, with a record of what was done |

- **Plural nouns, lower case, two levels at most.** `/customers/{id}/invoices` is fine; one more level is a filter.
- **An action usually has a noun.** "Refund" creates a refund, which has an ID, a state and a history. If there's really none, use `POST /v1/invoices/{id}/send`.
- **`GET` changes nothing.** Browsers, chat apps and mail scanners open links by themselves. An unsubscribe or "approve" link shows a page with a button.
- **Nothing secret or personal in a URL,** as it ends up in logs and histories. A search by email address or phone number is a `POST /v1/customers/search`.
- **The tenant comes from the sign-in,** not from the path or body (`sandhata-access-control`).

## Status codes

A client decides three things from them: did it work, is it my fault, and should I try again?

| Code | Meaning | Repeat? |
|---|---|---|
| `400` | Can't be read, or a header or cursor is wrong | No |
| `401` / `403` | Not signed in / signed in, but not allowed | No |
| `404` | Doesn't exist, or belongs to another tenant: the same answer for both | No |
| `409` | Conflicts with the current state: already refunded, or still running | Depends on the `type` |
| `412` / `428` | Changed since you read it / you must say which version you read | After reading again |
| `422` | Readable, but a value isn't valid | No |
| `429` | Too many, with `Retry-After` | Yes, later |
| `500` | Our mistake | With the same key |
| `502`, `503`, `504` | Something behind us, or overloaded, with `Retry-After` if known | With the same key |

A problem at a provider is a `502` or `503`, never the provider's own status passed on: its `401` means that *our* key is wrong, and our client would sign its user out. FastAPI answers `422` for all invalid input, and `problems.py` turns only header mistakes into `400`. Either is fine; mixing isn't.

## Errors

```json
{
  "type": "https://api.example.com/problems/already-refunded",
  "title": "This invoice was already refunded",
  "status": 409,
  "detail": "The refund was made on 3 March.",
  "request_id": "5f0c6b0e3c5f4d0e8a55d9f3b1a7c0de"
}
```

- **`type` is the contract,** and one per case that a client would handle differently. Texts can change, so clients mustn't compare them.
- For invalid input, list **all** the wrong fields at once, each with its name and a code. Don't repeat the value: it can be a password.
- `detail` helps the caller fix it. Stack traces, SQL, host names and a provider's messages belong in the log, under the same request ID.
- Make the request ID yourself. One from the client can be false or repeated. Keep the client's as a second field if it helps, and `traceparent` for tracing.
- **The order of middleware matters.** `CORSMiddleware` goes outside the error handling. Otherwise a browser app can't read a `500` or its request ID. `install` in `problems.py` says what comes before and after it.
- After the first byte of a stream has gone, the status can't change. Send an error event in the stream, and a clear end, so that a broken stream isn't taken for a complete one.

## Lists

```json
{ "items": [ … ], "next_cursor": "WyI0ZjUz…" }
```

- **A limit with a default and a maximum,** both documented.
- **Cursors, not page numbers,** for anything that grows. With `offset`, a row added at the front shows one row twice and a removed one hides one, and deep pages get slow. Page numbers are fine for a small admin table.
- **The order is total:** sort by the time *and* the ID, because two rows can have the same time. The index has the same columns, after the tenant.
- The cursor holds the sort values of the last row, **with microseconds.** JavaScript's `Date` cuts them off, so a cursor made there skips or repeats rows.
- A cursor is opaque to clients and worthless as protection. Bind its values as parameters, and always filter by tenant.
- **A total count is expensive** and out of date at once. Leave it out, or offer a rounded one on request.
- **Rows can appear behind the cursor.** `created_at` is set when a transaction starts, and it becomes visible when it commits. A client that syncs "everything since" misses it. For syncing, offer a list by change number or read again with an overlap of some minutes, and say so in the documentation.
- Filters and sort fields come from a fixed list. A free one is a way to slow queries, and to fields the caller mustn't see.

## Values

- **Money:** `{"amount": 1050, "currency": "EUR"}`, in the currency's smallest unit. Some have no cents and some have three digits. Never a float.
- **Time:** RFC 3339 in UTC, `2026-03-01T09:30:00Z`. A plain day (a birthday, a due date) is `2026-03-01`, without a time. For a future appointment, also send the time zone's name, since its rules can change.
- **IDs are strings,** also when they look like numbers. JavaScript rounds integers above 2^53.
- **Closed sets are text** (`"open"`), not numbers. Tell clients from the start that new ones will come, and what to do with an unknown one.
- **Null or absent:** always send every field, with `null` for "none".
- **Durations and sizes carry the unit in the name:** `timeout_seconds`, `size_bytes`.
- One case for names throughout, `snake_case` or `camelCase`.
- **Send only what's asked for.** List the output fields one by one. Returning the database row publishes the next column that someone adds.
- Refuse unknown input fields if you can start that way: a misspelt `amonut` is then an error, and not a silent default. Adding it later breaks clients.

## Updates

- `PATCH`: absent means "leave it", and `null` means "clear it" (JSON Merge Patch, RFC 7396). In Pydantic, tell them apart with `model_dump(exclude_unset=True)`. Lists are replaced whole.
- **Two people editing the same record:** send a version as `ETag`, take it back in `If-Match`, and put it into the update itself: `update … where id = %s and version = %s`. If no row changed, answer `412`. Reading first and comparing in the code leaves a gap between the two.
- **States change through the database too:** `update … set status = 'refunded' where id = %s and status = 'paid'`.
- Say which fields can't change, and refuse them. Don't ignore them.

## Long jobs, many at once, and files

- **More than a few seconds:** answer `202` with the address of a job, `GET /v1/exports/{id}`, with `status`, `result` and `error`. Its record is stored before you answer. Say how often to ask, or send a webhook at the end.
- **Many at once:** set a maximum. Decide between all-or-nothing and one result per item, and say which. For one result per item, answer `200` with each item's status, and give each a key of its own.
- **Files:** a short-lived signed URL to upload to storage, and then a call that confirms it. Check the size and the real type afterwards. Never trust the file name.

## Limits

- Limit each caller, by key or user, in a shared store. Answer `429` with `Retry-After` and the problem type.
- The `RateLimit` and `RateLimit-Policy` headers are still an IETF draft (version 12, November 2026), and their form has changed before. If you send them, call them informative.
- **Limits on size as well:** the body, the length of each text and list, and the depth. Document them. A limit added later breaks clients.
- Limit by cost if calls differ widely, for example the tokens of a language model.

## Is it HTTP at all?

HTTP with JSON is the default. Live audio or a two-way conversation needs a WebSocket; a stream in one direction, such as a model's answer, works with server-sent events. Internal work that nobody waits for goes on a queue. Choosing GraphQL or gRPC is a design decision: `sandhata-solution-design`.
