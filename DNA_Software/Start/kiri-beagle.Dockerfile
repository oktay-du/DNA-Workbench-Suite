FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl openjdk-21-jre-headless \
    && mkdir -p /opt/beagle \
    && curl --fail --silent --show-error --location \
        https://faculty.washington.edu/browning/beagle/beagle.27Feb25.75f.jar \
        --output /opt/beagle/beagle.jar \
    && echo '7319f4af9638be05c18dcc1bfb8fb41a58a09293507ebf0d54617d0e40df5a70  /opt/beagle/beagle.jar' | sha256sum --check --strict \
    && java -jar /opt/beagle/beagle.jar help \
    && rm -rf /var/lib/apt/lists/*
