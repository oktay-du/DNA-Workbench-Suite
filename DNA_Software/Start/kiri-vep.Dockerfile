FROM docker.io/ensemblorg/ensembl-vep@sha256:6972667883d89b9fa55e5cbe94f1b4c259ebc6bbd178310cef78f617e055eb75
USER root
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN (vep --help > /tmp/vep-help 2>&1 || grep -q "ensembl-vep" /tmp/vep-help) && grep -q "ensembl-vep" /tmp/vep-help && rm /tmp/vep-help
