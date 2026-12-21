# Taller 3 MLOps (USFQ MMIA 6024): despliegue en la nube con CI/CD, trazabilidad y seguridad

**Autor:** Pablo Herrera · **Curso:** Universidad San Francisco de Quito (USFQ), MMIA 6024 *Machine Learning Operations* (MLOps)

Este repositorio lleva a la nube el servicio reproducible de pronóstico semanal de afectación vial por cantón desarrollado en los Talleres 1 y 2. Mantiene una **arquitectura híbrida**: el entrenamiento, el versionamiento de datos con **DVC** y el registro en **MLflow** permanecen en entorno local (sin exponer datos crudos ni el store de MLflow en Git ni en el contenedor), mientras que el **bundle determinista del release** se almacena en **Google Cloud Storage (GCS) privado**, se verifica criptográficamente por **SHA-256** desde **GitHub Actions** con **Workload Identity Federation (WIF, sin llaves JSON)**, se construye y publica en **Artifact Registry** y se despliega en **Google Cloud Run por digest inmutable (`@sha256:...`)**. Para la entrega, el servicio es **público** (`allUsers` con `roles/run.invoker`, autorizado por el docente) y se puede probar sin credenciales.

> **Nota de trazabilidad del release:** todos los scripts y workflows leen dinámicamente el modelo, el número de versión (`v<N>`), los hashes y la ruta en GCS desde [`release/manifest.json`](release/manifest.json), sin fijar `v1` o `v2` en duro. El servicio desplegado en Cloud Run sirve `afectacion-vial-canton-semana` **`v2` (`@candidate`, `61` features SGR-only)** (`run_id` `70a4ccd3ed7b461c8128651649b5bb17`) desde [`https://taller3-api-xmovolkgva-uc.a.run.app`](https://taller3-api-xmovolkgva-uc.a.run.app) (revisión `taller3-api-00005-vsr`, desplegada por digest inmutable en el run de CD [`50716860833`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860833) con acceso público y front web en la raíz; la revisión pública previa sin front `taller3-api-00004-tgh`, la revisión `v2` autenticada `taller3-api-00003-k9g` y la revisión `v1` `taller3-api-00002-zpk` se conservan para rollback).

---

## Mapa a la rúbrica del Taller 3 (100 pts)

| Criterio (Taller 3, 100 pts) | Puntos | Implementación, evidencia y documentación |
|---|---:|---|
| **Release y almacenamiento** | 20 | [`scripts/build_bundle.py`](scripts/build_bundle.py) (`.tar.gz` determinista + `bundle_manifest.json` con SHA-256 por archivo y del tar), [`scripts/publish_bundle.sh`](scripts/publish_bundle.sh) (subida a GCS privado con metadata SHA-256), [`scripts/fetch_and_verify_bundle.py`](scripts/fetch_and_verify_bundle.py) (descarga y validación estricta), [`tests/test_bundle.py`](tests/test_bundle.py) y sección *Release, GCS privado y linaje* |
| **CI** | 20 | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Python 3.12 con caché `pip`, `requirements-serve.txt`, verificación de `release/`, `pytest -m "not data and not mlflow"` y `docker build` sin push ni secretos), markers en [`pyproject.toml`](pyproject.toml), runs verdes en cada push (ver tabla de linaje; primer run verde `v1`: [`50244542786`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244542786)) |
| **CD** | 25 | [`.github/workflows/cd.yml`](.github/workflows/cd.yml) (WIF sin llaves con `google-github-actions/auth@v2`, descarga y validación de bundle desde GCS, pruebas de contrato, build + push a Artifact Registry por git SHA, resolución de digest `@sha256:...`, despliegue en Cloud Run por digest, smoke tests contra la URL pública y artefacto de evidencias), run verde actual [`50716860833`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860833) con artefacto en [`evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/`](evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/) (previos: público sin front [`50500547807`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50500547807), `v2` autenticado [`50361215291`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50361215291)) |
| **Servicio en la nube** | 25 | Cloud Run `taller3-api` en `us-central1` (`https://taller3-api-xmovolkgva-uc.a.run.app`, acceso público `allUsers` → `roles/run.invoker`, `run-runtime`, `$PORT`), [`scripts/smoke_test.py`](scripts/smoke_test.py), [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh), acceso del docente sin credenciales y **front web mínimo** en la raíz del servicio (sección *Acceso del docente*), evidencias locales en [`evidence/local/`](evidence/local/) y nube en [`evidence/cloud/`](evidence/cloud/) (`7/7 PASS`) |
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
        CR["Cloud Run taller3-api (público: allUsers run.invoker, @sha256:digest)"]
        WIF --> CD
        GCS --> CD
        CD --> AR
        AR --> CR
    end

    BLD -->|"tar.gz determinista + SHA-256 metadata"| GCS
    USER["Docente / cliente HTTP"] -->|"HTTPS sin credenciales"| CR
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

| Eslabón del linaje | Valor verificado en despliegue (`v2` actual) |
|---|---|
| Commit desplegado en nube | `6054891a8376bb76204b4cc2ccd485a13a3355cf` (etiqueta Cloud Run `git-sha=6054891a8376`, `model-version=v2`); el modelo y el bundle son los mismos desde el commit `3835ab4`; este commit añade el front web (`/`, `/cantones`, `/ranking`) sin tocar `/health`, `/predict` ni `/predict/canton` |
| Run de CI verde | [`50716860920`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860920) (`36 passed`, build Docker sin push; previos: [`50500547798`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50500547798), [`50361215218`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50361215218)) |
| Run de CD verde | [`50716860833`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860833) ([`deploy_lineage.json`](evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/deploy_lineage.json)) |
| Bundle en GCS privado | `gs://usfq-mlops-t3-ph-releases/releases/afectacion-vial-canton-semana/v2/release-v2.tar.gz` (`277910 bytes`, [`bundle_summary.json`](evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/bundle_summary.json)) |
| SHA-256 del bundle (`tar.gz`) | `8f205068ec01db7c43cd048fc38f7f6c1f7834e082ab8f0e086c191daa72c7d4` |
| Imagen en Artifact Registry (por digest) | `us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api@sha256:40e3a86dc240835c3908e45ad9b60e2df85611eda28868cdf3c96ba852c67f84` (el mismo digest figura en la revisión, [`service_summary.json`](evidence/cloud/service_summary.json); imágenes previas: pública sin front `@sha256:4ee4a890...`, `v2` autenticada `@sha256:295e1545...`) |
| Revisión y URL de Cloud Run | `taller3-api-00005-vsr` (`100%` tráfico) · `https://taller3-api-xmovolkgva-uc.a.run.app` ([`service_summary.json`](evidence/cloud/service_summary.json)) |
| Modelo registrado, versión y MLflow `run_id` | `afectacion-vial-canton-semana` `v2` (`@candidate`, `run_id` `70a4ccd3ed7b461c8128651649b5bb17`, `61` features SGR-only; en el servidor MLflow de Pandora el run migrado es `415b6fa2038a47e6907b59d3afb06b64`, enlazado por la etiqueta `run_id_original_local`; capturas en [`mlflow/evidence/figures/`](mlflow/evidence/figures/)) |
| SHA-256 de `model.joblib` | `3dbd8a9a1ffa63d4eedf5b4f173c8ef77971e0581e6220c29a69307e8369192d` |
| Despliegue previo `v2` público sin front | Revisión `taller3-api-00004-tgh` (`git-sha=de87f20214bc`, run CD [`50500547807`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50500547807), [`cd_run_50500547807`](evidence/cloud/cd_run_50500547807/cd-smoke-and-lineage-3/deploy_lineage.json)) |
| Despliegue previo `v2` autenticado | Revisión `taller3-api-00003-k9g` (`git-sha=3835ab448b92`, run CD [`50361215291`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50361215291), [`cd_run_50361215291`](evidence/cloud/cd_run_50361215291/cd-smoke-and-lineage-2/deploy_lineage.json)) |
| Despliegue previo (`v1` rollback) | Revisión `taller3-api-00002-zpk` (`git-sha=d7b2774fedad`, run CD [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754), bundle `v1` `1a6ae208...`, digest `@sha256:1807cec1...`, [`cd_run_50244773754`](evidence/cloud/cd_run_50244773754/cd-smoke-and-lineage-1/deploy_lineage.json)) |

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
5. **Resolución de digest y despliegue inmutable en Cloud Run:** obtiene `sha256:...` con `gcloud artifacts docker images describe` y despliega `taller3-api` referenciando `...@sha256:...` (sin flags de acceso: conserva la política IAM del servicio, así `gh-deployer` no necesita `setIamPolicy`), `--service-account=run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com`, `--cpu=1`, `--memory=512Mi`, `--concurrency=20`, `--min-instances=0`, `--max-instances=3`.
6. **Smoke tests contra la URL pública:** ejecuta `scripts/smoke_test.py --expect-public`, comprobando acceso sin credenciales (`200`), `/health` (`200` + versión/SHA-256), `/predict` válido (`200`), `/predict` inválido (`422`), `/predict/canton` (`200`) y cantón inexistente (`404`).
7. **Artefactos de evidencia:** guarda `bundle_summary.json`, `deploy_lineage.json`, `smoke_cloud.json` y `smoke_cloud.md` como artefacto del workflow (`actions/upload-artifact@v4`).

- **Bootstrap de permisos mínimos y ejecución real de CD:** inicialmente se creó el servicio `taller3-api` con la imagen base (`taller3-api-00001-52s`, `--no-allow-unauthenticated`) para acotar `roles/run.invoker` a `gh-deployer` sobre el servicio ([`evidence/cloud/iam_policy.json`](evidence/cloud/iam_policy.json) y [`evidence/cloud/revisions.json`](evidence/cloud/revisions.json)). Posteriormente el CD publicó `v1` (`taller3-api-00002-zpk`, run [`50244773754`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50244773754)) y promovió **`v2`** en el run [`50361215291`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50361215291) creando la revisión **`taller3-api-00003-k9g`** por digest con smoke tests autenticados `7/7 PASS` ([`evidence/cloud/cd_run_50361215291/cd-smoke-and-lineage-2/`](evidence/cloud/cd_run_50361215291/cd-smoke-and-lineage-2/)).
- **Apertura pública para la entrega (2026-12-19):** con autorización del docente, el dueño del proyecto otorgó `roles/run.invoker` a `allUsers` sobre el servicio (solo invocación HTTP, sin acceso al proyecto, logs ni bucket). El CD se ajustó para no tocar la política IAM y verificar el acceso público; el run [`50500547807`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50500547807) creó la revisión **`taller3-api-00004-tgh`** con smoke tests públicos `7/7 PASS` ([`evidence/cloud/cd_run_50500547807/cd-smoke-and-lineage-3/`](evidence/cloud/cd_run_50500547807/cd-smoke-and-lineage-3/)) y la política vigente queda en [`evidence/cloud/iam_policy.json`](evidence/cloud/iam_policy.json).
- **Front web (2026-12-20):** el commit `6054891` añadió una página de prueba en la raíz del servicio. El push disparó CI [`50716860920`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860920) y CD [`50716860833`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860833), que crearon la revisión **`taller3-api-00005-vsr`** por digest con smoke tests públicos `7/7 PASS` ([`evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/`](evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/)).

---

## Servicio en la nube, smoke tests y acceso del docente

### Resultados de smoke tests

- **Contenedor en Pandora (`PORT=8080`, [`evidence/local/smoke_local.md`](evidence/local/smoke_local.md)):** `6/6 PASS` contra `taller3-api:ci` (`468 MB` en disco, [`evidence/local/docker_info.txt`](evidence/local/docker_info.txt)):
  - `GET /health` → `200` (`3.58 ms`, `afectacion-vial-canton-semana v2`, `61` features, `sha256=3dbd8a9a1ffa...`)
  - `POST /predict` válido (`input_example[0]`) → `200` (`59.34 ms`, `pred=0`, `prob=0.001049029865870932`, `v2`)
  - `POST /predict` inválido (`{}` y `y_lag1=-1.0`) → `422` (`2.79 ms` / `1.69 ms`)
  - `POST /predict/canton` (`Quito`) → `200` (`29.66 ms`, `semana=2026-08-31`, `prob=0.22429622100958416`)
  - `POST /predict/canton` inexistente → `404` (`1.89 ms`)
- **Cloud Run público (`taller3-api-00005-vsr`, `us-central1`, `https://taller3-api-xmovolkgva-uc.a.run.app`):** **`7/7 PASS`** tanto en el paso de verificación automática del CD ([`cd_run_50716860833/.../smoke_cloud.md`](evidence/cloud/cd_run_50716860833/cd-smoke-and-lineage-4/smoke_cloud.md)) como en la auditoría externa con [`scripts/cloud_evidence.sh`](scripts/cloud_evidence.sh) ([`evidence/cloud/smoke_cloud.md`](evidence/cloud/smoke_cloud.md), 2026-12-20):
  - `GET /health` sin credenciales → `200` (`225.14 ms`; acceso público habilitado)
  - `GET /health` → `200` (`103.56 ms`, `afectacion-vial-canton-semana v2`, `61` features, `sha256=3dbd8a9a1ffa...`)
  - `POST /predict` válido (`input_example[0]`) → `200` (`184.99 ms`, `pred=0`, `prob=0.001049029865870932`, `v2`, idéntico bit a bit al contenedor en Pandora)
  - `POST /predict` inválido (`{}` y `y_lag1=-1.0`) → `422` (`107.14 ms` / `106.03 ms`)
  - `POST /predict/canton` (`Quito`) → `200` (`155.02 ms`, `semana=2026-08-31`, `prob=0.22429622100958427`)
  - `POST /predict/canton` inexistente → `404` (`188.57 ms`)
- **Corrida previa con el servicio autenticado (`taller3-api-00003-k9g`, 2026-12-18):** `7/7 PASS` con rechazo `403` sin token y `200` con ID token OIDC ([`evidence/cloud/smoke_cloud_auth_v2.md`](evidence/cloud/smoke_cloud_auth_v2.md)).

### Acceso del docente

El servicio es público por autorización del docente: no hace falta cuenta de Google, `gcloud` ni token.

**Front web para probarlo desde el navegador:** [`https://taller3-api-xmovolkgva-uc.a.run.app/`](https://taller3-api-xmovolkgva-uc.a.run.app/). Es una página estática ([`app/static/index.html`](app/static/index.html), sin dependencias externas) servida por la misma API: muestra `/health` (modelo, versión y SHA-256), permite elegir uno de los `221` cantones y llamar a `POST /predict/canton`, enviar una entrada inválida para ver el `422`, y lista el top 10 de cantones por probabilidad (`GET /ranking`, apoyado en `GET /cantones`). La prueba [`tests/test_api.py::test_front_cantones_y_ranking`](tests/test_api.py) comprueba que el ranking coincide con `/predict/canton` (`1e-12`). La primera carga puede tardar unos segundos si Cloud Run arranca una instancia en frío (`--min-instances=0`).

El permiso otorgado es únicamente `roles/run.invoker` para `allUsers` sobre el servicio `taller3-api`; el proyecto, los logs, Artifact Registry y el bucket siguen privados. Prueba con `curl` (bash/zsh):

```bash
SERVICE_URL="https://taller3-api-xmovolkgva-uc.a.run.app"

# 1. Estado y versión del modelo (200)
curl -sS "${SERVICE_URL}/health"

# 2. Inferencia por cantón (200)
curl -sS -X POST "${SERVICE_URL}/predict/canton" \
  -H "Content-Type: application/json" \
  -d '{"canton":"Quito"}'

# 3. Entrada inválida (422)
curl -sS -i -X POST "${SERVICE_URL}/predict" \
  -H "Content-Type: application/json" \
  -d '{}'
```

También se puede abrir la documentación interactiva de FastAPI en [`https://taller3-api-xmovolkgva-uc.a.run.app/docs`](https://taller3-api-xmovolkgva-uc.a.run.app/docs).

Para volver a cerrar el servicio después de la calificación:

```bash
gcloud run services remove-iam-policy-binding taller3-api \
  --project=usfq-mlops-t3-ph \
  --region=us-central1 \
  --member="allUsers" \
  --role="roles/run.invoker"
```

---

## Pruebas de carga, concurrencia y escalado

### Evidencia medida en contenedor en Pandora (`PORT=8080`, `POST /predict`, `v2`)

Ejecución de [`scripts/load_test.py`](scripts/load_test.py) (`N=80` peticiones por nivel, `320` peticiones totales, calentamiento de 3 peticiones: `50.91 ms`, `28.87 ms`, `28.26 ms`; detalle en [`evidence/local/load_local.json`](evidence/local/load_local.json) y [`evidence/local/load_local.md`](evidence/local/load_local.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 32.73 | 29.41 | 32.94 | 53.60 | 30.53 |
| 5 | 80 | 0 | 0.00% | 23.61 | 203.47 | 291.12 | 319.81 | 210.48 |
| 10 | 80 | 0 | 0.00% | 20.83 | 489.10 | 639.08 | 671.20 | 475.70 |
| 20 | 80 | 0 | 0.00% | 20.05 | 942.52 | 1271.08 | 1277.71 | 952.71 |

### Evidencia medida en Cloud Run (`us-central1`, `POST /predict`, `v2`)

Ejecución de [`scripts/load_test.py`](scripts/load_test.py) contra el servicio público `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (revisión `taller3-api-00004-tgh`, 2026-12-19; `N=80` peticiones por nivel, `320` peticiones totales, calentamiento de 3 peticiones: `311.15 ms`, `141.10 ms`, `141.17 ms`; detalle en [`evidence/cloud/load_cloud.json`](evidence/cloud/load_cloud.json) y [`evidence/cloud/load_cloud.md`](evidence/cloud/load_cloud.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 6.95 | 142.16 | 161.31 | 184.81 | 143.87 |
| 5 | 80 | 0 | 0.00% | 16.83 | 298.10 | 386.20 | 462.38 | 295.94 |
| 10 | 80 | 0 | 0.00% | 20.29 | 530.67 | 650.05 | 728.74 | 480.19 |
| 20 | 80 | 0 | 0.00% | 35.32 | 515.08 | 951.93 | 1044.14 | 517.25 |

Corrida posterior sobre la revisión con front (`taller3-api-00005-vsr`, 2026-12-20; [`evidence/cloud/load_cloud_rev5_front.md`](evidence/cloud/load_cloud_rev5_front.md)): `0.00%` errores en las `320` peticiones, con `c=1` `p50 = 144.19 ms` (igual que antes) pero con cola por arranque en frío en `c=20` (`p95 = 10.72 s`, `7.05 req/s`), el mismo fenómeno que se vio en `c=10` en la corrida autenticada. Se dejan las tres corridas para mostrar la variabilidad que introduce `--min-instances=0`.

Corrida previa con el servicio autenticado (revisión `taller3-api-00003-k9g`, 2026-12-18, ID token OIDC; [`evidence/cloud/load_cloud_auth_v2.md`](evidence/cloud/load_cloud_auth_v2.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 6.92 | 135.92 | 204.68 | 241.26 | 144.50 |
| 5 | 80 | 0 | 0.00% | 16.34 | 300.51 | 404.95 | 473.56 | 300.22 |
| 10 | 80 | 0 | 0.00% | 7.45 | 409.04 | 8371.43 | 9783.51 | 1135.90 |
| 20 | 80 | 0 | 0.00% | 30.25 | 761.63 | 967.71 | 1139.94 | 629.36 |

### Comparación local vs Cloud Run y análisis de concurrencia/escalado

| Concurrencia | Throughput Pandora (req/s) | Throughput Cloud Run (req/s) | p50 Pandora / nube (ms) | p95 Pandora / nube (ms) | Errores (Pandora / nube) |
|---:|---:|---:|---:|---:|---:|
| 1 | 32.73 | 6.95 | 29.41 / 142.16 | 32.94 / 161.31 | 0% / 0% |
| 5 | 23.61 | 16.83 | 203.47 / 298.10 | 291.12 / 386.20 | 0% / 0% |
| 10 | 20.83 | 20.29 | 489.10 / 530.67 | 639.08 / 650.05 | 0% / 0% |
| 20 | 20.05 | **35.32** | 942.52 / **515.08** | 1271.08 / **951.93** | 0% / 0% |

- **Configuración elegida:** `--cpu=1 --memory=512Mi --concurrency=20 --min-instances=0 --max-instances=3`.
- **Latencia base y efecto de red (`c=1` y `c=5`):** en una sola instancia en Pandora la inferencia `POST /predict` (`DataFrame` + `VotingClassifier` en `scikit-learn`, acotada por CPU en un proceso `uvicorn`) tarda `p50 = 29.41 ms`. En Cloud Run (`us-central1`), `c=1` marca `p50 = 142.16 ms` porque suma ~110 ms de latencia de red ida y vuelta (RTT desde Ecuador a Iowa) y TLS. Quitar la validación del ID token no cambió la latencia base de forma apreciable (`135.92 ms` autenticado vs `142.16 ms` público).
- **Arranque en frío al escalar (`c=10`):** en la corrida autenticada del 2026-12-18 el tramo `c=10` tuvo una cola de latencia (`p95 = 8.37 s`, `p99 = 9.78 s`) porque la CPU de la primera instancia superó el umbral de autoescalado y Cloud Run lanzó instancias nuevas desde cero (*cold start* de Python + `scikit-learn` + carga y verificación SHA-256 de `model.joblib` en `lifespan`). En la corrida pública del 2026-12-19 el mismo tramo no presentó esa cola (`p95 = 650.05 ms`). La diferencia depende de cuándo arranca cada instancia, no del modo de acceso. En ambos casos **no hubo errores (`0.00%`)**.
- **Ganancia de escalado horizontal en `c=20`:** con varias instancias calientes (hasta `--max-instances=3`), Cloud Run superó al contenedor único en rendimiento (`35.32 req/s` vs `20.05 req/s`, **+76%**) y en latencia (`p50 = 515.08 ms` vs `942.52 ms`, `p95 = 951.93 ms` vs `1271.08 ms`, **-25%**). Esto confirma el beneficio del escalado horizontal y el compromiso de `--min-instances=0`: costo `$0.00` en reposo a cambio de *cold starts* ocasionales en picos, que en un servicio con SLA estricto se mitigarían con `--min-instances=1`.

---

## Estimación de costos en GCP (`us-central1`)

Tarifas públicas oficiales de Google Cloud para la región **`us-central1` (Iowa)** consultadas el **2026-12-18** en las páginas oficiales de precios ([Cloud Run Pricing](https://cloud.google.com/run/pricing), [Artifact Registry Pricing](https://cloud.google.com/artifact-registry/pricing), [Cloud Storage Pricing](https://cloud.google.com/storage/pricing) y [Google Cloud Free Tier](https://cloud.google.com/free/docs/free-cloud-features)):

| Servicio (`us-central1`) | Cuota gratuita mensual (Free Tier) | Tarifa estándar sobre cuota | Uso estimado del taller (académico) | Costo mensual estimado |
|---|---|---|---|---:|
| **Cloud Run** (facturación por petición, `1 vCPU`, `512 MiB`, `min-instances=0`) | `2,000,000` peticiones, `180,000` vCPU-s, `360,000` GiB-s | `$0.40 / 1M` req · `$0.000024 / vCPU-s` · `$0.0000025 / GiB-s` | `< 5,000` req/mes (~`250` vCPU-s, ~`125` GiB-s) | **$0.00** (dentro de Free Tier) |
| **Artifact Registry** (Docker estándar) | `0.5 GiB-mes` de almacenamiento; tráfico intra-región `us-central1` gratis | `$0.10 / GiB-mes` | 1–3 imágenes slim (`~150 MB` comprimida c/u ≈ `0.15–0.45 GiB`) | **$0.00 – $0.05** |
| **Cloud Storage** (Standard, bucket privado versionado) | `5 GB-mes` de almacenamiento (`us-central1`/`us-east1`/`us-west1`) | `$0.020 / GiB-mes` · Ops Clase A `$0.005 / 1k` · Clase B `$0.0004 / 1k` | Bundles `v1` (`152 KB`) + `v2` (`278 KB`, `< 5 MB` totales) + `< 200` ops/mes | **< $0.01** |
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

# Redirigir el 100% del tráfico a la revisión estable anterior v1 (`taller3-api-00002-zpk`)
gcloud run services update-traffic taller3-api \
  --project=usfq-mlops-t3-ph \
  --region=us-central1 \
  --to-revisions="taller3-api-00002-zpk=100"
```

### 2. Rollback declarativo por digest inmutable o versión anterior de bundle

- **Por digest anterior en Artifact Registry (`v1`):**
  ```bash
  gcloud run deploy taller3-api \
    --project=usfq-mlops-t3-ph \
    --region=us-central1 \
    --image="us-central1-docker.pkg.dev/usfq-mlops-t3-ph/taller3/taller3-api@sha256:1807cec13c2ffe45db8c8c703b67503de191f8251887449d39c6d6b7ec4af68e" \
    --service-account="run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com"
  ```
- **Por bundle versionado en GCS:** cada versión se almacena en su propio prefijo (`gs://usfq-mlops-t3-ph-releases/releases/<modelo>/v<N>/`, p. ej. `.../v1/release-v1.tar.gz` con SHA-256 `1a6ae2083223e4f1d055f422c83eb02cc2905c29bc452e64436ce8f6cebe7300`) dentro de un bucket con **versionado de objetos activado**. Desde GitHub Actions (`workflow_dispatch` en [`.github/workflows/cd.yml`](.github/workflows/cd.yml)) se puede re-desplegar `release_version=1` indicando además su `expected_bundle_sha256`, o revertir `release/manifest.json` en Git con `git revert`.

---

## Seguridad y principio de mínimo privilegio

- **Sin llaves estáticas ni secretos en el repositorio:** GitHub Actions autentica mediante **Workload Identity Federation (WIF)** restringido por condición de atributo exclusivamente a `assertion.repository == 'Pablouski7/usfq-mlops-taller3'`. No existen archivos JSON de cuentas de servicio ni secretos estáticos en el repo.
- **Separación de identidades (PoLP):**
  - `gh-deployer@usfq-mlops-t3-ph.iam.gserviceaccount.com` (usada por CD): `roles/artifactregistry.writer` acotado al repo `taller3`, `roles/storage.objectViewer` acotado al bucket `usfq-mlops-t3-ph-releases`, `roles/run.developer`, `roles/iam.serviceAccountUser` acotado a `run-runtime` y `roles/run.invoker` (usado por los smoke tests mientras el servicio era privado). No tiene permisos para cambiar la política IAM del servicio.
  - `run-runtime@usfq-mlops-t3-ph.iam.gserviceaccount.com` (identidad de ejecución de Cloud Run): **sin roles en GCP**, porque el bundle verificado se empaqueta en la imagen durante CD y la API no accede a GCS ni a APIs externas en tiempo de inferencia.
- **Almacenamiento privado:** el bucket `gs://usfq-mlops-t3-ph-releases` opera con *Uniform Bucket-Level Access* (UBLA), *Public Access Prevention* (PAP) y versionado de objetos.
- **Acceso público acotado y contenedor no root:** por autorización del docente, el servicio acepta invocaciones sin credenciales (`allUsers` → `roles/run.invoker`, solo sobre `taller3-api`). El riesgo de abuso o costo se acota con `--max-instances=3`, `--concurrency=20`, la alerta de presupuesto de `$5 USD` y la validación estricta de entrada (`422`); la API no expone datos crudos ni escribe estado. Volver al modo autenticado es un solo comando (`remove-iam-policy-binding`, ver *Acceso del docente*) y [`scripts/cloud_evidence.sh --auth`](scripts/cloud_evidence.sh) verifica de nuevo el rechazo sin token; el contenedor corre bajo el usuario no privilegiado `appuser` y valida el SHA-256 de `model.joblib` y `canton_features_futuro.json` en `lifespan` antes de atender peticiones.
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

# Recolectar evidencias de Cloud Run tras el despliegue (requiere gcloud o ADC para describe/IAM)
./scripts/cloud_evidence.sh            # servicio público (configuración de entrega)
# Si el servicio vuelve a ser privado: smoke + carga con ID token (gcloud o ADC vía scripts/adc_id_token.py)
CLOUD_RUN_ID_TOKEN="$(python scripts/adc_id_token.py)" ./scripts/cloud_evidence.sh --auth
```

La ficha completa del modelo (`v2 @candidate` entrenado con el histórico SGR `2010–2023` + ERA5 `2009–2023` y evaluación externa `2025–2026` SGR-only, más referencia histórica de `v1 @previous`) se conserva en [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md).

---

### Fuentes de datos y condiciones de uso

Este proyecto utiliza datos públicos de la **Secretaría de Gestión de Riesgos (SGR)** —tanto el servicio ArcGIS `EVENT_ADV_HOST` (`https://sgrportal.gestionderiesgos.gob.ec/server/rest/services/Hosted/EVENT_ADV_HOST/FeatureServer/0`) como la base histórica `2010–2023` con la que se entrenó `v2` (`Base_Eventos_2010_2023.xlsx`, enlace público Nextcloud `https://nube.gestionderiesgos.gob.ec/index.php/s/TsitSZMBbzgEZtS/download`)— y del **Ministerio de Infraestructura y Transporte (MIT)** —capa «Eventos Adversos» de la Red Vial Estatal, de acceso público y gratuito en `https://services6.arcgis.com/7VeuPjsMUY1CwfEq/arcgis/rest/services/Eventos_Adversos/FeatureServer/0` (ítem ArcGIS Online `ee838fd5d8fc4e17a8152b3f1c8bd079`)—. Ninguna de estas fuentes declara una licencia explícita en sus metadatos (`licenseInfo`, `accessInformation` y `copyrightText` vacíos en el caso del MIT; sin términos en el Nextcloud de la SGR ni publicación de estas capas en `datosabiertos.gob.ec`), por lo que **este repositorio no redistribuye los datos crudos**. Los archivos se obtienen directamente desde sus URL oficiales mediante el script de descarga incluido en el proyecto y su integridad se verifica contra sus hashes criptográficos **SHA-256** registrados en el manifiesto del repositorio (excluyendo además cualquier campo con datos personales en el procesamiento).

Las otras dos fuentes cuentan con licencia abierta explícita: **Open-Meteo Historical API / ERA5** (`CC BY 4.0`) y **geoBoundaries ECU ADM2** (`CC BY 3.0 IGO`).

---

## Uso de IA

En el desarrollo de este taller se usó **Hermes Agent** como agente principal de asistencia, con modelos de **Anthropic (Claude)** y **Google (Gemini, vía Antigravity)**. Todas las decisiones de diseño, cifras experimentales, pruebas y verificaciones de reproducibilidad fueron revisadas por el estudiante.