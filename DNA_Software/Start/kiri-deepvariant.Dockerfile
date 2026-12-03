FROM docker.io/google/deepvariant@sha256:962e5a83b1d76aae6990625d47102785f791603f2138aa1fa9aa4fb6a2eecbe6
USER root
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
# Pillow is optional for Keras file-image loading and is not used by the registered BAM/VCF workflows.
# Upstream's Python 3.10 cannot install the fixed Pillow 13 series: omit this unused attack surface.
RUN python3 -m pip uninstall -y Pillow \
    && python3 -m pip install --no-cache-dir --no-deps certifi==2026.10.18 PyYAML==6.0.4 \
    && (/opt/deepvariant/bin/run_deepvariant --help > /tmp/deepvariant-help 2>&1 || grep -q -- "--model_type" /tmp/deepvariant-help) \
    && grep -q -- "--model_type" /tmp/deepvariant-help && rm /tmp/deepvariant-help
