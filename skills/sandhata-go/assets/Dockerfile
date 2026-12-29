# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Sandhata template: Go service. Lines marked ADAPT need your values.
# Use it with the pipeline and .dockerignore in the sandhata-docker-build skill.

# ADAPT: the Go version, the same as in go.mod. Keep the tag and the digest together.
FROM golang:1.27-trixie@sha256:9e90ede802d84ae4c908cea5ebd9751386bd5c925d94e51c45b38844341e4e50 AS build
WORKDIR /src
# Module files first, so a code change doesn't download the dependencies again.
# ADAPT: remove go.sum if the module has no dependencies.
COPY go.mod go.sum ./
RUN go mod download
# ADAPT: copy named folders, not the whole context.
COPY cmd/ cmd/
COPY internal/ internal/
# Static, so it runs in an image with no C library. ADAPT: your command.
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app

# No shell and no package manager. Includes CA certificates and time zones.
FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5 AS runtime
COPY --from=build /out/app /app
# Numeric, so Kubernetes runAsNonRoot can check it. 65532 is distroless "nonroot".
USER 65532:65532
# ADAPT: port.
EXPOSE 8080
ENTRYPOINT ["/app"]
