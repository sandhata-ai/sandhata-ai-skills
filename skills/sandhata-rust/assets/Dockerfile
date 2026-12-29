# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Sandhata template: Rust service. Lines marked ADAPT need your values.
# Use it with the pipeline and .dockerignore in the sandhata-docker-build skill.

# ADAPT: the Rust version, the same as in rust-toolchain.toml. Keep the tag and the
# digest together, and the Debian release the same as in the runtime image.
FROM rust:1.101-slim-trixie@sha256:80ef3a39857119e38e07dec5b547e64e0834a0454a94786fd3b4addf82d18f97 AS build
WORKDIR /src
# Build the dependencies on their own first, with an empty program, so a code change
# doesn't compile them again. ADAPT: a workspace needs every crate's Cargo.toml here.
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo 'fn main() {}' > src/main.rs && touch src/lib.rs \
    && cargo build --release --locked && rm -r src
COPY src/ src/
# The new files can look older than the empty ones, and Cargo compares times.
# ADAPT: your binary's name.
RUN touch src/main.rs src/lib.rs && cargo build --release --locked \
    && cp target/release/app /app

# glibc and CA certificates, no shell and no package manager.
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd AS runtime
COPY --from=build /app /app
# Numeric, so Kubernetes runAsNonRoot can check it. 65532 is distroless "nonroot".
USER 65532:65532
# ADAPT: port.
EXPOSE 8080
ENTRYPOINT ["/app"]
