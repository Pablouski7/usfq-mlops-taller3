# Reporte de Prueba de Carga

- **Fecha (UTC):** `2026-12-19T14:47:31+00:00`
- **URL objetivo:** `https://taller3-api-xmovolkgva-uc.a.run.app/predict` (`POST`)
- **Modo de autenticación:** `public_unauthenticated`
- **Peticiones por nivel (`N`):** `80`
- **Calentamiento (3 req):** 311.15 ms, 141.10 ms, 141.17 ms

| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 80 | 0 | 0.00% | 6.95 | 142.16 | 161.31 | 184.81 | 143.87 | 125.60 / 223.46 | `200:80` |
| 5 | 80 | 0 | 0.00% | 16.83 | 298.10 | 386.20 | 462.38 | 295.94 | 138.72 / 467.65 | `200:80` |
| 10 | 80 | 0 | 0.00% | 20.29 | 530.67 | 650.05 | 728.74 | 480.19 | 141.72 / 820.56 | `200:80` |
| 20 | 80 | 0 | 0.00% | 35.32 | 515.08 | 951.93 | 1044.14 | 517.25 | 139.67 / 1045.81 | `200:80` |
