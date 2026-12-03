FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip openjdk-21-jre-headless samtools=1.21-1 \
    && mkdir -p /opt/gatk \
    && curl -fsSL https://github.com/broadinstitute/gatk/releases/download/4.7.0.0/gatk-4.7.0.0.zip -o /tmp/gatk.zip \
    && echo 'd093d2693b1626361a413ca59d6d4a0bf968717f280a8fd9ce060b25eb2ed1db  /tmp/gatk.zip' | sha256sum --check --strict \
    && unzip -j /tmp/gatk.zip '*/gatk-package-4.7.0.0-local.jar' -d /opt/gatk \
    && java -jar /opt/gatk/gatk-package-4.7.0.0-local.jar --version \
    && rm -rf /var/lib/apt/lists/* /tmp/gatk.zip
