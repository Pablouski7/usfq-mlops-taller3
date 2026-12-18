"""Pruebas locales (sin red) del empaquetado determinista y verificación del bundle de release."""
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scripts.build_bundle import RELEASE_FILES, build_bundle
from scripts.fetch_and_verify_bundle import fetch_and_verify
from scripts.prepare_release import verify_release

ROOT = Path(__file__).resolve().parents[1]


def test_build_bundle_es_determinista_y_completo(tmp_path):
    manifest = json.loads((ROOT / "release" / "manifest.json").read_text(encoding="utf-8"))
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    tar_a, bm_a, meta_a = build_bundle(output_dir=out_a)
    tar_b, bm_b, meta_b = build_bundle(output_dir=out_b)

    assert tar_a.read_bytes() == tar_b.read_bytes()
    assert bm_a.read_text(encoding="utf-8") == bm_b.read_text(encoding="utf-8")
    assert meta_a["bundle_sha256"] == meta_b["bundle_sha256"]
    assert meta_a["registered_model"] == manifest["registered_model"]
    assert meta_a["model_version"] == str(manifest["model_version"])
    assert meta_a["bundle_filename"] == f"release-v{manifest['model_version']}.tar.gz"

    expected_names = sorted(list(RELEASE_FILES) + ["requirements-serve.txt"])
    assert sorted(meta_a["files"].keys()) == expected_names
    with tarfile.open(tar_a, "r:gz") as tar:
        assert sorted(tar.getnames()) == expected_names
        for member in tar.getmembers():
            assert member.mtime == 0 and member.uid == 0 and member.gid == 0


def test_fetch_and_verify_bundle_local_ok_y_recupera_release(tmp_path):
    bundle_dir = tmp_path / "bundle_store"
    target_dir = tmp_path / "restored_release"
    req_out = tmp_path / "restored_requirements-serve.txt"

    _, _, meta = build_bundle(output_dir=bundle_dir)
    summary = fetch_and_verify(
        manifest_path=ROOT / "release" / "manifest.json",
        source_dir=bundle_dir,
        target_dir=target_dir,
        expected_bundle_sha256=meta["bundle_sha256"],
        write_requirements=req_out,
    )

    assert summary["status"] == "verified"
    assert summary["bundle_sha256"] == meta["bundle_sha256"]
    assert summary["model_version"] == meta["model_version"]
    assert summary["verified_files"] == len(RELEASE_FILES) + 1

    verified = verify_release(target_dir)
    assert verified["model_sha256"] == summary["model_sha256"]
    assert req_out.read_bytes() == (ROOT / "requirements-serve.txt").read_bytes()


def test_fetch_and_verify_falla_si_se_altera_el_tar(tmp_path):
    bundle_dir = tmp_path / "bundle_store"
    tar_path, _, _ = build_bundle(output_dir=bundle_dir)
    tar_path.write_bytes(tar_path.read_bytes() + b"corrupted")

    with pytest.raises(ValueError, match="SHA-256 del tar.gz inválido"):
        fetch_and_verify(
            manifest_path=ROOT / "release" / "manifest.json",
            source_dir=bundle_dir,
            target_dir=tmp_path / "out",
        )


def test_fetch_and_verify_falla_si_se_altera_archivo_interno_y_se_recalcula_tar(tmp_path):
    bundle_dir = tmp_path / "bundle_store"
    tar_path, bm_path, meta = build_bundle(output_dir=bundle_dir)

    # Reempaquetar alterando model.joblib pero actualizando solo bundle_sha256 (sin cambiar files)
    tampered_tar = tmp_path / "tampered.tar.gz"
    with tarfile.open(tar_path, "r:gz") as src_tar:
        with tampered_tar.open("wb") as raw_f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz_f:
                with tarfile.open(fileobj=gz_f, mode="w", format=tarfile.GNU_FORMAT) as dst_tar:
                    for m in src_tar.getmembers():
                        data = src_tar.extractfile(m).read()
                        if m.name == "model.joblib":
                            data = data + b"tampered"
                        info = tarfile.TarInfo(name=m.name)
                        info.size = len(data)
                        info.mtime = 0
                        dst_tar.addfile(info, io.BytesIO(data))

    tar_path.write_bytes(tampered_tar.read_bytes())
    meta["bundle_sha256"] = hashlib.sha256(tar_path.read_bytes()).hexdigest()
    bm_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="SHA-256 inválido para model.joblib"):
        fetch_and_verify(
            manifest_path=ROOT / "release" / "manifest.json",
            source_dir=bundle_dir,
            target_dir=tmp_path / "out",
        )


def test_fetch_and_verify_cli_retorna_codigo_no_cero_en_error(tmp_path):
    bundle_dir = tmp_path / "bundle_store"
    tar_path, _, _ = build_bundle(output_dir=bundle_dir)
    tar_path.write_bytes(b"not-a-valid-tar")

    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "fetch_and_verify_bundle.py"),
            "--source-dir",
            str(bundle_dir),
            "--target-dir",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "ERROR verificación de bundle" in proc.stderr


def test_publish_bundle_dry_run_funciona_localmente(tmp_path):
    out_dir = tmp_path / "staging"
    proc = subprocess.run(
        [
            "bash",
            str(ROOT / "scripts" / "publish_bundle.sh"),
            "--dry-run",
            "--python",
            sys.executable,
            "--output-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "[DRY-RUN] gcloud storage cp --custom-metadata=sha256=" in proc.stdout
    assert "gs://usfq-mlops-t3-ph-releases/releases/" in proc.stdout
    assert (out_dir / "bundle_manifest.json").exists()
