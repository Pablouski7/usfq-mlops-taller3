# Taller 3 MLOps (USFQ MMIA 6024): despliegue en la nube con CI/CD, trazabilidad y seguridad

**Autor:** Pablo Herrera · **Curso:** Universidad San Francisco de Quito (USFQ), MMIA 6024 *Machine Learning Operations* (MLOps)

Este repositorio lleva a la nube el servicio reproducible de pronóstico semanal de afectación vial por cantón desarrollado en los Talleres 1 y 2. Mantiene una **arquitectura híbrida**: el entrenamiento, el versionamiento de datos con **DVC** y el registro en **MLflow** permanecen en entorno local (sin exponer datos crudos ni el store de MLflow en Git ni en el contenedor), mientras que el **bundle determinista del release** se almacena en **Google Cloud Storage (GCS) privado**, se verifica criptográficamente por **SHA-256** desde **GitHub Actions** con **Workload Identity Federation (WIF, sin llaves JSON)**, se construye y publica en **Artifact Registry** y se despliega en **Google Cloud Run autenticado por digest inmutable (`@sha256:...`)**.

> **Nota de trazabilidad del release:** todos los scripts y workflows leen dinámicamente el modelo, el número de versión (`v<N>`), los hashes y la ruta en GCS desde [`release/manifest.json`](release/manifest.json), sin fijar `v1` o `v2` en duro. Al momento de preparar este repositorio base, el manifiesto referencia `afectacion-vial-canton-semana` `v1` (`run_id` `78aee2dab9374a2985facd0627a1451e`). Las evidencias ejecutadas contra Cloud Run tras el primer despliegue se completan en los espacios marcados como `PENDIENTE(evidencia nube)`.

---

## Mapa a la rúbrica del Taller 3 (100 pts)

| Criterio (Taller 3, 100 pts) | Puntos | Implementación, evidencia y documentación |
|---|---:|---|
| **Release y almacenamiento** | 20 | [`scripts/build_bundle.py`](scripts/build_bundle.py) (`.tar.gz` determinista + `bundle_manifest.json` con SHA-256 por archivo y del tar), [`scripts/publish_bundle.sh`](scripts/publish_bundle.sh) (subida a GCS privado con metadata SHA-256), [`scripts/fetch_and_verify_bundle.py`](scripts/fetch_and_verify_bundle.py) (descarga y validación estricta), [`tests/test_bundle.py`](tests/test_bundle.py) y sección *Release, GCS privado y linaje* |
| **CI** | 20 | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Python 3.12 con caché `pip`, `requirements-serve.txt`, verificación de `release/`, `pytest -m "not data and not mlflow"` y `docker build` sin push ni secretos), markers en [`pyproject.toml`](pyproject.toml) |
| **CD** | 25 | [`.github/workflows/cd.yml`](.github/workflows/cd.yml) (WIF sin llaves con `google-github-actions/auth@v2`, descarga y validación de bundle desde GCS, pruebas de contrato, build + push a Artifact Registry por git SHA, resolución de digest `@sha256:...`, despliegue en Cloud Run por digest, smoke autenticado con ID token y artefacto de evidencias) |
| **Servicio en la nube** | 25 | Cloud Run `taller3-api` en `us-central1` (`--no-allow-unauthenticated`, `run-runtime`, `$PORT`), [`scripts/smoke_test.py`](scripts/smoke_test.py), [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh), acceso autorizado al docente (`roles/run.invoker`), evidencias locales en [`evidence/local/`](evidence/local/) y nube en `evidence/cloud/` (`PENDIENTE(evidencia nube)`) |
| **Escalabilidad y operación** | 10 | [`scripts/load_test.py`](scripts/load_test.py) (`asyncio` + `httpx`, concurrencias `1/5/10/20`, `p50/p95/p99`, errores y throughput), análisis de concurrencia y escalado, estimación de costos en `us-central1`, procedimiento de rollback y arquitectura híbrida con diagrama |

---

## Arquitectura híbrida

El entrenamiento y los datos fuente (SGR, MIT, ERA5, geoBoundaries) se mantienen fuera de Git y fuera de la nube pública, gestionados localmente con **DVC + MLflow**. A GCP únicamente sube el **bundle de inferencia verificado por SHA-256** (modelo `joblib`, metadatos, esquema, ejemplos, tabla precomputada de cantones, `manifest.json` y `requirements-serve.txt`), sin `mlflow`, sin datos crudos ni columnas personales.

```mermaid
flowchart LR
    subgraph LOCAL["Entorno local (Entrenamiento y gobernanza)"]
        DVC["DVC: data/ bronze, silver, gold"]
        MLF["MLflow Model Registry (candidate)"]
        REL["release/ + manifest.json"]
        BLD["scripts/build_bundle.py + publish_bundle.sh"]
        DVC --> MLF --> REL --> BLD
    end

    subgraph GH["GitHub (Código y CI/CD)"]
        REPO["Repo público Pablouski7/usfq-mlops-taller3"]
        CI["ci.yml: pytest (-m not data/mlflow) + docker build"]
        CD["cd.yml: WIF OIDC -> fetch GCS -> pytest -> build/push -> deploy digest -> smoke"]
        REPO --> CI
        REPO --> CD
    end

    subgraph GCP["Google Cloud Platform (proyecto usfq-mlops-t3-ph, us-central1)"]
        GCS["GCS privado gs://usfq-mlops-t3-ph-releases (UBLA, PAP, versionado)"]
        WIF["Workload Identity Federation (pool github / github-oidc)"]
        AR["Artifact Registry us-central1-docker.pkg.dev/.../taller3"]
        CR["Cloud Run taller3-api (--no-allow-unauthenticated, @sha256:digest)"]
        WIF --> CD
        GCS --> CD
        CD --> AR
        AR --> CR
    end

    BLD -->|"tar.gz determinista + SHA-256 metadata"| GCS
    USER["Docente / Cliente autorizado (roles/run.invoker + OIDC ID token)"] -->|"Authorization: Bearer ID_TOKEN"| CR
```

---

## Release, almacenamiento privado en GCS y linaje

### Empaquetado determinista y publicación

1. [`scripts/build_bundle.py`](scripts/build_bundle.py) verifica primero los SHA-256 internos de `release/` contra [`release/manifest.json`](release/manifest.json) y genera `release-v<N>.tar.gz` con orden alfabético fijo, `mtime=0`, `uid=0`, `gid=0` y cabecera gzip sin timestamp (`mtime=0`), garantizando reproducibilidad bit a bit. Además escribe `bundle_manifest.json` con el SHA-256 de cada archivo y del `.tar.gz`.
   - Contenido del bundle: `model.joblib`, `metadata.json`, `schema.json`, `canton_features_futuro.json`, `input_example.json`, `manifest.json` y `requirements-serve.txt`.
2. [`scripts/publish_bundle.sh`](scripts/publish_bundle.sh) construye el bundle y lo sube al bucket privado `gs://usfq-mlops-t3-ph-releases/releases/<modelo>/v<N>/` adjuntando el `sha256` del bundle, modelo, versión y `run_id` en la metadata personalizada del objeto (`--custom-metadata`).
3. [`scripts/fetch_and_verify_bundle.py`](scripts/fetch_and_verify_bundle.py) descarga `bundle_manifest.json` y `release-v<N>.tar.gz` desde GCS (o desde `--source-dir` en modo offline), valida el SHA-256 del `.tar.gz`, extrae con protección contra *path traversal*, comprueba el SHA-256 y tamaño de cada archivo interno, valida los hashes internos de `manifest.json` y verifica coherencia con el `manifest.json` del commit antes de poblar `release/`. Ante cualquier discrepancia termina con código distinto de cero.

Comandos de empaquetado, publicación y recuperación:

```bash
# 1. Construir bundle determinista localmente
python scripts/build_bundle.py

# 2. Simular publicación a GCS sin subir objetos
./scripts/publish_bundle.sh --dry-run

# 3. Publicar bundle en el bucket privado (requiere credenciales GCP autorizadas)
./scripts/publish_bundle.sh

# 4. Descargar desde GCS, verificar todos los SHA-256 y restaurar release/
python scripts/fetch_and_verify_bundle.py --bucket usfq-mlops-t3-ph-releases
```

### Cadena de linaje extremo a extremo

Cada despliegue enlaza de forma inmutable cinco eslabones verificables:

```text
Git commit (GITHUB_SHA)
  ──► Bundle GCS (gs://usfq-mlops-t3-ph-releases/releases/<modelo>/v<N>/release-v<N>.tar.gz + bundle_sha256)
    ──► Imagen Docker en Artifact Registry (.../taller3/taller3-api@sha256:<DIGEST>)
      ──► Revisión inmutable de Cloud Run (taller3-api-0000X-xxx, labels git-sha + model-version)
        ──► Respuesta GET /health y POST /predict (model_version, run_id, model_sha256)
```

| Eslabón del linaje | Valor actual / despliegue |
|---|---|
| Modelo registrado y versión | `afectacion-vial-canton-semana` `v1` (`@candidate`, leído de [`release/manifest.json`](release/manifest.json)) |
| MLflow `run_id` | `78aee2dab9374a2985facd0627a1451e` |
| SHA-256 de `model.joblib` | `48c4e404964ac9769888d2172ef49a783d05b879a84fbbbbbc6bcafad47289bf` |
| SHA-256 del bundle local (`v1`) | `1a6ae2083223e4f1d055f422c83eb02cc2905c29bc452e64436ce8f6cebe7300` (`152427 bytes`) |
| Commit desplegado en nube | `PENDIENTE(evidencia nube)` |
| URI y generación del bundle en GCS | `PENDIENTE(evidencia nube)` |
| Digest de imagen en Artifact Registry | `PENDIENTE(evidencia nube)` |
| Revisión y URL de Cloud Run | `PENDIENTE(evidencia nube)` |

---

## Flujo CI/CD en GitHub Actions

### Integración Continua — [`.github/workflows/ci.yml`](.github/workflows/ci.yml)

Se dispara en cada `push` y `pull_request` hacia `main` con permisos mínimos (`contents: read`) y **cero secretos**:

1. Configura Python 3.12 con caché de `pip` ligado a [`requirements-serve.txt`](requirements-serve.txt).
2. Instala únicamente las 8 dependencias mínimas de inferencia más `pytest` y `httpx` (sin `mlflow`, `optuna` ni `dvc`).
3. Ejecuta `python scripts/prepare_release.py --verify-only` para comprobar los hashes de `release/`.
4. Ejecuta `pytest -m "not data and not mlflow" -v`:
   - Las pruebas que dependen de `data/` local (recuperada con DVC) están marcadas con `@pytest.mark.data` en [`tests/test_bronze.py`](tests/test_bronze.py), [`tests/test_data_layers.py`](tests/test_data_layers.py), [`tests/test_gold.py`](tests/test_gold.py) y [`tests/test_quality.py`](tests/test_quality.py).
   - Las pruebas de auditoría/tracking que importan `mlflow` están marcadas con `@pytest.mark.mlflow` (con `pytest.importorskip("mlflow")`) en [`tests/test_audit.py`](tests/test_audit.py), [`tests/test_contract.py`](tests/test_contract.py) y [`tests/test_select.py`](tests/test_select.py).
   - Así, CI valida todas las pruebas de contrato FastAPI (`tests/test_api.py`), integridad y determinación de bundle (`tests/test_bundle.py`), scripts de smoke/carga (`tests/test_smoke_load.py`), no fuga sintética (`tests/test_gold.py`, `tests/test_cv.py`, `tests/test_no_test_leak.py`) y métricas/calibración (`tests/test_metrics.py`).
5. Construye la imagen Docker (`docker build -t taller3-api:ci .`) **sin hacer push**, verificando que el [`Dockerfile`](Dockerfile) y [`.dockerignore`](.dockerignore) permanecen sanos.

### Despliegue Continuo — [`.github/workflows/cd.yml`](.github/workflows/cd.yml)

Se dispara en `push` a `main` sobre rutas relevantes (`app/**`, `release/manifest.json`, `Dockerfile`, `.dockerignore`, `requirements-serve.txt`, scripts y pruebas de contrato/bundle) o manualmente vía `workflow_dispatch` (con inputs opcionales `release_version` y `expected_bundle_sha256`), con `concurrency` serializado (`cancel-in-progress: false`) y `permissions: {contents: read, id-token: write}`:

1. **Autenticación WIF:** intercambia el token OIDC de GitHub por credenciales temporales de `gh-deployer@usfq-mlops-t3-ph.iam.gserviceaccount.com` usando `google-github-actions/auth@v2`.
2. **Descarga y verificación del bundle:** ejecuta `scripts/fetch_and_verify_bundle.py` contra `gs://usfq-mlops-t3-ph-releases`, valida todos los SHA-256 y restaura `release/`.
3. **Pruebas de contrato contra el bundle descargado:** ejecuta `prepare_release.py --verify-only` y `pytest tests/test_api.py tests/test_bundle.py -v`.
4. **Build y push a Artifact Registry:** etiqueta con el commit (`us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api:${GITHUB_SHA}`), añade labels OCI de trazabilidad y hace `docker push`.
5. **Resolución de digest y despliegue inmutable en Cloud Run:** obtiene `sha256:...` con `gcloud artifacts docker images describe` y despliega `taller3-api` referenciando `...@sha256:...`, `--no-allow-unauthenticated`, `--service-account=run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com`, `--cpu=1`, `--memory=512Mi`, `--concurrency=20`, `--min-instances=0`, `--max-instances=3`.
6. **Smoke tests autenticados:** emite un OIDC ID token con `google-github-actions/auth@v2` (`token_format: id_token`, `id_token_audience: <SERVICE_URL>`) y ejecuta `scripts/smoke_test.py --require-auth`, comprobando rechazo sin token (`401`/`403`), `/health` (`200` + versión/SHA-256), `/predict` válido (`200`), `/predict` inválido (`422`), `/predict/canton` (`200`) y cantón inexistente (`404`).
7. **Artefactos de evidencia:** guarda `bundle_summary.json`, `deploy_lineage.json`, `smoke_cloud.json` y `smoke_cloud.md` como artefacto del workflow (`actions/upload-artifact@v4`).

---

## Servicio en la nube, smoke tests y acceso del docente

### Resultados de smoke tests

- **Contenedor local (`PORT=8080`, [`evidence/local/smoke_local.md`](evidence/local/smoke_local.md)):** `6/6 PASS` contra `taller3-api:local` (`151 MB` comprimida / `658 MB` en disco, [`evidence/local/docker_info.txt`](evidence/local/docker_info.txt)):
  - `GET /health` → `200` (`3.41 ms`, `afectacion-vial-canton-semana v1`, `64` features, `sha256=48c4e404964a...`)
  - `POST /predict` válido (`input_example[0]`) → `200` (`38.45 ms`, `pred=0`, `prob=0.001596`, `v1`)
  - `POST /predict` inválido (`{}` y `y_lag1=-1.0`) → `422` (`2.67 ms` / `1.47 ms`)
  - `POST /predict/canton` (`Quito`) → `200` (`32.05 ms`, `semana=2026-08-31`, `prob=0.116380`)
  - `POST /predict/canton` inexistente → `404` (`2.79 ms`)
- **Cloud Run (`taller3-api`, `us-central1`):** `PENDIENTE(evidencia nube)` (se poblará en `evidence/cloud/` con [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh) tras el primer despliegue).

### Acceso autorizado al docente

El servicio se despliega con `--no-allow-unauthenticated` (no existe acceso público). Para autorizar al docente con el principio de mínimo privilegio (`roles/run.invoker` exclusivamente sobre el servicio):

```bash
gcloud run services add-iam-policy-binding taller3-api \
  --project=usfq-mlops-t3-ph \
  --region=us-central1 \
  --member="user:DOCENTE_EMAIL" \
  --role="roles/run.invoker"
```

Verificación desde la cuenta autorizada del docente:

```bash
SERVICE_URL="PENDIENTE(evidencia nube)"
ID_TOKEN="$(gcloud auth print-identity-token --audiences="${SERVICE_URL}")"

# 1. Sin token debe responder 401 o 403
curl -sS -o /dev/null -w "%{http_code}\n" "${SERVICE_URL}/health"

# 2. Con token OIDC debe responder 200 y la versión del modelo
curl -sS -H "Authorization: Bearer ${ID_TOKEN}" "${SERVICE_URL}/health"

# 3. Inferencia válida por cantón
curl -sS -X POST "${SERVICE_URL}/predict/canton" \
  -H "Authorization: Bearer ${ID_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"canton":"Quito"}'

# 4. Entrada inválida debe responder 422
curl -sS -i -X POST "${SERVICE_URL}/predict" \
  -H "Authorization: Bearer ${ID_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{}'
```

---

## Pruebas de carga, concurrencia y escalado

### Evidencia medida en contenedor local (`PORT=8080`, `POST /predict`)

Ejecución de [`scripts/load_test.py`](scripts/load_test.py) (`N=80` peticiones por nivel, `320` peticiones totales, calentamiento de 3 peticiones: `81.53 ms`, `56.02 ms`, `40.47 ms`; detalle en [`evidence/local/load_local.json`](evidence/local/load_local.json) y [`evidence/local/load_local.md`](evidence/local/load_local.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 26.87 | 34.93 | 48.95 | 69.56 | 37.16 |
| 5 | 80 | 0 | 0.00% | 18.78 | 258.95 | 419.47 | 475.56 | 264.52 |
| 10 | 80 | 0 | 0.00% | 16.86 | 589.33 | 894.39 | 982.00 | 585.54 |
| 20 | 80 | 0 | 0.00% | 20.91 | 925.75 | 1461.54 | 1560.12 | 933.31 |

### Evidencia medida en Cloud Run (`us-central1`)

`PENDIENTE(evidencia nube)` — se generará con [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh) en `evidence/cloud/load_cloud.{json,md}`.

### Decisiones de concurrencia y escalado en Cloud Run

- **Configuración elegida:** `--cpu=1 --memory=512Mi --concurrency=20 --min-instances=0 --max-instances=3`.
- **Justificación técnica:** como muestra la tabla local, la inferencia `POST /predict` (construcción de `DataFrame` + `VotingClassifier` en `scikit-learn`) es mayoritariamente limitada por CPU en un solo proceso `uvicorn`: con `c=1` cada inferencia tarda ~35 ms (`p50`), y al elevar la concurrencia dentro de una sola instancia las peticiones hacen cola de forma lineal hasta `p95 ≈ 1.46 s` en `c=20` (con `0%` de errores).
- Fijar `--concurrency=20` evita saturar una sola instancia por encima de ~1.5 s de latencia p95 y permite que Cloud Run escale horizontalmente hasta `--max-instances=3` (capacidad agregada de ~60 peticiones simultáneas y tope estricto de gasto).
- Fijar `--min-instances=0` reduce el costo en reposo a `$0.00` (aprovechando el *scale-to-zero* para una carga académica semanal) aceptando un *cold start* inicial al despertar una instancia tras inactividad.

---

## Estimación de costos en GCP (`us-central1`)

Tarifas públicas oficiales de Google Cloud para la región **`us-central1` (Iowa)** consultadas el **2026-12-18** en las páginas oficiales de precios ([Cloud Run Pricing](https://cloud.google.com/run/pricing), [Artifact Registry Pricing](https://cloud.google.com/artifact-registry/pricing), [Cloud Storage Pricing](https://cloud.google.com/storage/pricing) y [Google Cloud Free Tier](https://cloud.google.com/free/docs/free-cloud-features)):

| Servicio (`us-central1`) | Cuota gratuita mensual (Free Tier) | Tarifa estándar sobre cuota | Uso estimado del taller (académico) | Costo mensual estimado |
|---|---|---|---|---:|
| **Cloud Run** (facturación por petición, `1 vCPU`, `512 MiB`, `min-instances=0`) | `2,000,000` peticiones, `180,000` vCPU-s, `360,000` GiB-s | `$0.40 / 1M` req · `$0.000024 / vCPU-s` · `$0.0000025 / GiB-s` | `< 5,000` req/mes (~`250` vCPU-s, ~`125` GiB-s) | **$0.00** (dentro de Free Tier) |
| **Artifact Registry** (Docker estándar) | `0.5 GiB-mes` de almacenamiento; tráfico intra-región `us-central1` gratis | `$0.10 / GiB-mes` | 1–3 imágenes slim (`~151 MB` comprimida c/u ≈ `0.15–0.45 GiB`) | **$0.00 – $0.05** |
| **Cloud Storage** (Standard, bucket privado versionado) | `5 GB-mes` de almacenamiento (`us-central1`/`us-east1`/`us-west1`) | `$0.020 / GiB-mes` · Ops Clase A `$0.005 / 1k` · Clase B `$0.0004 / 1k` | Bundles de ~`152 KB` c/u (`< 5 MB` totales) + `< 200` ops/mes | **< $0.01** |
| **Total estimado (uso académico)** | — | — | Proyecto `usfq-mlops-t3-ph` con alerta de presupuesto de **$5 USD** | **~$0.00 – $0.06 / mes** |

Escenario hipotético fuera de Free Tier (ejemplo: `100,000` inferencias/mes con `50 ms` promedio en `1 vCPU` / `0.5 GiB`): consumiría `5,000 vCPU-s` y `2,500 GiB-s`, manteniéndose igualmente dentro de las cuotas gratuitas mensuales de Cloud Run (`180k vCPU-s`, `360k GiB-s`, `2M` peticiones). Incluso pagando tarifas plenas sin Free Tier, esas `100,000` peticiones costarían `$0.04` (peticiones) + `$0.12` (vCPU) + `$0.006` (memoria) ≈ **`$0.17 / mes`**.

---

## Procedimiento de rollback

Se contemplan dos niveles de reversión, preservando siempre la trazabilidad completa:

### 1. Rollback inmediato de tráfico a una revisión anterior en Cloud Run (segundos)

```bash
# Listar revisiones disponibles y sus etiquetas (git-sha, model-version)
gcloud run revisions list \
  --service=taller3-api \
  --project=usfq-mlops-t3-ph \
  --region=us-central1

# Redirigir el 100% del tráfico a la revisión estable anterior
gcloud run services update-traffic taller3-api \
  --project=usfq-mlops-t3-ph \
  --region=us-central1 \
  --to-revisions="<REVISION_ESTABLE_ANTERIOR>=100"
```

### 2. Rollback declarativo por digest inmutable o versión anterior de bundle

- **Por digest anterior en Artifact Registry:**
  ```bash
  gcloud run deploy taller3-api \
    --project=usfq-mlops-t3-ph \
    --region=us-central1 \
    --image="us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api@sha256:<DIGEST_ANTERIOR>" \
    --no-allow-unauthenticated \
    --service-account="run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com"
  ```
- **Por bundle versionado en GCS:** cada versión se almacena en su propio prefijo (`gs://usfq-mlops-t3-ph-releases/releases/<modelo>/v<N>/`) dentro de un bucket con **versionado de objetos activado**. Desde GitHub Actions (`workflow_dispatch` en [`.github/workflows/cd.yml`](.github/workflows/cd.yml)) se puede re-desplegar cualquier `release_version` anterior indicando además su `expected_bundle_sha256`, o revertir `release/manifest.json` en Git con `git revert`.

---

## Seguridad y principio de mínimo privilegio

- **Sin llaves estáticas ni secretos en el repositorio:** GitHub Actions autentica mediante **Workload Identity Federation (WIF)** restringido por condición de atributo exclusivamente a `assertion.repository == 'Pablouski7/usfq-mlops-taller3'`. No existen archivos JSON de cuentas de servicio ni secretos estáticos en el repo.
- **Separación de identidades (PoLP):**
  - `gh-deployer@usfq-mlops-t3-ph.iam.gserviceaccount.com` (usada por CD): `roles/artifactregistry.writer` acotado al repo `taller3`, `roles/storage.objectViewer` acotado al bucket `usfq-mlops-t3-ph-releases`, `roles/run.developer`, `roles/iam.serviceAccountUser` acotado a `run-runtime` y `roles/run.invoker` para los smoke tests autenticados.
  - `run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com` (identidad de ejecución de Cloud Run): **sin roles en GCP**, porque el bundle verificado se empaqueta en la imagen durante CD y la API no accede a GCS ni a APIs externas en tiempo de inferencia.
- **Almacenamiento privado:** el bucket `gs://usfq-mlops-t3-ph-releases` opera con *Uniform Bucket-Level Access* (UBLA), *Public Access Prevention* (PAP) y versionado de objetos.
- **Servicio autenticado y contenedor no root:** Cloud Run se despliega con `--no-allow-unauthenticated`; el contenedor corre bajo el usuario no privilegiado `appuser` y valida el SHA-256 de `model.joblib` y `canton_features_futuro.json` en `lifespan` antes de atender peticiones.
- **Privacidad y exclusión de datos:** `data/`, `mlflow/tracking/` y el JSON crudo del MIT (con campos de nombres personales) nunca entran al repo ni a la imagen Docker.

---

## Evidencias y ejecución local

```bash
# Verificar integridad del release y suite de pruebas CI (sin data/ ni MLflow)
python scripts/prepare_release.py --verify-only
pytest -m "not data and not mlflow" -v

# Construir y ejecutar el contenedor localmente en el puerto 8080 (igual que Cloud Run)
docker build -t taller3-api:local .
docker run -d --rm --name t3-local-api -e PORT=8080 -p 8080:8080 taller3-api:local

# Ejecutar smoke tests y prueba de carga locales
python scripts/smoke_test.py --url http://127.0.0.1:8080 \
  --output-json evidence/local/smoke_local.json --output-md evidence/local/smoke_local.md
python scripts/load_test.py --url http://127.0.0.1:8080 --requests 80 --concurrencies 1,5,10,20 \
  --output-json evidence/local/load_local.json --output-md evidence/local/load_local.md

# Detener el contenedor local
docker rm -f t3-local-api

# Recolectar evidencias de Cloud Run tras el despliegue (requiere sesión gcloud autorizada)
./scripts/cloud_evidence.sh
```

La ficha completa del modelo (métricas de CV temporal y evaluación única en `test` con advertencia de prueba no ciega y caída de prevalencia `4.90×`, riesgos, sesgos y contrato E/S) se conserva en [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md).

---

### Fuentes de datos y condiciones de uso

Este proyecto utiliza datos públicos de la **Secretaría de Gestión de Riesgos (SGR)** —servicio ArcGIS `EVENT_ADV_HOST`, de acceso público y gratuito en `https://sgrportal.gestionderiesgos.gob.ec/server/rest/services/Hosted/EVENT_ADV_HOST/FeatureServer/0`— y del **Ministerio de Infraestructura y Transporte (MIT)** —capa «Eventos Adversos» de la Red Vial Estatal, de acceso público y gratuito en `https://services6.arcgis.com/7VeuPjsMUY1CwfEq/arcgis/rest/services/Eventos_Adversos/FeatureServer/0` (ítem ArcGIS Online `ee838fd5d8fc4e17a8152b3f1c8bd079`)—. Ninguna de estas dos fuentes declara una licencia explícita en sus metadatos (`licenseInfo`, `accessInformation` y `copyrightText` vacíos en el caso del MIT; sin publicación de estas capas en `datosabiertos.gob.ec`), por lo que **este repositorio no redistribuye los datos crudos**. Los archivos se obtienen directamente desde sus URL oficiales mediante el script de descarga incluido en el proyecto y su integridad se verifica contra sus hashes criptográficos **SHA-256** registrados en el manifiesto del repositorio (excluyendo además cualquier campo con datos personales en el procesamiento).

Las otras dos fuentes cuentan con licencia abierta explícita: **Open-Meteo Historical API / ERA5** (`CC BY 4.0`) y **geoBoundaries ECU ADM2** (`CC BY 3.0 IGO`).

---

## Uso de IA

En el desarrollo de este taller se usó **Hermes Agent** como agente principal de asistencia, con modelos de **Anthropic (Claude)** y **Google (Gemini, vía Antigravity)**. Todas las decisiones de diseño, cifras experimentales, pruebas y verificaciones de reproducibilidad fueron revisadas por el estudiante.
