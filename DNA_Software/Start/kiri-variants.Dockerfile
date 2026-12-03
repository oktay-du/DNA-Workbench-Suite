FROM docker.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends samtools=1.21-1 \
    && python -m pip install --no-cache-dir --only-binary=:all: \
        pysam==0.24.1 snps==2.12.1 numpy==2.5.4 pandas==3.1.1 atomicwrites==1.4.1 \
    && python -m pip check \
    && rm -rf /var/lib/apt/lists/*
