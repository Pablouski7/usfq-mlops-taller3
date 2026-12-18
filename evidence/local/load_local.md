# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-18T18:27:28+00:00`
- **URL objetivo:** `http://127.0.0.1:18080/predict` (`POST`)
- **Modo de autenticación:** `unauthenticated_local`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 50.91 ms, 28.87 ms, 28.26 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 32.73 | 29.41 | 32.94 | 53.60 | 30.53 | 27.77 / 82.52 | `200:80` |
| 5 | 80 | 0 | 0.00% | 23.61 | 203.47 | 291.12 | 319.81 | 210.48 | 79.75 / 337.25 | `200:80` |
| 10 | 80 | 0 | 0.00% | 20.83 | 489.10 | 639.08 | 671.20 | 475.70 | 159.63 / 674.27 | `200:80` |
| 20 | 80 | 0 | 0.00% | 20.05 | 942.52 | 1271.08 | 1277.71 | 952.71 | 589.93 / 1279.51 | `200:80` |
