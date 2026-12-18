#!/usr/bin/env bash
# Empaqueta el release con build_bundle.py y lo publica en el bucket privado de GCS
# incluyendo el sha256 en la metadata del objeto.
#
# Uso:
#   ./scripts/publish_bundle.sh
#   ./scripts/publish_bundle.sh --dry-run
#   ./scripts/publish_bundle.sh --bucket usfq-mlops-t3-ph-releases --release-dir release
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
BUCKET="${GCS_BUCKET:-usfq-mlops-t3-ph-releases}"
RELEASE_DIR="${ROOT_DIR}/release"
REQUIREMENTS_FILE="${ROOT_DIR}/requirements-serve.txt"
OUTPUT_DIR="${ROOT_DIR}/dist/bundle"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bucket) BUCKET="$2"; shift 2 ;;
    --release-dir) RELEASE_DIR="$2"; shift 2 ;;
    --requirements) REQUIREMENTS_FILE="$2"; shift 2 ;;
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      sed -n '2,9p' "$0"
      exit 0
      ;;
    *)
      echo "Argumento desconocido: $1" >&2
      exit 2
      ;;
  esac
done

"${PYTHON_BIN}" "${ROOT_DIR}/scripts/build_bundle.py" \
  --release-dir "${RELEASE_DIR}" \
  --requirements "${REQUIREMENTS_FILE}" \
  --output-dir "${OUTPUT_DIR}" \
  --bucket "${BUCKET}"

BUNDLE_MANIFEST="${OUTPUT_DIR}/bundle_manifest.json"
eval "$("${PYTHON_BIN}" - "${BUNDLE_MANIFEST}" <<'PY'
import json, shlex, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for k in ("registered_model", "model_version", "run_id", "bundle_filename", "bundle_sha256", "gcs_uri", "gcs_manifest_uri"):
    print(f"{k.upper()}={shlex.quote(str(m[k]))}")
PY
)"

BUNDLE_FILE="${OUTPUT_DIR}/${BUNDLE_FILENAME}"
META_BUNDLE="sha256=${BUNDLE_SHA256},registered_model=${REGISTERED_MODEL},model_version=${MODEL_VERSION},run_id=${RUN_ID}"
META_MANIFEST="bundle_sha256=${BUNDLE_SHA256},registered_model=${REGISTERED_MODEL},model_version=${MODEL_VERSION}"

echo "Publicando release v${MODEL_VERSION} (${REGISTERED_MODEL}) -> ${GCS_URI}"
echo "  bundle_sha256=${BUNDLE_SHA256}"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] gcloud storage cp --custom-metadata=${META_BUNDLE} ${BUNDLE_FILE} ${GCS_URI}"
  echo "[DRY-RUN] gcloud storage cp --custom-metadata=${META_MANIFEST} ${BUNDLE_MANIFEST} ${GCS_MANIFEST_URI}"
  echo "[DRY-RUN] gcloud storage objects describe ${GCS_URI} --format='json(name,bucket,generation,size,md5_hash,custom_fields)'"
  exit 0
fi

gcloud storage cp --custom-metadata="${META_BUNDLE}" "${BUNDLE_FILE}" "${GCS_URI}"
gcloud storage cp --custom-metadata="${META_MANIFEST}" "${BUNDLE_MANIFEST}" "${GCS_MANIFEST_URI}"

echo "Verificando objeto publicado en GCS:"
gcloud storage objects describe "${GCS_URI}" \
  --format='json(name,bucket,generation,size,md5_hash,custom_fields)'
