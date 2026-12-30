# Async, concurrency and performance

## Choose the tool

| Need | Use |
|---|---|
| A few different calls, all needed | `Promise.all` |
| Every outcome, failures included | `Promise.allSettled`, then **check each result** |
| The same call for a list | A limit: `mapLimit` below, or `p-limit` if the repo has it |
| Steps that depend on each other | `await` in a loop. It's correct, just say why |
| Stop when the user leaves or time is up | `AbortSignal`, passed all the way down |
| Heavy computation | A worker thread, or a job queue |

**`Promise.all` rejects at the first failure and leaves the rest running.** When that matters, cancel them and wait for them to end:

```ts
/** Runs `task` for every item, at most `limit` at once. The first failure cancels the rest. */
export async function mapLimit<T, R>(
  items: readonly T[],
  limit: number,
  parent: AbortSignal,
  task: (item: T, signal: AbortSignal) => Promise<R>,
): Promise<R[]> {
  // With a limit of 0 or NaN there would be no workers, and it would report success.
  if (!Number.isInteger(limit) || limit < 1) throw new RangeError("limit must be at least 1");
  const stop = new AbortController();
  const signal = AbortSignal.any([parent, stop.signal]);
  const results: R[] = [];
  const queue = items.entries(); // shared by the workers, so each item is taken once
  const worker = async () => {
    for (const [index, item] of queue) {
      signal.throwIfAborted();
      results[index] = await task(item, signal);
    }
  };
  const workers = Array.from({ length: limit }, worker);
  try {
    await Promise.all(workers);
  } catch (error) {
    stop.abort(error);
    await Promise.allSettled(workers); // nothing is still running when we return
    throw error;
  }
  return results;
}
```

## Rules
- `forEach`, `setInterval`, event emitters and most callbacks ignore the promise you return. Use `for … of`, or catch inside the callback.
- `void work()` tells the linter you meant it, but handles nothing. Add a `.catch` that logs.
- Work that must outlive the request needs an owner: a queue, or the framework's own hook (`after` in Next.js). A serverless platform freezes the process once the response is sent.
- **One thread doesn't mean no races.** Anything you read before an `await` may have changed after it. Do check-and-write in one database statement or transaction, not in memory: there's usually more than one instance.
- Caches in module scope are shared by every request and tenant. Put the tenant in the key and limit the size.
- Remove listeners and clear timers when done. Pass `{ signal }` to `addEventListener` to remove several at once.

## Graceful shutdown

```ts
const closed = once(server, "close");
signal.addEventListener("abort", () => server.close(), { once: true });
if (signal.aborted) server.close();
await closed;
```

`main.ts` turns `SIGTERM` into `stop.abort()` and sets the deadline (see `project-setup.md`). Keep the deadline shorter than the platform's grace period (30 seconds by default in Kubernetes). WebSockets don't close with the server: close them yourself. Start Node directly in a container, not through `npm start`, so that the signal arrives.

## It hangs, or won't exit
1. **Something never settles:** a `fetch` without a timeout, a `new Promise` with a path that calls neither `resolve` nor `reject`, a pool with no free client because one wasn't released, or two calls waiting for each other.
2. **Something keeps the process alive:** an open server, pool, socket or timer. `process.getActiveResourcesInfo()` lists them. In Vitest, use `--reporter=hanging-process`.
3. **Everything stops at once:** the event loop is blocked. Run with `--inspect` and record a CPU profile, or look for `…Sync` calls, a huge `JSON.parse` or a slow regular expression.

Don't fix it with `process.exit()` or a longer timeout.

## It's slow
Measure first: `node --cpu-prof` for a service, the Performance panel and the React profiler for a page. The usual causes, in order: requests made one after another that could overlap, a query per row, too much data fetched or sent, then computation. Memoising a cheap function isn't on the list.
