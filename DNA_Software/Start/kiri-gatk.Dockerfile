FROM docker.io/library/eclipse-temurin:21-jre-noble@sha256:4a673699672c04b06a19246c9e8e9ddfc2ef1bfc92a9a0848700703029a4f28b AS runtime
FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS repair
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates curl python3 openjdk-21-jre-headless
COPY runtime_patch.py runtime-patches.json /build/
RUN curl -fsSL https://github.com/broadinstitute/gatk/releases/download/4.7.0.0/gatk-4.7.0.0.zip -o /tmp/original.zip \
    && python3 /build/runtime_patch.py --tool gatk --input /tmp/original.zip --store /build/cache \
    && cp /build/cache/gatk/*/*.jar /build/repaired.jar
FROM runtime AS samtools
RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl bzip2 zlib1g-dev libbz2-dev liblzma-dev libcurl4-openssl-dev libssl-dev \
    && curl -fsSL https://github.com/samtools/samtools/releases/download/1.25/samtools-1.25.tar.bz2 -o /tmp/samtools.tar.bz2 \
    && echo '8bbd2b3cb447953149a74ab0b00e3ec4e88a789a27b8373a31fa6b5b2dee02b1  /tmp/samtools.tar.bz2' | sha256sum --check --strict \
    && mkdir /build && tar -xjf /tmp/samtools.tar.bz2 -C /build --strip-components=1 \
    && cd /build && ./configure --prefix=/opt/samtools --without-curses --with-htslib=htslib-1.25 \
    && make -j2 && make install \
    && /opt/samtools/bin/samtools --version
RUN mkdir -p /opt/samtools/share/licenses \
    && cp /build/LICENSE /opt/samtools/share/licenses/samtools.txt \
    && cp /build/htslib-1.25/LICENSE /opt/samtools/share/licenses/htslib.txt
FROM runtime
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libstdc++6 zlib1g libbz2-1.0 liblzma5 libcurl4t64 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=samtools /opt/samtools /opt/samtools
ENV PATH="/opt/samtools/bin:${PATH}"
COPY --from=repair /build/repaired.jar /opt/gatk/gatk-package-4.7.0.0-local.jar
COPY gatk-validation.sh /usr/local/bin/gatk
RUN chmod 0555 /usr/local/bin/gatk && test -r "$JAVA_HOME/lib/security/cacerts" && java -version && samtools --version && gatk --version
