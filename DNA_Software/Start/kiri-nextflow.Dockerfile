FROM docker.io/library/eclipse-temurin:21-jre-noble@sha256:4a673699672c04b06a19246c9e8e9ddfc2ef1bfc92a9a0848700703029a4f28b AS runtime
FROM docker.io/library/golang:1.27.4-alpine@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS client
RUN apk add --no-cache ca-certificates curl coreutils \
    && curl -fsSL https://codeload.github.com/docker/cli/tar.gz/5457199aa57c45e990c59c89cab5f02b817238d7 -o /tmp/cli.tar.gz \
    && echo '36d502ba53623c50c51fe44f916aeff4c4051b1132aabde2e8982895d0361651  /tmp/cli.tar.gz' | sha256sum --check --strict \
    && mkdir -p /go/src/github.com/docker/cli && tar -xzf /tmp/cli.tar.gz -C /go/src/github.com/docker/cli --strip-components=1 \
    && cd /go/src/github.com/docker/cli && CGO_ENABLED=0 GO111MODULE=off go build -ldflags "-X github.com/docker/cli/cli/version.Version=29.9.3 -X github.com/docker/cli/cli/version.GitCommit=5457199aa57c45e990c59c89cab5f02b817238d7" -o /docker ./cmd/docker
FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS repair
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl python3
COPY runtime_patch.py runtime-patches.json /build/
RUN curl -fsSL https://github.com/nextflow-io/nextflow/releases/download/v26.11.0-edge/nextflow-26.11.0-edge-dist -o /tmp/nextflow \
    && python3 /build/runtime_patch.py --tool nextflow --input /tmp/nextflow --store /build/cache \
    && cp /build/cache/nextflow/*/*-dist /build/nextflow
FROM runtime
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl bash procps python3 libstdc++6 zlib1g \
    && rm -rf /var/lib/apt/lists/*
COPY --from=client /docker /usr/local/bin/docker
COPY --from=repair /build/nextflow /usr/local/bin/nextflow
RUN test -r "$JAVA_HOME/lib/security/cacerts" && java -version && chmod +x /usr/local/bin/nextflow && docker --version && NXF_OFFLINE=true nextflow -version
