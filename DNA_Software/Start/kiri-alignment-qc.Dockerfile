FROM docker.io/library/ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        samtools=1.22.1-1 mosdepth=0.3.11+ds-3 multiqc=1.21+dfsg-3 \
    && samtools --version \
    && mosdepth --version \
    && multiqc --version \
    && rm -rf /var/lib/apt/lists/*
