# Reporte de Smoke Tests

- **Fecha (UTC):** `2026-12-18T07:05:41+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app`
- **Modo de autenticación:** `bearer_id_token`
- **Modelo esperado:** `afectacion-vial-canton-semana` `v1` (`48c4e404964a...`)
- **Resultado global:** `PASS` (7/7)

| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |
|---|---|---:|---:|---:|---|---|
| `unauthenticated_rejected` | `GET /health (sin token)` | `401/403` | `403` | 427.86 | **PASS** | Acceso sin token rechazado correctamente |
| `health_ok_and_version` | `GET /health` | `200` | `200` | 113.74 | **PASS** | model=afectacion-vial-canton-semana v1 n_features=64 sha256=48c4e404964a |
| `predict_valid` | `POST /predict (input_example[0])` | `200` | `200` | 139.95 | **PASS** | pred=0 prob=0.0015955824758159013 v1 |
| `predict_invalid_empty` | `POST /predict ({})` | `422` | `422` | 106.10 | **PASS** | Payload vacío rechazado con HTTP 422 |
| `predict_invalid_domain` | `POST /predict (y_lag1=-1.0)` | `422` | `422` | 101.29 | **PASS** | Valor fuera de dominio rechazado con HTTP 422 |
| `predict_canton_valid` | `POST /predict/canton (Quito)` | `200` | `200` | 132.28 | **PASS** | canton=Quito semana=2026-08-31 prob=0.11637958321617337 |
| `predict_canton_not_found` | `POST /predict/canton (inexistente)` | `404` | `404` | 100.59 | **PASS** | Cantón inexistente rechazado con HTTP 404 |
