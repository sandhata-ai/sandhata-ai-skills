// k6 v2 load test. Run the smallest profile first:
//   k6 run --no-usage-report -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=smoke load.js
// Never aim this at production, a shared environment or someone else's service without its
// owner's written agreement. Stub paid providers (LLM, speech, SMS) first.
/* global __ENV */
import { check } from "k6";
import http from "k6/http";

const base = __ENV.BASE_URL || "http://127.0.0.1:8000";
// Only scheme, host and port. Anything else, such as user:password@, could hide the real host.
const parts = /^https?:\/\/([a-z0-9.-]+)(:\d+)?$/i.exec(base);
if (!parts) throw new Error("BASE_URL must look like http://host:port, with nothing after it.");
const host = parts[1].toLowerCase();
const LOCAL = ["127.0.0.1", "localhost", "host.docker.internal"];
if (!LOCAL.includes(host) && __ENV.ALLOW_HOST !== host) {
  throw new Error(`Refusing to load ${host}. With its owner's agreement, set ALLOW_HOST=${host}.`);
}

// ADAPT: the normal busy hour, in requests per second, taken from real traffic.
const RATE = Number(__ENV.RATE || 20);
const to = (target, duration) => ({ target: Math.ceil(target), duration });
const PROFILES = {
  smoke: [to(2, "10s")],
  load: [to(RATE, "1m"), to(RATE, "10m"), to(0, "30s")],
  stress: [to(RATE, "1m"), to(RATE * 3, "5m"), to(RATE * 3, "5m"), to(0, "1m")],
  spike: [to(RATE, "1m"), to(RATE * 5, "10s"), to(RATE * 5, "2m"), to(RATE, "10s"), to(RATE, "3m")],
  soak: [to(RATE, "2m"), to(RATE, "4h"), to(0, "1m")],
};
const profile = __ENV.PROFILE || "smoke";
if (!PROFILES[profile]) throw new Error(`Unknown PROFILE ${profile}`);

export const options = {
  // A redirect could send the load to another host, so it counts as a failure.
  maxRedirects: 0,
  scenarios: {
    // Requests arrive at a set rate even when the service slows down, as they do from real users.
    // A fixed number of virtual users would send a slow service less load, and hide the problem.
    api: {
      executor: "ramping-arrival-rate",
      startRate: 1,
      timeUnit: "1s",
      stages: PROFILES[profile],
      preAllocatedVUs: 50,
      maxVUs: 500,
    },
  },
  // ADAPT to the agreed targets. A failed threshold fails the run.
  thresholds: {
    "http_req_duration{name:list}": ["p(95)<300", "p(99)<800"],
    "http_req_duration{name:create}": ["p(95)<500"],
    checks: [{ threshold: "rate>0.99", abortOnFail: true, delayAbortEval: "30s" }],
    // Requests k6 couldn't start. Above zero, the test didn't apply the load it claims.
    dropped_iterations: ["count==0"],
  },
};

// ADAPT: runs once. Creates a tenant for this run. Never use a real user's account.
export function setup() {
  const account = JSON.stringify({
    email: `load-${Date.now()}@example.test`,
    password: `pw-${Math.random()}`,
  });
  const json = { headers: { "Content-Type": "application/json" }, tags: { name: "setup" } };
  const signedUp = http.post(`${base}/api/signup`, account, json);
  const signedIn = http.post(`${base}/api/signin`, account, json);
  if (signedUp.status !== 200 || signedIn.status !== 200) {
    throw new Error(`Couldn't sign in: ${signedUp.status}, ${signedIn.status}`);
  }
  return { token: signedIn.json("token") };
}

// ADAPT: the mix of requests that real users send. Give each a name tag: otherwise every URL
// with an ID in it becomes a metric of its own.
export default function ({ token }) {
  const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
  if (Math.random() < 0.8) {
    const res = http.get(`${base}/api/invoices`, { headers, tags: { name: "list" } });
    check(res, { "list: 200": (r) => r.status === 200 });
  } else {
    const body = JSON.stringify({ amount: 1250 });
    const res = http.post(`${base}/api/invoices`, body, { headers, tags: { name: "create" } });
    check(res, { "create: 200 with an id": (r) => r.status === 200 && Boolean(r.json("id")) });
  }
}
