# Reporte de Smoke Tests

- **Fecha (UTC):** `2026-12-18T06:51:23+00:00`
- **URL objetivo:** `http://127.0.0.1:8080`
- **Modo de autenticación:** `unauthenticated_local`
- **Modelo esperado:** `afectacion-vial-canton-semana` `v1` (`48c4e404964a...`)
- **Resultado global:** `PASS` (6/6)

| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |
|---|---|---:|---:|---:|---|---|
| `health_ok_and_version` | `GET /health` | `200` | `200` | 3.41 | **PASS** | model=afectacion-vial-canton-semana v1 n_features=64 sha256=48c4e404964a |
| `predict_valid` | `POST /predict (input_example[0])` | `200` | `200` | 38.45 | **PASS** | pred=0 prob=0.0015955824758159013 v1 |
| `predict_invalid_empty` | `POST /predict ({})` | `422` | `422` | 2.67 | **PASS** | Payload vacío rechazado con HTTP 422 |
| `predict_invalid_domain` | `POST /predict (y_lag1=-1.0)` | `422` | `422` | 1.47 | **PASS** | Valor fuera de dominio rechazado con HTTP 422 |
| `predict_canton_valid` | `POST /predict/canton (Quito)` | `200` | `200` | 32.05 | **PASS** | canton=Quito semana=2026-08-31 prob=0.11637958321617337 |
| `predict_canton_not_found` | `POST /predict/canton (inexistente)` | `404` | `404` | 2.79 | **PASS** | Cantón inexistente rechazado con HTTP 404 |
