#!/bin/sh
# The suite registers local validation, not Spark/Jetty web services.
set -eu
case "${1:-}" in
    CreateSequenceDictionary|IndexFeatureFile|ValidateVariants|--version) ;;
    --help|-h|'')
        printf '%s\n' 'GATK local validation profile: CreateSequenceDictionary, IndexFeatureFile, ValidateVariants, --version'
        exit 0 ;;
    *)
        printf '%s\n' 'This managed GATK profile supports local variant validation only. Spark/HTTP services are excluded.' >&2
        exit 64 ;;
esac
exec "${DNA_GATK_JAVA:-java}" -Djava.io.tmpdir="${TMPDIR:-/tmp}" -Dspark.ui.enabled=false \
    -jar "${DNA_GATK_JAR:-/opt/gatk/gatk-package-4.7.0.0-local.jar}" "$@"
