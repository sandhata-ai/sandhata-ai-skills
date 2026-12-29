# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Sandhata template: Python service. Lines marked ADAPT need your values.

# ADAPT: the Python version. Keep the tag and the digest together.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

FROM base AS build
WORKDIR /build
RUN python -m venv /venv
# Lockfile first, so a code change doesn't reinstall the dependencies.
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    /venv/bin/pip install --require-hashes -r requirements.txt

FROM base AS runtime
WORKDIR /srv
COPY --from=build /venv /venv
# ADAPT: copy named folders, not the whole context. Files stay owned by root.
COPY app/ app/
ENV PATH="/venv/bin:$PATH"
# Numeric, so Kubernetes runAsNonRoot can check it.
USER 10001:10001
# ADAPT: port and start command (exec form, so the app receives SIGTERM).
EXPOSE 8080
CMD ["python", "-m", "app"]
