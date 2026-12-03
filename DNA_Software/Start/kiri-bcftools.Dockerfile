FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends bcftools=1.21-1 \
    && bcftools --version \
    && rm -rf /var/lib/apt/lists/*

LABEL org.dnaworkbench.bcftools-recipe="debian-trixie-1.21-1"
