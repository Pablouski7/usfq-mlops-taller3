# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-18T07:06:13+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (`POST`)
- **Modo de autenticación:** `bearer_id_token`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 254.96 ms, 145.06 ms, 146.23 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 6.75 | 143.06 | 186.73 | 226.36 | 148.14 | 132.03 / 299.79 | `200:80` |
| 5 | 80 | 0 | 0.00% | 13.81 | 373.94 | 496.19 | 542.73 | 354.92 | 141.51 / 559.08 | `200:80` |
| 10 | 80 | 0 | 0.00% | 7.20 | 409.63 | 8538.11 | 10307.33 | 1343.99 | 139.22 / 10742.59 | `200:80` |
| 20 | 80 | 0 | 0.00% | 33.46 | 669.13 | 860.85 | 918.68 | 571.60 | 150.72 / 922.67 | `200:80` |
