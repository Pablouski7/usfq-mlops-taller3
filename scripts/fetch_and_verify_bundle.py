#!/usr/bin/env python3
"""Descarga un bundle de release desde GCS (o directorio local), verifica todos sus SHA-256
y lo descomprime en `release/`.

Falla con código != 0 ante cualquier discrepancia de hash, nombre de archivo, versión o ruta insegura.

Uso:
    # Desde GCS leyendo modelo y versión de release/manifest.json:
    python scripts/fetch_and_verify_bundle.py --bucket usfq-mlops-t3-ph-releases

    # Modo local sin red (para pruebas):
    python scripts/fetch_and_verify_bundle.py --source-dir dist/bundle --target-dir /tmp/release_out
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "release" / "manifest.json"
DEFAULT_TARGET_DIR = ROOT / "release"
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


def _download_from_gcs(
    bucket: str,
    object_path: str,
    dest: Path,
    transport: str = "auto",
) -> None:
    uri = f"gs://{bucket}/{object_path}"
    use_gcloud = transport == "gcloud" or (transport == "auto" and shutil.which("gcloud") is not None)
    if use_gcloud:
        proc = subprocess.run(
            ["gcloud", "storage", "cp", uri, str(dest)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Error al descargar {uri} con gcloud: {proc.stderr.strip()}")
        return

    try:
        from google.cloud import storage  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "No se encontró 'gcloud' en PATH ni la librería 'google-cloud-storage' para descargar desde GCS."
        ) from exc

    client = storage.Client()
    blob = client.bucket(bucket).blob(object_path)
    blob.download_to_filename(str(dest))


def _safe_extract_tar(tar_path: Path, extract_dir: Path) -> list[str]:
    extracted_names: list[str] = []
    base = extract_dir.resolve()
    with tarfile.open(tar_path, mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                raise ValueError(f"Entrada no permitida en el tar (no es archivo regular): {member.name}")
            if member.name.startswith("/") or ".." in Path(member.name).parts:
                raise ValueError(f"Ruta insegura en el tar: {member.name}")
            dest = (extract_dir / member.name).resolve()
            if base not in dest.parents:
                raise ValueError(f"Intento de path traversal en el tar: {member.name}")
            src = tar.extractfile(member)
            if src is None:
                raise ValueError(f"No se pudo leer el miembro del tar: {member.name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read())
            extracted_names.append(member.name)
    return sorted(extracted_names)


def fetch_and_verify(
    *,
    manifest_path: Path | None = DEFAULT_MANIFEST,
    model_name: str | None = None,
    model_version: str | None = None,
    bucket: str = DEFAULT_BUCKET,
    source_dir: Path | None = None,
    target_dir: Path = DEFAULT_TARGET_DIR,
    expected_bundle_sha256: str | None = None,
    check_repo_manifest: bool = True,
    write_requirements: Path | None = None,
    transport: str = "auto",
) -> dict:
    """Descarga, valida hashes y descomprime el bundle en target_dir."""
    repo_manifest: dict | None = None
    if manifest_path is not None and manifest_path.exists():
        repo_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    resolved_model = model_name or (str(repo_manifest["registered_model"]) if repo_manifest else None)
    resolved_version = model_version or (str(repo_manifest["model_version"]) if repo_manifest else None)
    if not resolved_model or not resolved_version:
        raise ValueError("Debe proporcionar --manifest existente o ambos --model y --version.")

    bundle_filename = f"release-v{resolved_version}.tar.gz"
    prefix = f"releases/{resolved_model}/v{resolved_version}"

    with tempfile.TemporaryDirectory(prefix="t3-bundle-") as tmp:
        tmp_dir = Path(tmp)
        dl_manifest_path = tmp_dir / "bundle_manifest.json"
        dl_bundle_path = tmp_dir / bundle_filename

        if source_dir is not None:
            src_manifest = source_dir / "bundle_manifest.json"
            src_bundle = source_dir / bundle_filename
            if not src_manifest.exists():
                raise FileNotFoundError(f"Falta bundle_manifest.json en {source_dir}")
            if not src_bundle.exists():
                raise FileNotFoundError(f"Falta {bundle_filename} en {source_dir}")
            shutil.copy2(src_manifest, dl_manifest_path)
            shutil.copy2(src_bundle, dl_bundle_path)
            source_uri = str(src_bundle.resolve())
        else:
            _download_from_gcs(bucket, f"{prefix}/bundle_manifest.json", dl_manifest_path, transport=transport)
            _download_from_gcs(bucket, f"{prefix}/{bundle_filename}", dl_bundle_path, transport=transport)
            source_uri = f"gs://{bucket}/{prefix}/{bundle_filename}"

        bundle_manifest = json.loads(dl_manifest_path.read_text(encoding="utf-8"))

        if str(bundle_manifest.get("registered_model")) != resolved_model:
            raise ValueError(
                f"Modelo en bundle_manifest no coincide: {bundle_manifest.get('registered_model')} != {resolved_model}"
            )
        if str(bundle_manifest.get("model_version")) != resolved_version:
            raise ValueError(
                f"Versión en bundle_manifest no coincide: {bundle_manifest.get('model_version')} != {resolved_version}"
            )
        if bundle_manifest.get("bundle_filename") != bundle_filename:
            raise ValueError(
                f"Nombre de archivo en bundle_manifest no coincide: {bundle_manifest.get('bundle_filename')} != {bundle_filename}"
            )

        got_bundle_sha = sha256_file(dl_bundle_path)
        manifest_bundle_sha = bundle_manifest.get("bundle_sha256")
        if got_bundle_sha != manifest_bundle_sha:
            raise ValueError(f"SHA-256 del tar.gz inválido: {got_bundle_sha} != {manifest_bundle_sha}")
        if expected_bundle_sha256 and got_bundle_sha != expected_bundle_sha256:
            raise ValueError(
                f"SHA-256 del tar.gz no coincide con --expected-bundle-sha256: {got_bundle_sha} != {expected_bundle_sha256}"
            )

        extract_dir = tmp_dir / "extracted"
        extract_dir.mkdir()
        extracted_names = _safe_extract_tar(dl_bundle_path, extract_dir)

        expected_files: dict = bundle_manifest.get("files", {})
        if sorted(expected_files.keys()) != extracted_names:
            raise ValueError(
                f"Contenido del tar difiere de bundle_manifest: {extracted_names} != {sorted(expected_files.keys())}"
            )

        for fname, fmeta in expected_files.items():
            fpath = extract_dir / fname
            got_sha = sha256_file(fpath)
            if got_sha != fmeta["sha256"]:
                raise ValueError(f"SHA-256 inválido para {fname}: {got_sha} != {fmeta['sha256']}")
            got_size = fpath.stat().st_size
            if got_size != int(fmeta["size_bytes"]):
                raise ValueError(f"Tamaño inválido para {fname}: {got_size} != {fmeta['size_bytes']}")

        inner_manifest = json.loads((extract_dir / "manifest.json").read_text(encoding="utf-8"))
        for fname, hash_key in MANIFEST_HASH_CHECKS.items():
            fpath = extract_dir / fname
            if not fpath.exists():
                raise ValueError(f"Falta artefacto requerido dentro del bundle: {fname}")
            got = sha256_file(fpath)
            if got != inner_manifest[hash_key]:
                raise ValueError(f"Hash interno de manifest.json inválido en {fname}: {got} != {inner_manifest[hash_key]}")

        if check_repo_manifest and repo_manifest is not None and model_version is None:
            if inner_manifest["model_sha256"] != repo_manifest["model_sha256"]:
                raise ValueError(
                    "El model_sha256 del bundle descargado no coincide con release/manifest.json del commit: "
                    f"{inner_manifest['model_sha256']} != {repo_manifest['model_sha256']}"
                )

        target_dir.mkdir(parents=True, exist_ok=True)
        for fname in RELEASE_FILES:
            shutil.copy2(extract_dir / fname, target_dir / fname)

        if write_requirements is not None:
            shutil.copy2(extract_dir / "requirements-serve.txt", write_requirements)

    return {
        "status": "verified",
        "source_uri": source_uri,
        "registered_model": resolved_model,
        "model_version": resolved_version,
        "run_id": inner_manifest["run_id"],
        "model_sha256": inner_manifest["model_sha256"],
        "bundle_sha256": got_bundle_sha,
        "target_dir": str(target_dir),
        "verified_files": len(expected_files),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--model", default=None, help="sobrescribe registered_model del manifiesto")
    ap.add_argument("--version", default=None, help="sobrescribe model_version del manifiesto")
    ap.add_argument("--bucket", default=DEFAULT_BUCKET)
    ap.add_argument("--source-dir", type=Path, default=None, help="directorio local con el bundle (modo offline)")
    ap.add_argument("--target-dir", type=Path, default=DEFAULT_TARGET_DIR)
    ap.add_argument("--expected-bundle-sha256", default=None)
    ap.add_argument(
        "--no-check-repo-manifest",
        action="store_true",
        help="no exigir coincidencia con release/manifest.json local",
    )
    ap.add_argument("--write-requirements", type=Path, default=None)
    ap.add_argument("--transport", choices=("auto", "gcloud", "gcs-python"), default="auto")
    ap.add_argument("--write-summary", type=Path, default=None, help="guarda resumen JSON de verificación")
    args = ap.parse_args()

    try:
        summary = fetch_and_verify(
            manifest_path=args.manifest,
            model_name=args.model,
            model_version=args.version,
            bucket=args.bucket,
            source_dir=args.source_dir,
            target_dir=args.target_dir,
            expected_bundle_sha256=args.expected_bundle_sha256,
            check_repo_manifest=not args.no_check_repo_manifest,
            write_requirements=args.write_requirements,
            transport=args.transport,
        )
    except Exception as exc:
        raise SystemExit(f"ERROR verificación de bundle: {exc}") from exc

    if args.write_summary is not None:
        args.write_summary.parent.mkdir(parents=True, exist_ok=True)
        args.write_summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
