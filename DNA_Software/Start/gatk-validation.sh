#!/bin/sh
# Preserve the complete GATK command set, including Spark workflows.
set -eu
exec "${DNA_GATK_JAVA:-java}" -Djava.io.tmpdir="${TMPDIR:-/tmp}" \
    -jar "${DNA_GATK_JAR:-/opt/gatk/gatk-package-4.7.0.0-local.jar}" "$@"
