#!/usr/bin/env python3
"""Empaqueta el release de forma determinista (.tar.gz) y genera bundle_manifest.json.

Lee versión, modelo y hashes desde `release/manifest.json` sin fijar v1/v2 en duro.

Uso:
    python scripts/build_bundle.py
    python scripts/build_bundle.py --release-dir release --output-dir dist/bundle
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RELEASE_DIR = ROOT / "release"
DEFAULT_REQUIREMENTS = ROOT / "requirements-serve.txt"
DEFAULT_OUTPUT_DIR = ROOT / "dist" / "bundle"
DEFAULT_BUCKET = "usfq-mlops-t3-ph-releases"

RELEASE_FILES = (
    "canton_features_futuro.json",
    "input_example.json",
    "manifest.json",
    "metadata.json",
    "model.joblib",
    "schema.json",
)

MANIFEST_HASH_CHECKS = {
    "model.joblib": "model_sha256",
    "canton_features_futuro.json": "canton_features_sha256",
    "schema.json": "schema_sha256",
    "metadata.json": "metadata_sha256",
    "input_example.json": "input_example_sha256",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_source_release(release_dir: Path) -> dict:
    manifest_path = release_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Falta el manifiesto de release: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for fname, hash_key in MANIFEST_HASH_CHECKS.items():
        fpath = release_dir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Falta artefacto requerido en {release_dir}: {fname}")
        got = sha256_file(fpath)
        expected = manifest.get(hash_key)
        if not expected:
            raise ValueError(f"Falta la clave '{hash_key}' en {manifest_path}")
        if got != expected:
            raise ValueError(f"Integridad inválida en {fname}: {got} != {expected}")
    return manifest


def build_bundle(
    release_dir: Path = DEFAULT_RELEASE_DIR,
    requirements_path: Path = DEFAULT_REQUIREMENTS,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    bucket: str = DEFAULT_BUCKET,
) -> tuple[Path, Path, dict]:
    """Construye un tar.gz determinista y su bundle_manifest.json."""
    manifest = verify_source_release(release_dir)
    if not requirements_path.exists():
        raise FileNotFoundError(f"Falta archivo de dependencias de servicio: {requirements_path}")

    registered_model = str(manifest["registered_model"])
    model_version = str(manifest["model_version"])
    bundle_filename = f"release-v{model_version}.tar.gz"

    entries: list[tuple[str, Path]] = [(name, release_dir / name) for name in RELEASE_FILES]
    entries.append(("requirements-serve.txt", requirements_path))
    entries.sort(key=lambda item: item[0])

    files_meta: dict[str, dict[str, int | str]] = {}
    output_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = output_dir / bundle_filename

    with bundle_path.open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0, compresslevel=9) as gz_f:
            with tarfile.open(fileobj=gz_f, mode="w", format=tarfile.GNU_FORMAT) as tar:
                for arcname, src_path in entries:
                    data = src_path.read_bytes()
                    files_meta[arcname] = {
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "size_bytes": len(data),
                    }
                    info = tarfile.TarInfo(name=arcname)
                    info.size = len(data)
                    info.mtime = 0
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    info.mode = 0o644
                    tar.addfile(info, io.BytesIO(data))

    bundle_sha256 = sha256_file(bundle_path)
    bundle_size = bundle_path.stat().st_size
    gcs_prefix = f"gs://{bucket}/releases/{registered_model}/v{model_version}"

    bundle_manifest = {
        "schema_version": "1.0",
        "registered_model": registered_model,
        "model_version": model_version,
        "alias": str(manifest.get("alias", "")),
        "run_id": str(manifest.get("run_id", "")),
        "code_commit": str(manifest.get("code_commit", "")),
        "prepared_at_utc": str(manifest.get("prepared_at_utc", "")),
        "bundle_filename": bundle_filename,
        "bundle_sha256": bundle_sha256,
        "bundle_size_bytes": bundle_size,
        "gcs_prefix": gcs_prefix,
        "gcs_uri": f"{gcs_prefix}/{bundle_filename}",
        "gcs_manifest_uri": f"{gcs_prefix}/bundle_manifest.json",
        "files": files_meta,
    }
    bundle_manifest_path = output_dir / "bundle_manifest.json"
    bundle_manifest_path.write_text(
        json.dumps(bundle_manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return bundle_path, bundle_manifest_path, bundle_manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release-dir", type=Path, default=DEFAULT_RELEASE_DIR)
    ap.add_argument("--requirements", type=Path, default=DEFAULT_REQUIREMENTS)
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    ap.add_argument("--bucket", default=DEFAULT_BUCKET)
    args = ap.parse_args()

    bundle_path, manifest_path, meta = build_bundle(
        release_dir=args.release_dir,
        requirements_path=args.requirements,
        output_dir=args.output_dir,
        bucket=args.bucket,
    )
    print(
        f"OK bundle determinista generado: {bundle_path} "
        f"(v{meta['model_version']}, {meta['bundle_size_bytes']} bytes, sha256={meta['bundle_sha256']})"
    )
    print(f"Manifiesto del bundle: {manifest_path}")
    print(f"Destino GCS sugerido: {meta['gcs_uri']}")


if __name__ == "__main__":
    main()
