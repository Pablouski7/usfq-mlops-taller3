#!/usr/bin/env python3
"""Smoke tests funcionales y de autenticación para la API (local o Cloud Run).

Acepta URL y token OIDC por argumentos CLI o variables de entorno
(`CLOUD_RUN_URL` / `SERVICE_URL` y `CLOUD_RUN_ID_TOKEN` / `ID_TOKEN`).
Nunca imprime ni escribe el token en las salidas.

Uso:
    # Local (contenedor Docker en :8080):
    python scripts/smoke_test.py --url http://127.0.0.1:8080

    # Cloud Run público (allUsers con roles/run.invoker, configuración de entrega):
    python scripts/smoke_test.py --url https://taller3-api-xxxx.a.run.app --expect-public

    # Cloud Run autenticado (si se vuelve a cerrar el servicio):
    CLOUD_RUN_ID_TOKEN="$(gcloud auth print-identity-token)" \
      python scripts/smoke_test.py --url https://taller3-api-xxxx.a.run.app --require-auth
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "release" / "manifest.json"
DEFAULT_EXAMPLE = ROOT / "release" / "input_example.json"


def _timed_request(client: httpx.Client, method: str, url: str, **kwargs: Any) -> tuple[httpx.Response, float]:
    t0 = time.perf_counter()
    resp = client.request(method, url, **kwargs)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return resp, round(elapsed_ms, 2)


def run_smoke_checks(
    *,
    base_url: str,
    token: str | None = None,
    require_auth: bool = False,
    expect_public: bool = False,
    manifest_path: Path = DEFAULT_MANIFEST,
    input_example_path: Path = DEFAULT_EXAMPLE,
    canton: str = "Quito",
    timeout: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    base_url = base_url.rstrip("/")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    examples = json.loads(input_example_path.read_text(encoding="utf-8"))
    sample = examples[0]

    expected_model = str(manifest["registered_model"])
    expected_version = str(manifest["model_version"])
    expected_sha = str(manifest["model_sha256"])
    expected_n_features = int(manifest["n_features"])
    expected_run_id = str(manifest["run_id"])

    if require_auth and not token:
        raise ValueError("Se activó --require-auth pero no se proporcionó token (--token o CLOUD_RUN_ID_TOKEN).")
    if require_auth and expect_public:
        raise ValueError("--require-auth y --expect-public son excluyentes.")

    auth_headers = {"Authorization": f"Bearer {token}"} if token else {}
    checks: list[dict[str, Any]] = []

    with httpx.Client(timeout=timeout, transport=transport) as client:
        # 1. Rechazo sin token cuando el servicio requiere autenticación (Cloud Run)
        if expect_public:
            resp, ms = _timed_request(client, "GET", f"{base_url}/health")
            passed = resp.status_code == 200
            checks.append({
                "name": "public_access_allowed",
                "endpoint": "GET /health (sin token)",
                "expected_status": "200",
                "status_code": resp.status_code,
                "latency_ms": ms,
                "passed": passed,
                "detail": "Servicio público accesible sin credenciales" if passed else f"Respuesta inesperada: {resp.status_code}",
            })
        elif require_auth or token:
            resp, ms = _timed_request(client, "GET", f"{base_url}/health")
            passed = resp.status_code in (401, 403)
            checks.append({
                "name": "unauthenticated_rejected",
                "endpoint": "GET /health (sin token)",
                "expected_status": "401/403",
                "status_code": resp.status_code,
                "latency_ms": ms,
                "passed": passed,
                "detail": "Acceso sin token rechazado correctamente" if passed else f"Respuesta inesperada: {resp.status_code}",
            })

        # 2. GET /health
        resp, ms = _timed_request(client, "GET", f"{base_url}/health", headers=auth_headers)
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        passed = (
            resp.status_code == 200
            and body.get("status") == "ok"
            and body.get("registered_model") == expected_model
            and str(body.get("model_version")) == expected_version
            and body.get("model_sha256") == expected_sha
            and body.get("n_features") == expected_n_features
        )
        checks.append({
            "name": "health_ok_and_version",
            "endpoint": "GET /health",
            "expected_status": "200",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": (
                f"model={body.get('registered_model')} v{body.get('model_version')} "
                f"n_features={body.get('n_features')} sha256={str(body.get('model_sha256', ''))[:12]}"
            ),
            "response": body,
        })

        # 3. POST /predict válido
        resp, ms = _timed_request(client, "POST", f"{base_url}/predict", json=sample, headers=auth_headers)
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        prob = body.get("probability")
        prob_raw = body.get("probability_raw")
        passed = (
            resp.status_code == 200
            and body.get("afectacion_predicha") in (0, 1)
            and isinstance(prob, (int, float))
            and 0.0 <= float(prob) <= 1.0
            and isinstance(prob_raw, (int, float))
            and 0.0 <= float(prob_raw) <= 1.0
            and body.get("calibrated") is True
            and str(body.get("model_version")) == expected_version
            and body.get("run_id") == expected_run_id
        )
        checks.append({
            "name": "predict_valid",
            "endpoint": "POST /predict (input_example[0])",
            "expected_status": "200",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": (
                f"pred={body.get('afectacion_predicha')} prob={prob} "
                f"v{body.get('model_version')}"
            ),
            "response": body,
        })

        # 4. POST /predict inválido (payload vacío -> 422)
        resp, ms = _timed_request(client, "POST", f"{base_url}/predict", json={}, headers=auth_headers)
        passed = resp.status_code == 422
        checks.append({
            "name": "predict_invalid_empty",
            "endpoint": "POST /predict ({})",
            "expected_status": "422",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": "Payload vacío rechazado con HTTP 422" if passed else f"Código inesperado: {resp.status_code}",
        })

        # 5. POST /predict inválido (restricción de dominio -> 422)
        bad_payload = {**sample, "y_lag1": -1.0}
        resp, ms = _timed_request(client, "POST", f"{base_url}/predict", json=bad_payload, headers=auth_headers)
        passed = resp.status_code == 422
        checks.append({
            "name": "predict_invalid_domain",
            "endpoint": "POST /predict (y_lag1=-1.0)",
            "expected_status": "422",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": "Valor fuera de dominio rechazado con HTTP 422" if passed else f"Código inesperado: {resp.status_code}",
        })

        # 6. POST /predict/canton válido
        resp, ms = _timed_request(
            client, "POST", f"{base_url}/predict/canton", json={"canton": canton}, headers=auth_headers
        )
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        passed = (
            resp.status_code == 200
            and str(body.get("model_version")) == expected_version
            and isinstance(body.get("probability"), (int, float))
            and 0.0 <= float(body["probability"]) <= 1.0
        )
        checks.append({
            "name": "predict_canton_valid",
            "endpoint": f"POST /predict/canton ({canton})",
            "expected_status": "200",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": f"canton={body.get('canton')} semana={body.get('semana')} prob={body.get('probability')}",
            "response": body,
        })

        # 7. POST /predict/canton inexistente -> 404
        resp, ms = _timed_request(
            client,
            "POST",
            f"{base_url}/predict/canton",
            json={"canton": "CantonInexistenteXYZ"},
            headers=auth_headers,
        )
        passed = resp.status_code == 404
        checks.append({
            "name": "predict_canton_not_found",
            "endpoint": "POST /predict/canton (inexistente)",
            "expected_status": "404",
            "status_code": resp.status_code,
            "latency_ms": ms,
            "passed": passed,
            "detail": "Cantón inexistente rechazado con HTTP 404" if passed else f"Código inesperado: {resp.status_code}",
        })

    all_passed = all(c["passed"] for c in checks)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target_url": base_url,
        "auth_mode": "bearer_id_token" if token else ("public_unauthenticated" if expect_public else "unauthenticated_local"),
        "expected_model": expected_model,
        "expected_version": expected_version,
        "expected_model_sha256": expected_sha,
        "all_passed": all_passed,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_count": len(checks),
        "checks": checks,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Reporte de Smoke Tests",
        "",
        f"- **Fecha (UTC):** `{report['timestamp_utc']}`",
        f"- **URL objetivo:** `{report['target_url']}`",
        f"- **Modo de autenticación:** `{report['auth_mode']}`",
        f"- **Modelo esperado:** `{report['expected_model']}` `v{report['expected_version']}` (`{report['expected_model_sha256'][:12]}...`)",
        f"- **Resultado global:** `{'PASS' if report['all_passed'] else 'FAIL'}` ({report['passed_count']}/{report['total_count']})",
        "",
        "| Prueba | Endpoint | Esperado | Obtenido | Latencia (ms) | Estado | Detalle |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for c in report["checks"]:
        status = "PASS" if c["passed"] else "FAIL"
        lines.append(
            f"| `{c['name']}` | `{c['endpoint']}` | `{c['expected_status']}` | "
            f"`{c['status_code']}` | {c['latency_ms']:.2f} | **{status}** | {c['detail']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--url",
        default=os.getenv("CLOUD_RUN_URL") or os.getenv("SERVICE_URL") or "http://127.0.0.1:8080",
        help="URL base del servicio",
    )
    ap.add_argument(
        "--token",
        default=os.getenv("CLOUD_RUN_ID_TOKEN") or os.getenv("ID_TOKEN") or None,
        help="ID token OIDC Bearer (por defecto lee CLOUD_RUN_ID_TOKEN o ID_TOKEN)",
    )
    ap.add_argument("--require-auth", action="store_true", help="exige token y verifica rechazo 401/403 sin token")
    ap.add_argument("--expect-public", action="store_true", help="verifica que el servicio responda 200 sin token (acceso público)")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--input-example", type=Path, default=DEFAULT_EXAMPLE)
    ap.add_argument("--canton", default="Quito")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--output-json", type=Path, default=None)
    ap.add_argument("--output-md", type=Path, default=None)
    args = ap.parse_args()

    report = run_smoke_checks(
        base_url=args.url,
        token=args.token,
        require_auth=args.require_auth,
        expect_public=args.expect_public,
        manifest_path=args.manifest,
        input_example_path=args.input_example,
        canton=args.canton,
        timeout=args.timeout,
    )

    md = render_markdown(report)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.output_md is not None:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(md, encoding="utf-8")

    print(md)
    if not report["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
