FROM docker.io/google/deepvariant@sha256:78fb1bb960f3b74a4308b62ba8b6232723d4c75e16a4a50f0d810d7086467dd1
USER root
COPY deepvariant-security.txt /tmp/deepvariant-security.txt
COPY build_pillow310.py /tmp/build_pillow310.py
COPY deepvariant_compat.py /tmp/deepvariant_compat.py
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends python3-dev build-essential libjpeg-dev zlib1g-dev libtiff-dev libfreetype6-dev liblcms2-dev libwebp-dev libopenjp2-7-dev \
    && python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r /tmp/deepvariant-security.txt \
    && python3 /tmp/build_pillow310.py /tmp/pillow-wheels \
    && python3 /tmp/deepvariant_compat.py /tmp/pillow-wheels \
    && python3 -m pip uninstall -y Pillow keras \
    && python3 -m pip install --no-cache-dir --no-deps /tmp/pillow-wheels/*.whl \
    && python3 -c "import os; assert os.environ.get('TF_USE_LEGACY_KERAS') == '1'; from PIL import Image; import tensorflow as tf; assert 'tf_keras' in tf.keras.__name__" \
    && apt-get purge -y linux-libc-dev \
    && rm -rf /var/lib/apt/lists/* /tmp/pillow-wheels /tmp/build_pillow310.py /tmp/deepvariant_compat.py /usr/local/lib/python3.10/dist-packages/flaxlib_src
RUN (/opt/deepvariant/bin/run_deepvariant --help > /tmp/deepvariant-help 2>&1 || grep -q -- "--model_type" /tmp/deepvariant-help) \
    && grep -q -- "--model_type" /tmp/deepvariant-help && rm /tmp/deepvariant-help
