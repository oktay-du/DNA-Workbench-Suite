FROM docker.io/ensemblorg/ensembl-vep@sha256:2a46b0ba4ac544a87136aad92af92050ccbbf09098c1ce306d7e88ef7ed19aa3
USER root
RUN apt-get update && apt-get upgrade -y --no-install-recommends && apt-get purge -y linux-libc-dev && rm -rf /var/lib/apt/lists/*
RUN (vep --help > /tmp/vep-help 2>&1 || grep -q "ensembl-vep" /tmp/vep-help) && grep -q "ensembl-vep" /tmp/vep-help && rm /tmp/vep-help
