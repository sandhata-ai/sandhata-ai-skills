# Changing an API that people use

**Whoever can't be updated together with the server is a client.** Our own web app has old tabs open during a deploy. A mobile app stays on phones for years. A customer's code changes when they have time.

## What breaks clients

| Change | Safe? | Why, and what to do |
|---|---|---|
| New endpoint | Yes | |
| New optional input | Yes | Leaving it out must do exactly what it did before |
| New required input | **No** | Make it optional with the old behaviour as default |
| New field in an answer | Yes, if clients ignore unknown fields | Say so in the documentation from the start. Check strict clients (`additionalProperties: false`, `extra="forbid"`) |
| Field removed or renamed | **No** | Send both, then retire the old one |
| Type or format changed, `null` where there was none | **No** | A new field |
| New value in a closed set of an answer | **Often** | Clients switch on it, and mobile apps crash on it. Tell them first, or send it only to those who ask |
| Value removed from an input, or a shorter limit | **No** | |
| Looser input | Yes | |
| Another status code or error `type` | **No** | Also from `200` to `201`, or `404` to `403` |
| Another default, sort order or page size | **No** | The check sees a default that's in the file, and not a sort order or one that's only in the code |
| Same field, new meaning (net instead of gross) | **No** | The worst one: nothing fails, and the numbers are wrong |
| New access check | **No** | Necessary if it closes a hole. Tell the clients, and do it anyway |
| Webhook: a field removed, another shape | **No** | As for an answer |
| Slower, or a lower rate limit | Can | Clients have time limits |

Tools find the changes in shape. Only a person finds the changes in meaning, so look for them in the review.

## Changing something anyway

As with a database (`sandhata-db-migrations`): add the new one, support both, move the clients, then remove the old one.

1. Add the new field or endpoint. Fill both. If the input has both and they disagree, refuse it.
2. Mark the old one `deprecated: true` in OpenAPI, and log its use per client, without personal data. For a field in an answer you can't see who reads it, so ask, or go by the client's version.
3. Tell the clients: what, why, what to do, until when. In answers, `Deprecation` (RFC 9745, `Deprecation: @1767225600`) says since when, `Sunset` (RFC 8594, an HTTP date) says until when, and `Link` points to the instructions. Most clients never look at headers, so write to them as well.
4. Wait until nobody uses it. Six to twelve months is usual for customers' code. The contract may say more.
5. Before the end, switch it off for an hour, announced. That finds those who didn't read the message.
6. Remove it, and answer `410` with the instructions.

**For mobile apps,** send the app's version from the first release, and build in a "please update" screen. Without these you can never retire anything.

## Versions

- Put `/v1` in the path from the start. It costs nothing, and it's visible in logs and routing.
- **A new version is the last resort.** You then run, fix and secure both for as long as the slowest client needs. Most changes can be made by adding.
- If it has to be, translate the old version into the new one at the edge, so that there's one implementation. A security fix goes into both.
- Webhooks have versions too. The version belongs to the endpoint's registration, and the customer changes it, not your deploy.

## The contract check

`check_api.py` looks at the committed OpenAPI file. It reports:

- **breaking changes** since this branch left the base, found by oasdiff, also for the `webhooks` part. It's stricter than oasdiff's default, which says nothing about a changed default, a renamed operation, an optional field removed from an answer, or an endpoint removed after it was marked as deprecated. When its sunset date has passed, you still get a `gone` finding, to confirm in the settings file;
- **house rules:** operations without an ID or without sign-in, a `POST` without an `Idempotency-Key`, answers without a schema, errors in another shape, lists without a maximum, and money as a float.

Each finding has a name in brackets. If it's meant to be there, add it with the reason:

```json
{
  "allowed": {
    "new-file openapi.json": "the first version of the contract",
    "public GET /health": "called by the load balancer, says nothing about us",
    "no-key POST /v1/customers/search": "only reads",
    "break 396840af46f8": "announced on 1 March, unused for 90 days according to the logs"
  }
}
```

An approved break isn't reported any more after the merge, and the check then says that its entry can go. A file that isn't on the base is a finding too: a moved file would otherwise pass without a comparison.

**What it can't see:** changes in meaning, defaults of the code, order and speed; and anything that the file doesn't say. That the file matches the code is a check of its own (`assets/workflows/api.yml`), and that the running service matches the file is a job for Schemathesis (`sandhata-test-automation`).

**The base is the main branch.** If main isn't in production yet, something added there last week shows as a break when you change it again. Explain it, or compare with the released tag: `--base v1.8.0`.
