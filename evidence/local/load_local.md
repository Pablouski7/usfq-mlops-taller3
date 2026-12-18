# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-18T06:51:40+00:00`
- **URL objetivo:** `http://127.0.0.1:8080/predict` (`POST`)
- **Modo de autenticación:** `unauthenticated_local`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 81.53 ms, 56.02 ms, 40.47 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 26.87 | 34.93 | 48.95 | 69.56 | 37.16 | 27.86 / 97.90 | `200:80` |
| 5 | 80 | 0 | 0.00% | 18.78 | 258.95 | 419.47 | 475.56 | 264.52 | 56.87 / 509.64 | `200:80` |
| 10 | 80 | 0 | 0.00% | 16.86 | 589.33 | 894.39 | 982.00 | 585.54 | 148.86 / 1068.11 | `200:80` |
| 20 | 80 | 0 | 0.00% | 20.91 | 925.75 | 1461.54 | 1560.12 | 933.31 | 335.85 / 1778.48 | `200:80` |
