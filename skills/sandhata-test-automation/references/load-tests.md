# Load tests

k6 v2. Start from `assets/load/load.js`.

## Before you run anything
Agree these with the user, and write them down:
1. **The question.** "Can we take 200 calls at once on launch day?" is a question. "Test the performance" isn't.
2. **The target and its owner's agreement,** with a time window. Local needs none. See "Safety first" in `SKILL.md`.
3. **The load,** from real traffic or the business plan: requests per second in the busiest hour, the mix of requests, the expected growth.
4. **What counts as passing,** before you see any results: for example p95 under 300 ms and fewer than 0.1% errors at 50 requests per second.
5. **What must be stubbed,** what the run will cost, and how to stop it.

The environment needs production's shape: the same instance sizes and limits, and a database with a realistic amount of data. A query that's quick on 100 rows says nothing about 10 million. If the environment is smaller, say so with the results, and don't multiply them up.

## Which test

| Test | Shape | Answers |
|---|---|---|
| **Smoke** | A few requests, seconds | Does the script work? Always first |
| **Load** | Ramp up to the normal busy hour, hold 10 minutes or more | Do we meet the targets? |
| **Stress** | Ramp to 2 or 3 times that | Where does it slow down, and does it fail cleanly? |
| **Spike** | Jump in seconds, then back | Does it scale in time, and recover? |
| **Soak** | Normal load for hours | Does it leak memory, connections or disk? |
| **Breakpoint** | Keep increasing until it fails | What's the limit, and what fails first? |

Run smoke, then load. Run the others only if they answer the question.

## Writing the script
- **Set the arrival rate, not the number of users.** With a fixed number of virtual users, each waits for its answer before asking again. When the service slows down, it's sent less, and the results look better than what users would get. Use `constant-arrival-rate` or `ramping-arrival-rate`. A fixed number is right only where the real limit is a number of sessions, such as calls or workers.
- **`dropped_iterations` must be 0.** Otherwise k6 didn't send the load you asked for: raise `preAllocatedVUs` and `maxVUs`, or use a bigger machine.
- **Check the content as well as the time.** An error page is fast.
- **Name requests with a tag,** and set thresholds per name. One slow endpoint disappears in an overall average.
- Vary the data. The same ID every time measures the cache.
- Create accounts in `setup()`, or read them from a file made for the run. Don't sign in on every iteration, unless signing in is what you're testing.
- No `sleep` at the end of an iteration with an arrival-rate executor.

## Running it
```bash
docker run --rm -i -v "$PWD/tests/load:/load:ro" \
  grafana/k6:2.4.0@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276 \
  run --no-usage-report -e BASE_URL=http://host.docker.internal:8000 -e PROFILE=smoke /load/load.js
```
- `--no-usage-report` stops k6 from sending anonymous usage data to its maker.
- On Linux, `host.docker.internal` doesn't exist by default, and an app that listens on `127.0.0.1` can't be reached through it. Use `--network host` with `BASE_URL=http://127.0.0.1:8000`.
- k6 exits with **99** when a threshold fails, so it can block a pipeline.
- For a real measurement, run k6 on a **different machine** from the service, near it in the network. Watch that machine's own CPU: above about 80%, it's measuring itself.
- k6 is under the AGPL. Running it is fine. Ask before you build it into a product.
- **Stop at once** if errors show up outside the test's own traffic.

In CI, run only the smoke profile, to keep the script working. Shared runners are too uneven to judge response times.

## Reading the results
- **Use percentiles (p95, p99), never the average.** Look at the errors first: times mean nothing if requests failed.
- Compare with the last run on the same environment. Run it three times. If the runs differ more than the change you're looking for, you can't see that change.
- Look at the service during the run: CPU, memory, connection pool, queue length, database locks, throttling by a provider. The load test says **that** it's slow. These say **why**.
- Find the first limit, fix that one, and measure again.
- After a stress or spike test, check that it recovered without help: no stuck jobs, lost messages or leaked connections.

Record: the question, version, environment, profile and rate, results against each target, the first limit, and a link to the graphs. State plainly whether it passed.

## Streaming, voice and LLM features
- The unit is a **call at the same time**, not a request per second. One virtual user holds one call for a realistic length, with silences: use `constant-vus` or `ramping-vus`.
- Measure what the user feels, with your own `Trend`: time to the first audio or first token, and the gap between turns. The total time says little.
- **Stub the speech and model providers,** with their real delays and limits. A load test on the real ones costs money and mostly measures their rate limits. Test those separately, at a small scale and with a spending cap.
- Count dropped calls, reconnections and calls that got no answer. Check that memory returns to normal after the calls end.
- k6 speaks WebSocket through `k6/websockets`. For WebRTC or telephony, use the platform's own load tool.
