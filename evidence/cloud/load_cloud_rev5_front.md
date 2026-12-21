# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-21T02:52:54+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (`POST`)
- **Modo de autenticación:** `public_unauthenticated`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 260.34 ms, 143.69 ms, 139.90 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 6.73 | 144.19 | 184.30 | 204.08 | 148.59 | 126.23 / 241.63 | `200:80` |
| 5 | 80 | 0 | 0.00% | 9.98 | 413.27 | 958.48 | 1077.89 | 493.09 | 135.13 / 1406.95 | `200:80` |
| 10 | 80 | 0 | 0.00% | 15.66 | 607.20 | 783.52 | 866.84 | 627.64 | 209.80 / 882.03 | `200:80` |
| 20 | 80 | 0 | 0.00% | 7.05 | 461.48 | 10719.66 | 11297.29 | 2390.74 | 134.66 / 11315.57 | `200:80` |
