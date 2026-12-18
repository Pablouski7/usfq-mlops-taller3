# Taller 3 MLOps (USFQ MMIA 6024): despliegue en la nube con CI/CD, trazabilidad y seguridad

**Autor:** Pablo Herrera · **Curso:** Universidad San Francisco de Quito (USFQ), MMIA 6024 *Machine Learning Operations* (MLOps)

Este repositorio lleva a la nube el servicio reproducible de pronóstico semanal de afectación vial por cantón desarrollado en los Talleres 1 y 2. Mantiene una **arquitectura híbrida**: el entrenamiento, el versionamiento de datos con **DVC** y el registro en **MLflow** permanecen en entorno local (sin exponer datos crudos ni el store de MLflow en Git ni en el contenedor), mientras que el **bundle determinista del release** se almacena en **Google Cloud Storage (GCS) privado**, se verifica criptográficamente por **SHA-256** desde **GitHub Actions** con **Workload Identity Federation (WIF, sin llaves JSON)**, se construye y publica en **Artifact Registry** y se despliega en **Google Cloud Run autenticado por digest inmutable (`@sha256:...`)**.

> **Nota de trazabilidad del release:** todos los scripts y workflows leen dinámicamente el modelo, el número de versión (`v<N>`), los hashes y la ruta en GCS desde [`release/manifest.json`](release/manifest.json), sin fijar `v1` o `v2` en duro. El servicio desplegado en Cloud Run sirve `afectacion-vial-canton-semana` `v1` (`run_id` `78aee2dab9374a2985facd0627a1451e`) desde [`https://taller3-api-xmovolkgva-uc.a.run.app`](https://taller3-api-xmovolkgva-uc.a.run.app) (revisión `taller3-api-00002-zpk`, desplegada por digest inmutable en el run de CD [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754)).

---

## Mapa a la rúbrica del Taller 3 (100 pts)

| Criterio (Taller 3, 100 pts) | Puntos | Implementación, evidencia y documentación |
|---|---:|---|
| **Release y almacenamiento** | 20 | [`scripts/build_bundle.py`](scripts/build_bundle.py) (`.tar.gz` determinista + `bundle_manifest.json` con SHA-256 por archivo y del tar), [`scripts/publish_bundle.sh`](scripts/publish_bundle.sh) (subida a GCS privado con metadata SHA-256), [`scripts/fetch_and_verify_bundle.py`](scripts/fetch_and_verify_bundle.py) (descarga y validación estricta), [`tests/test_bundle.py`](tests/test_bundle.py) y sección *Release, GCS privado y linaje* |
| **CI** | 20 | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Python 3.12 con caché `pip`, `requirements-serve.txt`, verificación de `release/`, `pytest -m "not data and not mlflow"` y `docker build` sin push ni secretos), markers en [`pyproject.toml`](pyproject.toml), run verde [`50244542786`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244542786) |
| **CD** | 25 | [`.github/workflows/cd.yml`](.github/workflows/cd.yml) (WIF sin llaves con `google-github-actions/auth@v2`, descarga y validación de bundle desde GCS, pruebas de contrato, build + push a Artifact Registry por git SHA, resolución de digest `@sha256:...`, despliegue en Cloud Run por digest, smoke autenticado con ID token y artefacto de evidencias), run verde [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754) (`2m21s`) y artefacto en [`evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/) |
| **Servicio en la nube** | 25 | Cloud Run `taller3-api` en `us-central1` (`https://taller3-api-xmovolkgva-uc.a.run.app`, `--no-allow-unauthenticated`, `run-runtime`, `$PORT`), [`scripts/smoke_test.py`](scripts/smoke_test.py), [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh), acceso autorizado al docente (`roles/run.invoker`), evidencias locales en [`evidence/local/`](evidence/local/) y nube en [`evidence/cloud/`](evidence/cloud/) (`7/7 PASS`) |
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

| Eslabón del linaje | Valor verificado en despliegue (`v1`) |
|---|---|
| Commit desplegado en nube | `d7b2774fedad4fea3636d26d7e9745f6594fd535` (etiqueta Cloud Run `git-sha=d7b2774fedad`) |
| Run de CI verde | [`50244542786`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244542786) (`29 passed`, build Docker sin push) |
| Run de CD verde | [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754) (`workflow_dispatch`, `2m21s`, [`deploy_lineage.json`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/deploy_lineage.json)) |
| Bundle en GCS privado | `gs://usfq-mlops-t3-ph-releases/releases/afectacion-vial-canton-semana/v1/release-v1.tar.gz` (`152427 bytes`, [`bundle_summary.json`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/bundle_summary.json)) |
| SHA-256 del bundle (`tar.gz`) | `1a6ae2083223e4f1d055f422c83eb02cc2905c29bc452e64436ce8f6cebe7300` |
| Imagen en Artifact Registry (por digest) | `us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api@sha256:1807cec13c2ffe45db8c8c703b67503de191f8251887449d39c6d6b7ec4af68e` (manifiesto `linux/amd64` resuelto en revisión: `sha256:d9f42b9887f954da7d50be43612c04e3c7e8f364907573a80e2b259a361cafe8`) |
| Revisión y URL de Cloud Run | `taller3-api-00002-zpk` (`100%` tráfico) · `https://taller3-api-xmovolkgva-uc.a.run.app` ([`service_summary.json`](evidence/cloud/service_summary.json)) |
| Modelo registrado, versión y MLflow `run_id` | `afectacion-vial-canton-semana` `v1` (`@candidate`, `run_id` `78aee2dab9374a2985facd0627a1451e`) |
| SHA-256 de `model.joblib` | `48c4e404964ac9769888d2172ef49a783d05b879a84fbbbbbc6bcafad47289bf` |

---

## Flujo CI/CD en GitHub Actions

### Integración Continua — [`.github/workflows/ci.yml`](.github/workflows/ci.yml)

Se dispara en cada `push` y `pull_request` hacia `main` con permisos mínimos (`contents: read`) y **cero secretos**:

1. Configura Python 3.12 con caché de `pip` ligado a [`requirements-serve.txt`](requirements-serve.txt).
2. Instala únicamente las 8 dependencias mínimas de inferencia más `pytest` y `httpx` (sin `mlflow`, `optuna` ni `dvc`).
3. Ejecuta `python scripts/prepare_release.py --verify-only` para comprobar los hashes de `release/`.
4. Ejecuta `pytest -m "not data and not mlflow" -v`:
   - Las pruebas que dependen de `data/` local (recuperada con DVC) están marcadas con `@pytest.mark.data` en [`tests/test_bronze.py`](tests/test_bronze.py), [`tests/test_data_layers.py`](tests/test_data_layers.py), [`tests/test_gold.py`](tests/test_gold.py) y [`tests/test_quality.py`](tests/test_quality.py).
   - Las pruebas de auditoría/tracking que dependen del stack de entrenamiento están marcadas con `@pytest.mark.mlflow` en [`tests/test_audit.py`](tests/test_audit.py), [`tests/test_contract.py`](tests/test_contract.py) y [`tests/test_select.py`](tests/test_select.py), con imports diferidos dentro de las pruebas y `pytest.importorskip("mlflow.tracking")` + `skops`/`matplotlib`.
   - Así, CI valida todas las pruebas de contrato FastAPI (`tests/test_api.py`), integridad y determinación de bundle (`tests/test_bundle.py`), scripts de smoke/carga (`tests/test_smoke_load.py`), no fuga sintética (`tests/test_gold.py`, `tests/test_cv.py`, `tests/test_no_test_leak.py`) y métricas/calibración (`tests/test_metrics.py`).
5. Construye la imagen Docker (`docker build -t taller3-api:ci .`) **sin hacer push**, verificando que el [`Dockerfile`](Dockerfile) y [`.dockerignore`](.dockerignore) permanecen sanos.

- **Incidencia resuelta en el primer CI (run [`50244079102`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244079102)):** en el primer push falló la colección de `tests/test_audit.py` (`ModuleNotFoundError: skops`) y `tests/test_select.py` (`ModuleNotFoundError: matplotlib`) porque el directorio `./mlflow/` en la raíz del repositorio era importado por Python como paquete *namespace* PEP 420 al estar `.` en `pythonpath`, impidiendo que `pytest.importorskip("mlflow")` a nivel de módulo saltara la colección en un runner con solo `requirements-serve.txt`. Se corrigió en el commit `d7b2774` difiriendo los imports del stack de entrenamiento dentro de las funciones de prueba y comprobando `pytest.importorskip("mlflow.tracking")` + `skops`/`matplotlib`, tras lo cual el CI pasó en verde en el run [`50244542786`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244542786).

### Despliegue Continuo — [`.github/workflows/cd.yml`](.github/workflows/cd.yml)

Se dispara en `push` a `main` sobre rutas relevantes (`app/**`, `release/manifest.json`, `Dockerfile`, `.dockerignore`, `requirements-serve.txt`, scripts y pruebas de contrato/bundle) o manualmente vía `workflow_dispatch` (con inputs opcionales `release_version` y `expected_bundle_sha256`), con `concurrency` serializado (`cancel-in-progress: false`) y `permissions: {contents: read, id-token: write}`:

1. **Autenticación WIF:** intercambia el token OIDC de GitHub por credenciales temporales de `gh-deployer@usfq-mlops-t3-ph.iam.gserviceaccount.com` usando `google-github-actions/auth@v2`.
2. **Descarga y verificación del bundle:** ejecuta `scripts/fetch_and_verify_bundle.py` contra `gs://usfq-mlops-t3-ph-releases`, valida todos los SHA-256 y restaura `release/`.
3. **Pruebas de contrato contra el bundle descargado:** ejecuta `prepare_release.py --verify-only` y `pytest tests/test_api.py tests/test_bundle.py -v`.
4. **Build y push a Artifact Registry:** etiqueta con el commit (`us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api:${GITHUB_SHA}`), añade labels OCI de trazabilidad y hace `docker push`.
5. **Resolución de digest y despliegue inmutable en Cloud Run:** obtiene `sha256:...` con `gcloud artifacts docker images describe` y despliega `taller3-api` referenciando `...@sha256:...`, `--no-allow-unauthenticated`, `--service-account=run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com`, `--cpu=1`, `--memory=512Mi`, `--concurrency=20`, `--min-instances=0`, `--max-instances=3`.
6. **Smoke tests autenticados:** emite un OIDC ID token con `google-github-actions/auth@v2` (`token_format: id_token`, `id_token_audience: <SERVICE_URL>`) y ejecuta `scripts/smoke_test.py --require-auth`, comprobando rechazo sin token (`401`/`403`), `/health` (`200` + versión/SHA-256), `/predict` válido (`200`), `/predict` inválido (`422`), `/predict/canton` (`200`) y cantón inexistente (`404`).
7. **Artefactos de evidencia:** guarda `bundle_summary.json`, `deploy_lineage.json`, `smoke_cloud.json` y `smoke_cloud.md` como artefacto del workflow (`actions/upload-artifact@v4`).

- **Bootstrap de permisos mínimos y ejecución real de CD:** antes del primer despliegue desde GitHub Actions se creó el servicio `taller3-api` con la imagen base `us-docker.pkg.dev/cloudrun/container/hello` (revisión `taller3-api-00001-52s`, `--no-allow-unauthenticated`, rechazando `403` sin token) con el único objetivo de asignar `roles/run.invoker` a `gh-deployer` **acotado al servicio** (evitando conceder `roles/run.invoker` a nivel de proyecto; ver [`evidence/cloud/iam_policy.json`](evidence/cloud/iam_policy.json) y [`evidence/cloud/revisions.json`](evidence/cloud/revisions.json)). A continuación, el workflow CD (run [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754), `workflow_dispatch`, `2m21s`) completó el despliegue real por digest (`taller3-api-00002-zpk`) y los smoke tests autenticados `7/7 PASS` (artefacto archivado en [`evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/)).

---

## Servicio en la nube, smoke tests y acceso del docente

### Resultados de smoke tests

- **Contenedor local (`PORT=8080`, [`evidence/local/smoke_local.md`](evidence/local/smoke_local.md)):** `6/6 PASS` contra `taller3-api:local` (`151 MB` comprimida / `658 MB` en disco, [`evidence/local/docker_info.txt`](evidence/local/docker_info.txt)):
  - `GET /health` → `200` (`3.41 ms`, `afectacion-vial-canton-semana v1`, `64` features, `sha256=48c4e404964a...`)
  - `POST /predict` válido (`input_example[0]`) → `200` (`38.45 ms`, `pred=0`, `prob=0.001596`, `v1`)
  - `POST /predict` inválido (`{}` y `y_lag1=-1.0`) → `422` (`2.67 ms` / `1.47 ms`)
  - `POST /predict/canton` (`Quito`) → `200` (`32.05 ms`, `semana=2026-08-31`, `prob=0.116380`)
  - `POST /predict/canton` inexistente → `404` (`2.79 ms`)
- **Cloud Run (`taller3-api`, `us-central1`, `https://taller3-api-xmovolkgva-uc.a.run.app`):** **`7/7 PASS`** tanto en el paso de verificación automática del CD ([`cd_run_50244773754/.../smoke_cloud.md`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/smoke_cloud.md)) como en la auditoría externa con [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh) ([`evidence/cloud/smoke_cloud.md`](evidence/cloud/smoke_cloud.md)):
  - `GET /health` sin token → `403` (`427.86 ms`; acceso no autenticado rechazado por Cloud Run)
  - `GET /health` con ID token → `200` (`113.74 ms`, `afectacion-vial-canton-semana v1`, `64` features, `sha256=48c4e404964a...`)
  - `POST /predict` válido (`input_example[0]`) → `200` (`139.95 ms`, `pred=0`, `prob=0.0015955824758159013`, `v1`, idéntico bit a bit al contenedor local)
  - `POST /predict` inválido (`{}` y `y_lag1=-1.0`) → `422` (`106.10 ms` / `101.29 ms`)
  - `POST /predict/canton` (`Quito`) → `200` (`132.28 ms`, `semana=2026-08-31`, `prob=0.11637958321617337`, idéntico al contenedor local)
  - `POST /predict/canton` inexistente → `404` (`100.59 ms`)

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
SERVICE_URL="https://taller3-api-xmovolkgva-uc.a.run.app"
ID_TOKEN="$(gcloud auth print-identity-token)"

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

### Evidencia medida en Cloud Run (`us-central1`, `POST /predict`)

Ejecución autenticada de [`scripts/load_test.py`](scripts/load_test.py) contra `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (`N=80` peticiones por nivel, `320` peticiones totales, calentamiento de 3 peticiones: `254.96 ms`, `145.06 ms`, `146.23 ms`; detalle en [`evidence/cloud/load_cloud.json`](evidence/cloud/load_cloud.json) y [`evidence/cloud/load_cloud.md`](evidence/cloud/load_cloud.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 6.75 | 143.06 | 186.73 | 226.36 | 148.14 |
| 5 | 80 | 0 | 0.00% | 13.81 | 373.94 | 496.19 | 542.73 | 354.92 |
| 10 | 80 | 0 | 0.00% | 7.20 | 409.63 | 8538.11 | 10307.33 | 1343.99 |
| 20 | 80 | 0 | 0.00% | 33.46 | 669.13 | 860.85 | 918.68 | 571.60 |

### Comparación local vs Cloud Run y análisis de concurrencia/escalado

| Concurrencia | Throughput local (req/s) | Throughput Cloud Run (req/s) | p50 local / nube (ms) | p95 local / nube (ms) | Errores (local / nube) |
|---:|---:|---:|---:|---:|---:|
| 1 | 26.87 | 6.75 | 34.93 / 143.06 | 48.95 / 186.73 | 0% / 0% |
| 5 | 18.78 | 13.81 | 258.95 / 373.94 | 419.47 / 496.19 | 0% / 0% |
| 10 | 16.86 | 7.20 | 589.33 / 409.63 | 894.39 / 8538.11 | 0% / 0% |
| 20 | 20.91 | **33.46** | 925.75 / **669.13** | 1461.54 / **860.85** | 0% / 0% |

- **Configuración elegida:** `--cpu=1 --memory=512Mi --concurrency=20 --min-instances=0 --max-instances=3`.
- **Latencia base y efecto de red (`c=1` y `c=5`):** en una sola instancia local la inferencia `POST /predict` (`DataFrame` + `VotingClassifier` en `scikit-learn`, acotada por CPU en un proceso `uvicorn`) tarda `p50 = 34.93 ms`. En Cloud Run (`us-central1`), `c=1` marca `p50 = 143.06 ms` porque suma ~105 ms de latencia de red ida y vuelta (RTT desde Ecuador a Iowa) más la validación TLS/OIDC.
- **Cola de latencia en `c=10` (`p95 = 8.54 s`, `p99 = 10.31 s`, `max = 10.74 s`):** bajo concurrencia sostenida `c=10`, la utilización de CPU de la primera instancia superó el umbral de autoescalado de Cloud Run y el servicio lanzó instancias adicionales desde cero (*cold start* de Python + `scikit-learn` + carga de `model.joblib` y verificación SHA-256 en `lifespan`). Durante ese arranque en frío un subconjunto de peticiones hizo cola varios segundos, elevando `p95` y `p99` y reduciendo el throughput medio del tramo `c=10` a `7.20 req/s`, aunque la mediana se mantuvo en `409.63 ms` y **no se produjo ningún error (`0.00%`)**.
- **Ganancia de escalado horizontal en `c=20`:** inmediatamente después, con las instancias ya calientes en paralelo (hasta `--max-instances=3`), Cloud Run superó al contenedor local único tanto en rendimiento (`33.46 req/s` vs `20.91 req/s`, **+60%**) como en latencia (`p50 = 669.13 ms` vs `925.75 ms`, `p95 = 860.85 ms` vs `1461.54 ms`, **-41%**), confirmando el beneficio del escalado horizontal y el compromiso esperado de `--min-instances=0` (costo `$0.00` en reposo a cambio de *cold starts* ocasionales en picos; en un servicio con SLA estricto de cola se mitigaría con `--min-instances=1`).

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

# Recolectar evidencias de Cloud Run tras el despliegue (requiere sesión gcloud o ADC)
./scripts/cloud_evidence.sh
# Alternativa con credenciales Application Default Credentials (ADC) vía scripts/adc_id_token.py:
CLOUD_RUN_ID_TOKEN="$(python scripts/adc_id_token.py)" ./scripts/cloud_evidence.sh
```

La ficha completa del modelo (métricas de CV temporal y evaluación única en `test` con advertencia de prueba no ciega y caída de prevalencia `4.90×`, riesgos, sesgos y contrato E/S) se conserva en [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md).

---

### Fuentes de datos y condiciones de uso

Este proyecto utiliza datos públicos de la **Secretaría de Gestión de Riesgos (SGR)** —servicio ArcGIS `EVENT_ADV_HOST`, de acceso público y gratuito en `https://sgrportal.gestionderiesgos.gob.ec/server/rest/services/Hosted/EVENT_ADV_HOST/FeatureServer/0`— y del **Ministerio de Infraestructura y Transporte (MIT)** —capa «Eventos Adversos» de la Red Vial Estatal, de acceso público y gratuito en `https://services6.arcgis.com/7VeuPjsMUY1CwfEq/arcgis/rest/services/Eventos_Adversos/FeatureServer/0` (ítem ArcGIS Online `ee838fd5d8fc4e17a8152b3f1c8bd079`)—. Ninguna de estas dos fuentes declara una licencia explícita en sus metadatos (`licenseInfo`, `accessInformation` y `copyrightText` vacíos en el caso del MIT; sin publicación de estas capas en `datosabiertos.gob.ec`), por lo que **este repositorio no redistribuye los datos crudos**. Los archivos se obtienen directamente desde sus URL oficiales mediante el script de descarga incluido en el proyecto y su integridad se verifica contra sus hashes criptográficos **SHA-256** registrados en el manifiesto del repositorio (excluyendo además cualquier campo con datos personales en el procesamiento).

Las otras dos fuentes cuentan con licencia abierta explícita: **Open-Meteo Historical API / ERA5** (`CC BY 4.0`) y **geoBoundaries ECU ADM2** (`CC BY 3.0 IGO`).

---

## Uso de IA

En el desarrollo de este taller se usó **Hermes Agent** como agente principal de asistencia, con modelos de **Anthropic (Claude)** y **Google (Gemini, vía Antigravity)**. Todas las decisiones de diseño, cifras experimentales, pruebas y verificaciones de reproducibilidad fueron revisadas por el estudiante.
