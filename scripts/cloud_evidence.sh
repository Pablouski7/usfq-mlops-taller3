#!/usr/bin/env bash
# Recolecta evidencias de Cloud Run tras el despliegue (describe, revisiones, digest,
# política IAM) y ejecuta smoke tests + prueba de carga. Por defecto asume el
# servicio público (allUsers con roles/run.invoker, configuración de entrega) y
# no usa token; con --auth usa un ID token OIDC y verifica el rechazo sin token.
# Guarda todas las salidas en evidence/cloud/ sin registrar nunca el token.
#
# Uso:
#   ./scripts/cloud_evidence.sh            # servicio público
#   ./scripts/cloud_evidence.sh --auth     # servicio privado con ID token
#   ./scripts/cloud_evidence.sh --dry-run
#   ./scripts/cloud_evidence.sh --project usfq-mlops-t3-ph --region us-central1 --service taller3-api
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT_ID="${PROJECT_ID:-usfq-mlops-t3-ph}"
REGION="${REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-taller3-api}"
OUT_DIR="${OUT_DIR:-${ROOT_DIR}/evidence/cloud}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
LOAD_REQUESTS="${LOAD_REQUESTS:-80}"
LOAD_CONCURRENCIES="${LOAD_CONCURRENCIES:-1,5,10,20}"
DRY_RUN=0
AUTH_MODE=public

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) PROJECT_ID="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --service) SERVICE_NAME="$2"; shift 2 ;;
    --output-dir) OUT_DIR="$2"; shift 2 ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    --requests) LOAD_REQUESTS="$2"; shift 2 ;;
    --concurrencies) LOAD_CONCURRENCIES="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --auth) AUTH_MODE=auth; shift ;;
    --public) AUTH_MODE=public; shift ;;
    -h|--help)
      sed -n '2,13p' "$0"
      exit 0
      ;;
    *)
      echo "Argumento desconocido: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] mkdir -p ${OUT_DIR}"
  echo "[DRY-RUN] gcloud run services describe ${SERVICE_NAME} --project=${PROJECT_ID} --region=${REGION} --format=json > ${OUT_DIR}/service_describe.json"
  echo "[DRY-RUN] gcloud run revisions list --service=${SERVICE_NAME} --project=${PROJECT_ID} --region=${REGION} --format=json > ${OUT_DIR}/revisions.json"
  echo "[DRY-RUN] gcloud run services get-iam-policy ${SERVICE_NAME} --project=${PROJECT_ID} --region=${REGION} --format=json > ${OUT_DIR}/iam_policy.json"
  if [[ "${AUTH_MODE}" == "auth" ]]; then
    echo "[DRY-RUN] CLOUD_RUN_ID_TOKEN=<gcloud auth print-identity-token> ${PYTHON_BIN} ${ROOT_DIR}/scripts/smoke_test.py --url <SERVICE_URL> --require-auth --output-json ${OUT_DIR}/smoke_cloud.json --output-md ${OUT_DIR}/smoke_cloud.md"
  else
    echo "[DRY-RUN] ${PYTHON_BIN} ${ROOT_DIR}/scripts/smoke_test.py --url <SERVICE_URL> --expect-public --output-json ${OUT_DIR}/smoke_cloud.json --output-md ${OUT_DIR}/smoke_cloud.md"
  fi
  echo "[DRY-RUN] (token solo con --auth) ${PYTHON_BIN} ${ROOT_DIR}/scripts/load_test.py --url <SERVICE_URL> --endpoint /predict --requests ${LOAD_REQUESTS} --concurrencies ${LOAD_CONCURRENCIES} --warmup 3 --output-json ${OUT_DIR}/load_cloud.json --output-md ${OUT_DIR}/load_cloud.md"
  exit 0
fi

trap 'unset CLOUD_RUN_ID_TOKEN || true' EXIT

mkdir -p "${OUT_DIR}"

echo "1/5 Recolectando descripción del servicio Cloud Run (${SERVICE_NAME})..."
gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format=json > "${OUT_DIR}/service_describe.json"

echo "2/5 Recolectando revisiones..."
gcloud run revisions list \
  --service="${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format=json > "${OUT_DIR}/revisions.json"

echo "3/5 Recolectando política IAM del servicio..."
gcloud run services get-iam-policy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format=json > "${OUT_DIR}/iam_policy.json"

eval "$("${PYTHON_BIN}" - "${OUT_DIR}/service_describe.json" "${OUT_DIR}/service_summary.json" <<'PY'
import json, shlex, sys

desc = json.load(open(sys.argv[1], encoding="utf-8"))
status = desc.get("status", {})
spec = desc.get("spec", {}).get("template", {}).get("spec", {})
containers = spec.get("containers", [{}])
image = containers[0].get("image", "") if containers else ""
digest = image.split("@", 1)[1] if "@" in image else ""
service_url = status.get("url", "")
latest_rev = status.get("latestReadyRevisionName", "")
service_account = spec.get("serviceAccountName", "")
concurrency = spec.get("containerConcurrency")
labels = desc.get("metadata", {}).get("labels", {})

summary = {
    "service_name": desc.get("metadata", {}).get("name", ""),
    "service_url": service_url,
    "latest_ready_revision": latest_rev,
    "image": image,
    "image_digest": digest,
    "service_account": service_account,
    "container_concurrency": concurrency,
    "labels": labels,
    "traffic": status.get("traffic", []),
}
with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, ensure_ascii=False)
    f.write("\n")

print(f"SERVICE_URL={shlex.quote(service_url)}")
print(f"LATEST_REVISION={shlex.quote(latest_rev)}")
print(f"IMAGE_DIGEST={shlex.quote(digest)}")
PY
)"

if [[ -z "${SERVICE_URL}" ]]; then
  echo "ERROR: no se pudo extraer status.url de ${OUT_DIR}/service_describe.json" >&2
  exit 1
fi

echo "  URL:      ${SERVICE_URL}"
echo "  Revisión: ${LATEST_REVISION}"
echo "  Digest:   ${IMAGE_DIGEST}"

SMOKE_MODE_ARGS=(--expect-public)
if [[ "${AUTH_MODE}" == "auth" ]]; then
  # Si CLOUD_RUN_ID_TOKEN ya viene en el entorno (p. ej. emitido desde ADC con
  # scripts/adc_id_token.py), se usa tal cual. Si no, se pide a gcloud.
  # Nota: las cuentas de usuario en gcloud no admiten --audiences en print-identity-token;
  # las cuentas de servicio sí. Probamos primero con --audiences y caemos al token por defecto.
  if [[ -n "${CLOUD_RUN_ID_TOKEN:-}" ]]; then
    :
  elif TOKEN="$(gcloud auth print-identity-token --audiences="${SERVICE_URL}" 2>/dev/null)"; then
    CLOUD_RUN_ID_TOKEN="${TOKEN}"
  else
    CLOUD_RUN_ID_TOKEN="$(gcloud auth print-identity-token)"
  fi
  export CLOUD_RUN_ID_TOKEN
  SMOKE_MODE_ARGS=(--require-auth)
else
  unset CLOUD_RUN_ID_TOKEN ID_TOKEN || true
fi

echo "4/5 Ejecutando smoke tests (${AUTH_MODE}) contra ${SERVICE_URL}..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/smoke_test.py" \
  --url "${SERVICE_URL}" \
  "${SMOKE_MODE_ARGS[@]}" \
  --manifest "${ROOT_DIR}/release/manifest.json" \
  --input-example "${ROOT_DIR}/release/input_example.json" \
  --output-json "${OUT_DIR}/smoke_cloud.json" \
  --output-md "${OUT_DIR}/smoke_cloud.md"

echo "5/5 Ejecutando prueba de carga (${AUTH_MODE}) contra ${SERVICE_URL}/predict..."
"${PYTHON_BIN}" "${ROOT_DIR}/scripts/load_test.py" \
  --url "${SERVICE_URL}" \
  --endpoint /predict \
  --input-example "${ROOT_DIR}/release/input_example.json" \
  --requests "${LOAD_REQUESTS}" \
  --concurrencies "${LOAD_CONCURRENCIES}" \
  --warmup 3 \
  --output-json "${OUT_DIR}/load_cloud.json" \
  --output-md "${OUT_DIR}/load_cloud.md"

echo "Evidencias de nube guardadas en ${OUT_DIR}:"
ls -la "${OUT_DIR}"
