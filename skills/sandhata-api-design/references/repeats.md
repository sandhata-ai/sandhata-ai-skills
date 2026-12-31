# Repeats: ours, and other people's

A client sends a request, the server does the work, and the connection drops. The client can't tell that from a request that never arrived. It must send it again, so the server must recognise it.

Repeats also come from a double click, a proxy or library that retries by itself, a queue that delivers twice, and a worker that died after the work and before it said so.

## Which way?

1. **It repeats by nature:** set a state (`PUT`), delete by ID, "mark as read". Nothing to build.
2. **The data says it's the same:** one invoice per order, one booking per slot. A **unique constraint** protects against every route to a duplicate, and an application's check doesn't. Return the existing record.
3. **Neither:** two payments of 10 euros can both be meant. Only the client knows, so it sends an `Idempotency-Key`.

If there's a rule in the data, have the constraint even if there's a key as well. The key stops the same request; the constraint also stops two different ones.

## The key

- **One key per action of the user,** made when the form opens or the job is created, not in the code that sends the request. A new key at each attempt protects nothing, and that's the usual mistake. Store it before sending if the client can crash.
- The header is an IETF draft (version 09, November 2026), widely used for years. The draft writes the value in quotes. Accept both.
- **The key belongs to a caller.** Look it up with the tenant, the caller and the operation. Otherwise someone else's key returns someone else's answer.
- **The same key with other content is a mistake:** `422`. Compare a hash of what the client sent. Leave out the defaults that your code adds: a deploy with a new optional field would otherwise turn a repeat into "other content".
- **While the first is still running:** `409` with `Retry-After`.
- **Keep the answer** for longer than any client retries: a week in the template, then delete it. Document that. It holds what the answer held, so it's personal data too.
- **Errors aren't kept.** If nothing was done, the next try may work. A request that the client has corrected is a new one, with a new key. `idempotency-key-reused` is the exception: it means the first one may have been carried out, so look before you send anything.
- The access check runs again on every repeat.

## One transaction, or it doesn't work

These all have a gap:

| Design | What goes wrong |
|---|---|
| Look for the key, do the work, store the key | Two at once both find nothing |
| Store the key first, commit, do the work | After a crash the key is there and the work isn't. Every repeat is told "running" or "done" |
| Key in Redis, change in the database | Either can fail alone |
| Work in the database, then the answer in a separate transaction | Crash in between: the repeat does it again |

`idempotency.py` puts the lock, the change and the stored answer in **one transaction** of the same database. After a crash all three are gone, and the repeat starts afresh. Return the answer after the commit, so open the transaction in the handler: a FastAPI dependency with `yield` can end after the answer has gone.

It needs read committed, Postgres's default. With a stricter level, a repeat can fail with a unique violation. That's safe: nothing is done twice.

## When something outside is involved

A payment, an email or a call to another service can't be rolled back. **Don't hold a transaction open for it either:** a slow provider would then use up all the connections.

1. In a transaction with the key: store the order as `pending`, with the provider's key (`provider_key()`), and commit.
2. Call the provider with that key.
3. Store the result.
4. A job looks for orders that have been `pending` for some minutes. It asks the provider for the state, or repeats the call with the same key.

Answer the client `202` or `201` with `"status": "pending"` if step 2 can be slow. If the provider has no keys, send your own ID as its reference, and search for it before you repeat. If it can't do that either, a person decides: **never retry a payment blindly.** Check how long the provider keeps its keys. Some forget them after a day.

## Calling other people's APIs

- **Time limits:** one for connecting (a few seconds), one for reading, and one for the whole call. Many libraries wait for ever by default, and a read limit starts again at each byte.
- **Your limit is shorter than your caller's.** Otherwise you go on working for someone who has gone.
- **Can the call be repeated,** by its nature or with the same key? Then retry time-outs, dropped connections, `429` and `5xx`. If not, retry only what surely wasn't carried out: a refused connection or a `429`. After a time-out or a `504` the work may be done. Never retry other `4xx`.
- Three attempts in a request, more in a job. Double the wait each time, **with randomness,** or all clients come back in the same second. Respect `Retry-After`.
- **Retry in one layer.** Three layers with three attempts each make 27 calls, just when the provider is overloaded. Check what the SDK already does.
- After many failures in a row, stop calling for a while and answer at once. Decide what the user then sees.
- **Limit how many calls run at the same time,** and share the provider's rate limit between tenants, so that one can't use it up.
- **Check the answer** like any input: its status, type and size, and only the fields you use. Ignore unknown fields and unknown values, or their next release stops you.
- Wrap it in one small client of your own: one place for the key, limits, retries, logs without personal data, and the test double.
- Record which version of the API you use, and who gets its announcements. A person's mailbox isn't enough.
- Tests run against a stand-in made from the provider's documentation or test mode. It must also time out, answer `429`, and do the work without answering.

## Finding out what happened

Something was charged, sent or created twice. Find out before you fix, and before you send anything again.

1. **Collect both records:** times, request IDs, idempotency keys, caller, address, and which instance.
2. **Compare the keys.**
   - Same key: the server is at fault. See the table above, and check that the operation uses keys at all.
   - Different keys, same content, a few seconds apart: the client makes a new key at each attempt, or the user clicked twice.
   - No keys: look for a retry in a library, proxy, queue or load balancer. Their logs show the second attempt. The gap often equals someone's time limit.
   - Only one request came in: the repeat is inside. A worker took the job twice, because its lease was shorter than the work, or two schedulers ran.
3. **Count the others.** Search for the same pattern over the past months. One report usually means more.
4. **Repair with the user's approval:** refunds and messages to customers are their decision. Write down what would be done, for whom, and how much.
5. **Fix the cause, add a test that sends it twice at once,** and add the constraint, if the data has a rule.
