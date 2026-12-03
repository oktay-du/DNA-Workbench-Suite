FROM docker.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build

COPY truvari-linux.txt /tmp/truvari-linux.txt
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends build-essential zlib1g-dev \
    && python -m pip wheel --no-deps -r /tmp/truvari-linux.txt -w /wheels

FROM docker.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

COPY truvari-linux.txt /tmp/truvari-linux.txt
COPY --from=build /wheels /tmp/wheels
RUN apt-get update \
    && apt-get install -y --no-install-recommends bcftools=1.21-1 samtools=1.21-1 \
    && python -m pip install --no-cache-dir --no-index --find-links /tmp/wheels -r /tmp/truvari-linux.txt \
    && python -m pip check \
    && truvari bench --help \
    && rm -rf /var/lib/apt/lists/* /tmp/wheels /tmp/truvari-linux.txt
