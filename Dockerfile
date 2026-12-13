FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

FROM golang:1.25-bookworm AS server
WORKDIR /src
COPY apps/server/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/censorly ./cmd/server

FROM debian:bookworm-slim
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=server /out/censorly /usr/local/bin/censorly
COPY --from=web /src/dist /opt/censorly/web
USER 10001
ENV HTTP_ADDR=:8080 WEB_DIR=/opt/censorly/web
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/censorly"]
