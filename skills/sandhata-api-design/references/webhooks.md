# Webhooks

## Receiving

**Check, store, answer, then work.** `webhooks_in.py` does this.

1. **Read the raw bytes, up to a limit.** Parsing and writing the JSON again changes spaces and numbers, and then no signature matches. Some frameworks parse first, so get the raw body explicitly.
2. **Check the signature** with the provider's library, or that of [Standard Webhooks](https://www.standardwebhooks.com/) if the provider follows it. Otherwise: HMAC over exactly what its documentation says, compared in constant time.
3. **Refuse old ones** (five minutes is usual), if the time is part of what's signed. GitHub, for example, signs only the body: there, only the stored ID stops a replay, and that ID isn't signed.
4. **Store the event, unique by source and event ID.** Then answer `2xx`. If storing fails, answer `5xx`, so that the provider sends it again. Never answer `2xx` for something you haven't saved.
5. **Work from the store,** with retries, and an alert when one is given up. Count the attempt *before* the work. Otherwise an event that kills its worker is first in the queue for ever.

Why not work at once? Providers wait 5 to 30 seconds, count a slow answer as a failure and send it again. After many failures they switch the endpoint off, and then *all* events are missing.

- **No signature, no endpoint.** A secret in the URL ends up in logs. A list of addresses is an extra, not a replacement. If a provider has nothing, take the event only as a hint, and fetch the state from its API with your own key.
- **Never switch the check off** for tests or development. Sign the test events with a test secret.
- **Fail closed:** no secret configured means that everything is refused, and startup should stop.
- **Two secrets during a rotation,** both accepted, then the old one removed. After a leak, remove the old one at once.
- **The tenant comes from our own record** of the provider's account or object ID, never from a field in the payload.
- An unknown event type is stored and skipped, not an error: providers add new ones.

### Order, repeats and gaps

- **Order isn't guaranteed.** `updated` can come before `created`, and a retry can bring yesterday's state after today's. Either fetch the current state when an event comes, or keep the time or version of the last change that you applied and skip older ones: `update … where provider_updated_at < %s`.
- **Fetching is the simplest,** and it makes most duplicates harmless. It costs a call per event, so watch the rate limit. Fetch before you open the transaction: `handle` in the template does this first, and returns the change.
- **The handler sets the tenant** (`app.tenant_id`) before it changes data, and checks that a row changed. With row-level security, an update that sees no rows isn't an error.
- **The same change can come as two events** with different IDs. The unique event ID doesn't catch that; the state does.
- **Events go missing.** They stop after some days of failures, or nobody subscribed to that type. A daily job compares with the provider's list, and reports differences. For money this isn't optional.

## Sending

`webhooks_out.py` and `api.sql` do this.

**The outbox.** The transaction that changes the invoice also writes a row for each endpoint. A worker sends it. So an event exists exactly if the change does.

**A delivery**

- Follow Standard Webhooks: `webhook-id`, `webhook-timestamp` and `webhook-signature`, over ID, time and body. Customers then find ready libraries.
- **The ID stays the same on every attempt,** and the time and signature are new. Sign the exact bytes you send.
- Tell customers in the documentation: at least once, in any order, answer within seconds, any `2xx` counts.
- **Small bodies:** the type, the time, the IDs and what's needed to decide. A full record is out of date on arrival, and copies personal data to a system you don't control. The customer can fetch the rest with their own permission.
- Names like `invoice.paid`: what happened, in the past. Describe each under `webhooks` in the OpenAPI file, so that the contract check covers them.

**Retries:** ten attempts over about three days, further apart each time, with randomness. `410` switches the endpoint off. After the last attempt, if nothing else got through either, the template switches it off as well. **Tell the customer by email** when that happens, and before it does: they can't see what they don't get.

**One slow customer mustn't hold up the others.** Each free thread takes the next delivery, so nothing waits for the slowest. At any moment, over all workers, an endpoint has at most five attempts under way and a tenant ten. If you have more slow customers than that leaves room for, start more workers. Alert on the age of the oldest due delivery, not on the number of failures: customers' servers always fail somewhere.

**Switched off means given up:** what was still waiting is marked as such, and isn't sent when the endpoint is switched on again (after a minute or less, an event from that very moment still can be). The customer reads the current state then, or picks events to send again (`send_again` in the template, and only on their request).

**Customers need:** a list of past deliveries with status and time, a button to send one again, a test event, more than one endpoint, a choice of events, and a way to change the secret. Show the status, but not the body of the answer: with a mistake in the address check, it would show our internal pages.

### The address

The customer decides where our server connects to. `http://169.254.169.254/` is the cloud's own credentials service, and `http://10.0.0.5:9200/` is someone's database.

- HTTPS on port 443, no user name in the URL.
- **Look the name up once, check every address, and connect to the one you checked.** If you check first and connect by name later, the name can have changed in between.
- Refuse private, loopback, link-local, shared and multicast ranges, also in IPv6 and when wrapped in it.
- **Don't follow redirects,** and ignore proxy settings from the environment. If all outgoing traffic must use a proxy, the proxy has to do this check.
- A limit on the whole attempt, with the name lookup. A server that sends one byte every few seconds never reaches a normal read limit.
- As a second line, give the worker a network without a route to internal systems.

Check the URL when it's saved too, for a clear message. The check at sending is the one that protects.

### Secrets

- One per endpoint, at random, 24 to 64 bytes, made by us. Show it once.
- It's needed for signing, so it can't be stored as a hash. Keep it in the secret manager, or encrypted with a key from there, never as text in the table.
- **Rotation:** for a day, sign with both and send both signatures. After a leak, stop using the old one at once.
- Standard Webhooks also has signatures with a key pair (`v2a`), so that customers hold no secret. Consider it if many receivers share one key or if customers ask for it. The template uses shared secrets (`v1`).

## Finding a missing event

Follow it from the source, and stop where it's lost.

1. **Did it happen?** Look at the record at the source. For ours: is there a row in `webhook_deliveries`? If not, the endpoint was off, didn't want that type, or the code changed the record by a route that doesn't call `enqueue`.
2. **Was it sent?** The provider's delivery log, or `attempts`, `last_status` and `last_error`. A `3xx` is a moved URL. A `401` is the wrong secret, often test and live mixed up. A time-out is work done before answering.
3. **Did it arrive?** The load balancer's and the service's logs. A firewall or bot protection can answer before we do.
4. **Was it stored and processed?** The row in `webhook_inbox`, with `attempts` and `last_error`. If it's processed and the state is wrong, look at the order.
5. **Who else is missing something?** Same endpoint, same type, same hours.

To repair it, fetch the current state from the provider rather than replaying. Before asking for a replay, check that each event's handler can take a second one, and get the user's approval.
