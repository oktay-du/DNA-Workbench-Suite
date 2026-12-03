FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS repair
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl python3 openjdk-21-jre-headless
COPY runtime_patch.py runtime-patches.json /build/
RUN curl -fsSL https://github.com/PharmGKB/PharmCAT/releases/download/v3.4.0/pharmcat-3.4.0-all.jar -o /tmp/original.jar \
    && python3 /build/runtime_patch.py --tool pharmcat --input /tmp/original.jar --store /build/cache \
    && cp /build/cache/pharmcat/*/*.jar /build/repaired.jar
FROM docker.io/library/eclipse-temurin:25-jre-noble@sha256:04c0a4b8142d7076cdf29a1620086935887ecb45568a24fb881234863a94ef7a
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=repair /build/repaired.jar /opt/pharmcat/pharmcat.jar
RUN java -jar /opt/pharmcat/pharmcat.jar -h
