"""Pruebas unitarias (sin red) para smoke_test.py y load_test.py."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from scripts.load_test import percentile, render_markdown as render_load_md, run_load_suite
from scripts.smoke_test import render_markdown as render_smoke_md, run_smoke_checks


def test_percentile_basico():
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert percentile(vals, 50) == 30.0
    assert percentile(vals, 0) == 10.0
    assert percentile(vals, 100) == 50.0


def test_smoke_test_contra_asgi_local_y_render_md():
    with TestClient(app) as tc:
        report = run_smoke_checks(
            base_url="http://testserver",
            require_auth=False,
            transport=tc._transport,
        )
    assert report["all_passed"] is True
    assert report["passed_count"] == report["total_count"] == 6
    md = render_smoke_md(report)
    assert "**PASS**" in md
    assert report["expected_version"] in md


def test_smoke_test_require_auth_sin_token_falla():
    with pytest.raises(ValueError, match="require-auth"):
        run_smoke_checks(base_url="http://testserver", token=None, require_auth=True)


def test_smoke_test_expect_public_contra_asgi_local():
    with TestClient(app) as tc:
        report = run_smoke_checks(
            base_url="http://testserver",
            expect_public=True,
            transport=tc._transport,
        )
    assert report["all_passed"] is True
    assert report["auth_mode"] == "public_unauthenticated"
    assert report["checks"][0]["name"] == "public_access_allowed"
    assert report["passed_count"] == report["total_count"] == 7


def test_smoke_test_flags_excluyentes():
    with pytest.raises(ValueError, match="excluyentes"):
        run_smoke_checks(base_url="http://testserver", token="x", require_auth=True, expect_public=True)


def test_load_test_contra_asgi_local():
    with TestClient(app):
        transport = httpx.ASGITransport(app=app)
        report = asyncio.run(
            run_load_suite(
                base_url="http://testserver",
                endpoint="/predict",
                n_requests=6,
                concurrencies=[1, 3],
                warmup=1,
                transport=transport,
            )
        )
    assert len(report["levels"]) == 2
    for lv in report["levels"]:
        assert lv["errors"] == 0
        assert lv["error_rate_pct"] == 0.0
        assert lv["throughput_rps"] > 0
        assert lv["latency_ms"]["p50"] <= lv["latency_ms"]["p95"] <= lv["latency_ms"]["p99"]
    md = render_load_md(report)
    assert "Throughput (req/s)" in md


def test_cloud_evidence_dry_run():
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "cloud_evidence.sh"
    proc = subprocess.run(["bash", str(script), "--dry-run"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "gcloud run services describe taller3-api" in proc.stdout
    assert "gcloud run services get-iam-policy taller3-api" in proc.stdout
    assert "smoke_test.py" in proc.stdout
    assert "load_test.py" in proc.stdout
    assert "--expect-public" in proc.stdout
