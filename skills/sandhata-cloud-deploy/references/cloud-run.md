# Cloud Run

## Revisions and traffic

- Every change of image or settings makes a **revision**, which never changes afterwards. Traffic is a separate setting that says which revision gets what share.
- A tag is resolved to a digest when you deploy, and the revision keeps it. Deploy by digest anyway, so that everybody can see it's the image that was tested.
- **By default the newest revision gets everything at once.** `--no-traffic` stops that, and pins the traffic to the revision that serves now. It stays pinned: from then on a plain `gcloud run deploy` gets no traffic until somebody moves it.
- A tag, such as `candidate`, gives a revision an address of its own, so you can check it before users see it. It's as public as the service, and it isn't there if the default address is switched off.
- **Set the tag after the deploy** (`update-traffic --update-tags`), not with `gcloud run deploy --tag`, if Terraform manages the service. With `--tag`, `gcloud` writes a fixed revision name into the service. The next change by Terraform sends the same name with other settings, and Cloud Run refuses it.
- Moving traffic isn't instant, and both revisions serve for a while. They have to understand each other's data, cookies and queue messages.
- An old revision keeps its *settings* too: environment, secret versions, limits. That makes going back complete, and it's why old secret versions stay enabled.

**With the module here,** a setting that Terraform changes creates a revision without traffic, once the pipeline has deployed for the first time. The next deploy takes it along and checks it. To bring it out at once, deploy the present image again.

## Health checks

| Probe | Asks | If it fails |
|---|---|---|
| Startup | Is it ready to work? Settings read, database reachable, schema new enough | The instance is stopped, and the revision doesn't become ready |
| Liveness | Is this process stuck? | The instance is killed and replaced |
| Readiness | Can it take requests just now? | It gets no new requests, and isn't killed |

- **Set a startup probe with a path.** The default only waits until the port is open, which many programs do before they're ready.
- **Never check the database in the liveness probe.** An outage of the database would then restart every instance, over and over.
- **Not a path that ends in `z`,** such as `/healthz`: Google keeps some of those for itself, and they never reach the service.
- A health address gives a status, and no versions, hostnames or error texts. It needs no login, so it mustn't cost much.

## Scaling and limits

- **`max_instances` × pool size ≤ the database's connections,** with room for a second revision during a deploy, the migration job and a person. If it doesn't fit, use smaller pools or a pooler, not a higher limit.
- `min_instances = 1` spares the first user the start, and costs money all day. Not for test environments.
- `concurrency`: 80 suits a program that mostly waits. Lower it for work that needs the processor or a lot of memory.
- Outside requests the processor is throttled by default, so background work after the response stalls or is lost. Use a job or a queue, or pay for a processor that's always on.
- On shutdown the program gets `SIGTERM` and about 10 seconds. Finish the open requests, and close the pool.
- The local disk is memory. Nothing survives the instance.

## Settings and secrets

- `--set-env-vars` and `--set-secrets` **replace all of them**. `--update-…` changes only those that you name. If Terraform owns the settings, the pipeline uses neither.
- A secret as an environment variable is read when an instance starts. With `latest`, instances of the same revision can therefore have different values, and a wrong new value breaks them one by one. Name the version.
- **Rotating a secret:**
  1. Add a new version, with the old one still valid on both sides.
  2. Change the version number in code, and deploy.
  3. Check that nothing uses the old one, including the revision that you'd go back to.
  4. Revoke it where it's used, disable the version, and destroy it later.
- The program refuses to start if a setting is missing. A default for a secret is a hole.

## Access

- **Who may call it** has two parts, and you need both: `ingress` (from where) and the invoker role (who). A service that only other services call is internal *and* needs an invoker.
- `allUsers` or `invoker_iam_disabled` make it public, and then the program checks everybody itself (`sandhata-access-control`).
- Behind a load balancer, set `ingress` to internal and load balancer, and switch off the default address. Otherwise users can go round the load balancer and its protections.
- Behind proxies, take the client's address from the right place in `X-Forwarded-For`: count the proxies that you control. The leftmost value is whatever the client wrote.
- Between services: an identity token with the receiver's address as its audience.
- Never set `GOOGLE_APPLICATION_CREDENTIALS` in a service. It has an identity already.

## Jobs

- `gcloud run jobs execute NAME --wait` fails if the job fails, so a pipeline can rely on it.
- **By default a failed task is tried again three times.** For migrations, set the retries to 0, and look first.
- The job has an image of its own. Update it with the same digest as the service, before it runs.
- The migration job has its own account and database login: the owner of the tables, which the service isn't.
