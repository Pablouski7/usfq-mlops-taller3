# Reporte de Smoke Tests

- **Fecha (UTC):** `2026-12-18T18:33:54+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app`
- **Modo de autenticación:** `bearer_id_token`
- **Modelo esperado:** `afectacion-vial-canton-semana` `v2` (`3dbd8a9a1ffa...`)
- **Resultado global:** `PASS` (7/7)

| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |
|---|---|---:|---:|---:|---|---|
| `unauthenticated_rejected` | `GET /health (sin token)` | `401/403` | `403` | 450.52 | **PASS** | Acceso sin token rechazado correctamente |
| `health_ok_and_version` | `GET /health` | `200` | `200` | 303.94 | **PASS** | model=afectacion-vial-canton-semana v2 n_features=61 sha256=3dbd8a9a1ffa |
| `predict_valid` | `POST /predict (input_example[0])` | `200` | `200` | 206.24 | **PASS** | pred=0 prob=0.001049029865870932 v2 |
| `predict_invalid_empty` | `POST /predict ({})` | `422` | `422` | 255.87 | **PASS** | Payload vacío rechazado con HTTP 422 |
| `predict_invalid_domain` | `POST /predict (y_lag1=-1.0)` | `422` | `422` | 203.62 | **PASS** | Valor fuera de dominio rechazado con HTTP 422 |
| `predict_canton_valid` | `POST /predict/canton (Quito)` | `200` | `200` | 204.26 | **PASS** | canton=Quito semana=2026-08-31 prob=0.22429622100958427 |
| `predict_canton_not_found` | `POST /predict/canton (inexistente)` | `404` | `404` | 205.55 | **PASS** | Cantón inexistente rechazado con HTTP 404 |
