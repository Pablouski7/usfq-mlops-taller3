#!/usr/bin/env python3
"""Prueba de carga ligera con asyncio + httpx (sin dependencias pesadas).

Ejecuta N peticiones por nivel de concurrencia (por defecto 1, 5, 10 y 20),
calcula latencias (min, media, p50, p95, p99, max), tasa de errores y throughput (req/s),
y exporta los resultados en JSON y Markdown.

Uso:
    # Contra contenedor local en :8080:
    python scripts/load_test.py --url http://127.0.0.1:8080 --requests 80 --concurrencies 1,5,10,20

    # Contra Cloud Run autenticado:
    CLOUD_RUN_ID_TOKEN="$(gcloud auth print-identity-token)" \
      python scripts/load_test.py --url https://taller3-api-xxxx.a.run.app --requests 80 --concurrencies 1,5,10,20
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXAMPLE = ROOT / "release" / "input_example.json"


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return ordered[int(k)]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


async def _run_level(
    client: httpx.AsyncClient,
    *,
    method: str,
    url: str,
    payloads: list[dict[str, Any]] | None,
    n_requests: int,
    concurrency: int,
) -> dict[str, Any]:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    status_counts: Counter[str] = Counter()
    errors = 0

    async def _one(idx: int) -> None:
        nonlocal errors
        async with sem:
            t0 = time.perf_counter()
            try:
                if method == "POST":
                    assert payloads is not None
                    resp = await client.post(url, json=payloads[idx % len(payloads)])
                else:
                    resp = await client.get(url)
                elapsed = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(elapsed)
                status_counts[str(resp.status_code)] += 1
                if resp.status_code != 200:
                    errors += 1
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(elapsed)
                status_counts[type(exc).__name__] += 1
                errors += 1

    wall_t0 = time.perf_counter()
    await asyncio.gather(*(_one(i) for i in range(n_requests)))
    wall_s = time.perf_counter() - wall_t0

    throughput = n_requests / wall_s if wall_s > 0 else 0.0
    error_rate = (errors / n_requests) * 100.0 if n_requests > 0 else 0.0
    return {
        "concurrency": concurrency,
        "requests": n_requests,
        "successes": n_requests - errors,
        "errors": errors,
        "error_rate_pct": round(error_rate, 3),
        "wall_time_s": round(wall_s, 3),
        "throughput_rps": round(throughput, 2),
        "latency_ms": {
            "min": round(min(latencies_ms), 2) if latencies_ms else 0.0,
            "mean": round(statistics.fmean(latencies_ms), 2) if latencies_ms else 0.0,
            "p50": round(percentile(latencies_ms, 50.0), 2),
            "p95": round(percentile(latencies_ms, 95.0), 2),
            "p99": round(percentile(latencies_ms, 99.0), 2),
            "max": round(max(latencies_ms), 2) if latencies_ms else 0.0,
        },
        "status_counts": dict(sorted(status_counts.items())),
    }


async def run_load_suite(
    *,
    base_url: str,
    endpoint: str = "/predict",
    token: str | None = None,
    input_example_path: Path = DEFAULT_EXAMPLE,
    n_requests: int = 80,
    concurrencies: list[int] = (1, 5, 10, 20),
    warmup: int = 3,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    base_url = base_url.rstrip("/")
    endpoint = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    full_url = f"{base_url}{endpoint}"

    method = "GET" if endpoint == "/health" else "POST"
    payloads: list[dict[str, Any]] | None = None
    if endpoint == "/predict":
        payloads = json.loads(input_example_path.read_text(encoding="utf-8"))
    elif endpoint == "/predict/canton":
        payloads = [{"canton": "Quito"}, {"canton": "Guayaquil"}, {"canton": "Cuenca"}]

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    max_conn = max(max(concurrencies), 20)
    limits = httpx.Limits(max_connections=max_conn, max_keepalive_connections=max_conn)

    warmup_latencies: list[float] = []
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient(
        headers=headers, timeout=timeout, limits=limits, transport=transport
    ) as client:
        for i in range(warmup):
            t0 = time.perf_counter()
            if method == "POST":
                assert payloads is not None
                resp = await client.post(full_url, json=payloads[i % len(payloads)])
            else:
                resp = await client.get(full_url)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            warmup_latencies.append(elapsed)
            if resp.status_code != 200:
                raise RuntimeError(f"Warmup falló en petición {i + 1}: HTTP {resp.status_code}")

        for c in concurrencies:
            level_res = await _run_level(
                client,
                method=method,
                url=full_url,
                payloads=payloads,
                n_requests=n_requests,
                concurrency=c,
            )
            results.append(level_res)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target_url": base_url,
        "endpoint": endpoint,
        "method": method,
        "auth_mode": "bearer_id_token" if token else ("public_unauthenticated" if base_url.startswith("https://") else "unauthenticated_local"),
        "requests_per_level": n_requests,
        "concurrencies": list(concurrencies),
        "warmup_requests": warmup,
        "warmup_latencies_ms": warmup_latencies,
        "levels": results,
    }


def render_markdown(report: dict[str, Any]) -> str:
    warm = ", ".join(f"{x:.2f} ms" for x in report["warmup_latencies_ms"]) or "—"
    lines = [
        "# Reporte de Prueba de Carga",
        "",
        f"- **Fecha (UTC):** `{report['timestamp_utc']}`",
        f"- **URL objetivo:** `{report['target_url']}{report['endpoint']}` (`{report['method']}`)",
        f"- **Modo de autenticación:** `{report['auth_mode']}`",
        f"- **Peticiones por nivel (`N`):** `{report['requests_per_level']}`",
        f"- **Calentamiento ({report['warmup_requests']} req):** {warm}",
        "",
        "| Concurrencia | Peticiones | Errores | Tasa error (%) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Media (ms) | Min / Max (ms) | Códigos |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for lv in report["levels"]:
        lat = lv["latency_ms"]
        codes = ", ".join(f"{k}:{v}" for k, v in lv["status_counts"].items())
        lines.append(
            f"| {lv['concurrency']} | {lv['requests']} | {lv['errors']} | {lv['error_rate_pct']:.2f}% | "
            f"{lv['throughput_rps']:.2f} | {lat['p50']:.2f} | {lat['p95']:.2f} | {lat['p99']:.2f} | "
            f"{lat['mean']:.2f} | {lat['min']:.2f} / {lat['max']:.2f} | `{codes}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--url",
        default=os.getenv("CLOUD_RUN_URL") or os.getenv("SERVICE_URL") or "http://127.0.0.1:8080",
    )
    ap.add_argument(
        "--token",
        default=os.getenv("CLOUD_RUN_ID_TOKEN") or os.getenv("ID_TOKEN") or None,
    )
    ap.add_argument("--endpoint", default="/predict", choices=("/predict", "/predict/canton", "/health"))
    ap.add_argument("--input-example", type=Path, default=DEFAULT_EXAMPLE)
    ap.add_argument("--requests", type=int, default=80, help="peticiones por nivel de concurrencia")
    ap.add_argument("--concurrencies", default="1,5,10,20", help="niveles separados por coma")
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--output-json", type=Path, default=None)
    ap.add_argument("--output-md", type=Path, default=None)
    args = ap.parse_args()

    concurrencies = [int(x.strip()) for x in args.concurrencies.split(",") if x.strip()]
    if not concurrencies or any(c <= 0 for c in concurrencies):
        raise SystemExit("ERROR: --concurrencies debe tener enteros positivos (ej. 1,5,10,20)")

    report = asyncio.run(
        run_load_suite(
            base_url=args.url,
            endpoint=args.endpoint,
            token=args.token,
            input_example_path=args.input_example,
            n_requests=args.requests,
            concurrencies=concurrencies,
            warmup=args.warmup,
            timeout=args.timeout,
        )
    )
    md = render_markdown(report)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.output_md is not None:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(md, encoding="utf-8")

    print(md)
    total_errors = sum(lv["errors"] for lv in report["levels"])
    if total_errors > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
