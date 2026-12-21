# Detalle adicional del Taller 3

Complemento del [`README`](../README.md).

## Introducción y nota de trazabilidad del release

Este repositorio lleva a la nube el servicio reproducible de pronóstico semanal de afectación vial por cantón desarrollado en los Talleres 1 y 2. Mantiene una **arquitectura híbrida**: el entrenamiento, el versionamiento de datos con **DVC** y el registro en **MLflow** permanecen en entorno local (sin exponer datos crudos ni el store de MLflow en Git ni en el contenedor), mientras que el **bundle determinista del release** se almacena en **Google Cloud Storage (GCS) privado**, se verifica criptográficamente por **SHA-256** desde **GitHub Actions** con **Workload Identity Federation (WIF, sin llaves JSON)**, se construye y publica en **Artifact Registry** y se despliega en **Google Cloud Run por digest inmutable (`@sha256:...`)**. Para la entrega, el servicio es **público** (`allUsers` con `roles/run.invoker`, autorizado por el docente) y se puede probar sin credenciales.

> **Nota de trazabilidad del release:** todos los scripts y workflows leen dinámicamente el modelo, el número de versión (`v<N>`), los hashes y la ruta en GCS desde [`release/manifest.json`](../release/manifest.json), sin fijar `v1` o `v2` en duro. El servicio desplegado en Cloud Run sirve `afectacion-vial-canton-semana` **`v2` (`@candidate`, `61` features SGR-only)** (`run_id` `70a4ccd3ed7b461c8128651649b5bb17`) desde [`https://taller3-api-xmovolkgva-uc.a.run.app`](https://taller3-api-xmovolkgva-uc.a.run.app) (revisión `taller3-api-00005-vsr`, desplegada por digest inmutable en el run de CD [`50716860833`](https://github.com/Pablouski7/usfq-mlops-taller3/actions/runs/50716860833) con acceso público y front web en la raíz; la revisión pública previa sin front `taller3-api-00004-tgh`, la revisión `v2` autenticada `taller3-api-00003-k9g` y la revisión `v1` `taller3-api-00002-zpk` se conservan para rollback).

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

La ficha completa del modelo (`v2 @candidate` entrenado con el histórico SGR `2010–2023` + ERA5 `2009–2023` y evaluación externa `2025–2026` SGR-only, más referencia histórica de `v1 @previous`) se conserva en [`docs/MODEL_CARD.md`](../docs/MODEL_CARD.md).

---



## Corridas adicionales de carga en Cloud Run

Corrida posterior sobre la revisión con front (`taller3-api-00005-vsr`, 2026-12-20; [`evidence/cloud/load_cloud_rev5_front.md`](../evidence/cloud/load_cloud_rev5_front.md)): `0.00%` errores en las `320` peticiones, con `c=1` `p50 = 144.19 ms` (igual que antes) pero con cola por arranque en frío en `c=20` (`p95 = 10.72 s`, `7.05 req/s`), el mismo fenómeno que se vio en `c=10` en la corrida autenticada. Se dejan las tres corridas para mostrar la variabilidad que introduce `--min-instances=0`.

Corrida previa con el servicio autenticado (revisión `taller3-api-00003-k9g`, 2026-12-18, ID token OIDC; [`evidence/cloud/load_cloud_auth_v2.md`](../evidence/cloud/load_cloud_auth_v2.md)):

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 80 | 0 | 0.00% | 6.92 | 135.92 | 204.68 | 241.26 | 144.50 |
| 5 | 80 | 0 | 0.00% | 16.34 | 300.51 | 404.95 | 473.56 | 300.22 |
| 10 | 80 | 0 | 0.00% | 7.45 | 409.04 | 8371.43 | 9783.51 | 1135.90 |
| 20 | 80 | 0 | 0.00% | 30.25 | 761.63 | 967.71 | 1139.94 | 629.36 |
