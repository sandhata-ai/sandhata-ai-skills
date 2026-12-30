# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Sandhata template: Node service in TypeScript. Lines marked ADAPT need your values.
# Use it with the pipeline and .dockerignore in the sandhata-docker-build skill.

# ADAPT: the Node version, the same as in package.json. Keep the tag and the digest together.
FROM node:26-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS build
WORKDIR /app
# Dependency files first, so a code change doesn't install everything again.
COPY package.json package-lock.json .npmrc ./
RUN npm ci
# ADAPT: copy named files, not the whole context.
COPY tsconfig.json tsconfig.build.json ./
COPY src/ src/
RUN npm run build && npm prune --omit=dev

# No shell and no npm.
FROM gcr.io/distroless/nodejs26-debian13:nonroot@sha256:1999add58ac3e8267655ac284abb7a518edd4bc39c2d41fa77beb50844421661 AS runtime
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules/ node_modules/
COPY --from=build /app/dist/ dist/
# Numeric, so Kubernetes runAsNonRoot can check it. 65532 is distroless "nonroot".
USER 65532:65532
# ADAPT: port. In a container, set HOST=0.0.0.0.
EXPOSE 8080
CMD ["--enable-source-maps", "dist/main.js"]
