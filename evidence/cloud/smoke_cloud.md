# Reporte de Smoke Tests

- **Fecha (UTC):** `2026-12-21T02:52:17+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app`
- **Modo de autenticación:** `public_unauthenticated`
- **Modelo esperado:** `afectacion-vial-canton-semana` `v2` (`3dbd8a9a1ffa...`)
- **Resultado global:** `PASS` (7/7)

| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |
|---|---|---:|---:|---:|---|---|
| `public_access_allowed` | `GET /health (sin token)` | `200` | `200` | 225.14 | **PASS** | Servicio público accesible sin credenciales |
| `health_ok_and_version` | `GET /health` | `200` | `200` | 103.56 | **PASS** | model=afectacion-vial-canton-semana v2 n_features=61 sha256=3dbd8a9a1ffa |
| `predict_valid` | `POST /predict (input_example[0])` | `200` | `200` | 184.99 | **PASS** | pred=0 prob=0.001049029865870932 v2 |
| `predict_invalid_empty` | `POST /predict ({})` | `422` | `422` | 107.14 | **PASS** | Payload vacío rechazado con HTTP 422 |
| `predict_invalid_domain` | `POST /predict (y_lag1=-1.0)` | `422` | `422` | 106.03 | **PASS** | Valor fuera de dominio rechazado con HTTP 422 |
| `predict_canton_valid` | `POST /predict/canton (Quito)` | `200` | `200` | 155.02 | **PASS** | canton=Quito semana=2026-08-31 prob=0.22429622100958427 |
| `predict_canton_not_found` | `POST /predict/canton (inexistente)` | `404` | `404` | 188.57 | **PASS** | Cantón inexistente rechazado con HTTP 404 |
