FROM docker.io/library/golang:1.27.4-alpine@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS client
RUN apk add --no-cache ca-certificates curl coreutils \
    && curl -fsSL https://codeload.github.com/docker/cli/tar.gz/5457199aa57c45e990c59c89cab5f02b817238d7 -o /tmp/cli.tar.gz \
    && echo '36d502ba53623c50c51fe44f916aeff4c4051b1132aabde2e8982895d0361651  /tmp/cli.tar.gz' | sha256sum --check --strict \
    && mkdir -p /go/src/github.com/docker/cli && tar -xzf /tmp/cli.tar.gz -C /go/src/github.com/docker/cli --strip-components=1 \
    && cd /go/src/github.com/docker/cli && CGO_ENABLED=0 GO111MODULE=off go build -ldflags "-X github.com/docker/cli/cli/version.Version=29.9.3 -X github.com/docker/cli/cli/version.GitCommit=5457199aa57c45e990c59c89cab5f02b817238d7" -o /docker ./cmd/docker
FROM docker.io/nextflow/nextflow:26.10.7@sha256:8f53903ad3e88d2d184551d10ec6d70c402dd09986886e68566a114370dba068
USER root
RUN dnf upgrade -y --security && dnf clean all
COPY --from=client /docker /usr/local/bin/docker
RUN docker --version && nextflow -version
