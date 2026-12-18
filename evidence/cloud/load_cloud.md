# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-18T18:34:27+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (`POST`)
- **Modo de autenticación:** `bearer_id_token`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 960.87 ms, 202.89 ms, 204.93 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 6.92 | 135.92 | 204.68 | 241.26 | 144.50 | 125.79 / 272.74 | `200:80` |
| 5 | 80 | 0 | 0.00% | 16.34 | 300.51 | 404.95 | 473.56 | 300.22 | 131.81 / 474.08 | `200:80` |
| 10 | 80 | 0 | 0.00% | 7.45 | 409.04 | 8371.43 | 9783.51 | 1135.90 | 149.67 / 9855.00 | `200:80` |
| 20 | 80 | 0 | 0.00% | 30.25 | 761.63 | 967.71 | 1139.94 | 629.36 | 144.54 / 1178.47 | `200:80` |
