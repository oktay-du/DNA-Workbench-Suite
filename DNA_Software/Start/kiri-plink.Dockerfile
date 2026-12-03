FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
        plink1.9=1.90~b7.7-241022-2 plink2=2.00~a6.9-250129+dfsg-1+b1 bcftools=1.21-1 \
    && ln -s /usr/bin/plink1.9 /usr/local/bin/plink19 \
    && plink19 --version \
    && plink2 --version \
    && bcftools --version \
    && rm -rf /var/lib/apt/lists/*
