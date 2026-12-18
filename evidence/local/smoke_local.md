# Reporte de Smoke Tests

- **Fecha (UTC):** `2026-12-18T18:27:14+00:00`
- **URL objetivo:** `http://127.0.0.1:18080`
- **Modo de autenticación:** `unauthenticated_local`
- **Modelo esperado:** `afectacion-vial-canton-semana` `v2` (`3dbd8a9a1ffa...`)
- **Resultado global:** `PASS` (6/6)

| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |
|---|---|---:|---:|---:|---|---|
| `health_ok_and_version` | `GET /health` | `200` | `200` | 3.58 | **PASS** | model=afectacion-vial-canton-semana v2 n_features=61 sha256=3dbd8a9a1ffa |
| `predict_valid` | `POST /predict (input_example[0])` | `200` | `200` | 59.34 | **PASS** | pred=0 prob=0.001049029865870932 v2 |
| `predict_invalid_empty` | `POST /predict ({})` | `422` | `422` | 2.79 | **PASS** | Payload vacío rechazado con HTTP 422 |
| `predict_invalid_domain` | `POST /predict (y_lag1=-1.0)` | `422` | `422` | 1.69 | **PASS** | Valor fuera de dominio rechazado con HTTP 422 |
| `predict_canton_valid` | `POST /predict/canton (Quito)` | `200` | `200` | 29.66 | **PASS** | canton=Quito semana=2026-08-31 prob=0.22429622100958416 |
| `predict_canton_not_found` | `POST /predict/canton (inexistente)` | `404` | `404` | 1.89 | **PASS** | Cantón inexistente rechazado con HTTP 404 |
