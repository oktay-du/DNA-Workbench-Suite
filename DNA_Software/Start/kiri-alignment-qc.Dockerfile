FROM docker.io/library/ubuntu:26.04@sha256:2431ef40ba297198424288808116592542a461063c4abe97e2bbe048582b8d49

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        samtools=1.22.1-1 mosdepth=0.3.11+ds-3 multiqc=1.21+dfsg-3 \
    && samtools --version \
    && mosdepth --version \
    && multiqc --version \
    && rm -rf /var/lib/apt/lists/*
