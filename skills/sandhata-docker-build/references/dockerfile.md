# Dockerfile rules

## Base image
- Use an official or verified-publisher image, on a supported version, in its slim variant. Pin it as `name:tag@sha256:…`: the tag tells people and update bots what it is, the digest is what gets built.
- Pin the digest of the multi-platform **index**, which `docker buildx imagetools inspect` prints. A single-platform digest breaks on other architectures.
- Distroless and hardened images have fewer packages to patch but no shell, so plan how you'll debug. Be careful with Alpine for Python: it uses musl, so packages without musl wheels compile from source.
- Don't run `apt-get upgrade`. It makes builds unrepeatable. Take a newer base digest instead.

## Stages and size
- Compile and install in a `build` stage, then copy only the result into the runtime stage. Compilers, dev dependencies, tests and package-manager caches stay behind.
- Install from the lockfile and make a mismatch fail: `pip install --require-hashes`, `uv sync --locked --no-dev`, `npm ci --omit=dev`.
- When you need OS packages: `apt-get update && apt-get install -y --no-install-recommends <pkgs> && rm -rf /var/lib/apt/lists/*` in **one** `RUN`. Split over two, a cached `update` installs stale packages.
- Never use `curl … | sh`. Download a fixed version, check its SHA-256, then run it. Prefer `COPY` over `ADD`.

## Cache
- Order layers from least to most often changed: OS packages, lockfile, dependency install, then application code.
- Use `RUN --mount=type=cache` for package-manager caches. They speed up local builds and never enter the image. (On fresh CI runners the mount starts empty; the layer cache does the work there.)
- Keep `.dockerignore` strict. It stops `.env`, `.git` and keys reaching the build, and avoids needless cache misses. Prefer copying named folders to `COPY . .`.

## Secrets
`ARG` and `ENV` values stay readable in the image history, and deleting a file in a later layer doesn't remove it from the earlier one. Mount the secret for the one command that needs it:
```dockerfile
RUN --mount=type=secret,id=pip_index,env=PIP_INDEX_URL \
    pip install --require-hashes -r requirements.txt
```
```bash
docker buildx build --secret id=pip_index,env=PIP_INDEX_URL .
```
In a GitHub workflow, pass it through the build action's `secret-envs` or `secrets` input. Pull requests from forks don't receive secrets, so such a build can't run for them. Don't work around that with `pull_request_target`, which would run untrusted code with your secrets.

## Runtime
- `USER 10001:10001`: a **numeric** ID, because Kubernetes `runAsNonRoot` can't verify a name.
- Application files are owned by root and not writable by the app. Write only to `/tmp` or a mounted volume, so the container can run with a read-only root filesystem.
- Use the exec form, `CMD ["python", "-m", "app"]`. With the shell form, the shell is PID 1 and the app may never get `SIGTERM`. If the app starts child processes, run it with an init (`docker run --init`, or `tini`).
- Listen on a port above 1024. Log to stdout and stderr.
- `HEALTHCHECK` helps Docker and Compose. Kubernetes ignores it, so define probes there.
- Configuration comes from the environment at start. The same image runs in every environment.

## When a build or container fails

Find the cause first. **Running as root, `chmod 777`, `--privileged` or dropping the read-only filesystem only hides it.**

| Symptom | Usual cause and fix |
|---|---|
| `failed to compute cache key: … not found` | The `COPY` source isn't in the build context. Paths are relative to the context (the last argument of `docker build`), not to the Dockerfile. Check for a `.dockerignore` rule that excludes it, and in CI for a file that was never committed |
| `permission denied` on a mounted path | The mount isn't writable by the image's user. An empty **named volume** takes the owner of the directory in the image, so create that directory there with the right owner. A **bind mount** keeps the host's owner, so fix it on the host. In Kubernetes, set `fsGroup` |
| `Read-only file system` | The app writes to a path that isn't mounted. Point it to `/tmp` or a volume. `/tmp` must be mounted too: `--tmpfs /tmp`, or an `emptyDir` in Kubernetes |
| Exit code 126 or 127 | The command isn't executable (126) or doesn't exist (127). Check the path, the execute bit and `PATH` |
| `no such file or directory` or `not found` for a file that exists | Its interpreter or C library is missing: a script with Windows line endings, or a glibc binary on Alpine or `static` |
| `exec format error` | The image was built for another CPU architecture. Build with `--platform`. A script without a `#!` line gives the same error |
| Exit code 137 | Killed, usually for using too much memory. `docker inspect --format '{{.State.OOMKilled}}' <container>` tells you. If `true`, find the growth before raising the limit. If `false`, something else killed it, often because the app didn't stop on `SIGTERM` in time: use the exec form of `CMD` or `ENTRYPOINT`, and handle the signal |
| Dependencies install again on every build | Something copied before the install step changes each time. Copy only the lockfile first |

- Start with `docker logs <container>` and its exit code. For a build, use `--progress=plain`.
- An image without a shell: build an earlier stage with `--target build` and look around in that. Don't add a shell to the image you ship.
