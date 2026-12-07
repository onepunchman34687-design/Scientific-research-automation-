"""Safe filesystem storage for uploads, charts and reports."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from ..config import get_settings

settings = get_settings()

_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]")
_CHUNK = 1024 * 256


def project_dir(research_id: int) -> Path:
    path = (settings.storage_dir / f"research_{research_id}").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def dataset_dir(research_id: int) -> Path:
    path = project_dir(research_id) / "datasets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def chart_dir(research_id: int) -> Path:
    path = project_dir(research_id) / "charts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def report_dir(research_id: int) -> Path:
    path = project_dir(research_id) / "reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(name: str) -> str:
    """Reduce an uploaded name to a basename with a restricted character set."""
    base = Path(name or "dataset").name
    base = _UNSAFE.sub("_", base).strip(" .")
    if not base:
        base = "dataset"
    return base[:180]


def resolve_within(base: Path, filename: str) -> Path:
    base = base.resolve()
    candidate = (base / Path(filename).name).resolve()
    if base != candidate and base not in candidate.parents:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsafe file path")
    return candidate


def detect_format(filename: str) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    aliases = {"xlsm": "xlsx", "xls": "xlsx", "txt": "csv"}
    return aliases.get(suffix, suffix)


def save_upload(research_id: int, upload: UploadFile) -> dict:
    """Stream an upload to disk with extension, size and path validation."""
    original = safe_filename(upload.filename or "dataset")
    fmt = detect_format(original)
    if fmt not in settings.upload_formats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{fmt or 'unknown'}'. Allowed: "
            f"{sorted(settings.upload_formats)}",
        )

    stored_name = f"{uuid.uuid4().hex}.{fmt}"
    target = resolve_within(dataset_dir(research_id), stored_name)

    digest = hashlib.sha256()
    total = 0
    with target.open("wb") as handle:
        while True:
            chunk = upload.file.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > settings.max_upload_bytes:
                handle.close()
                target.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)} MiB limit",
                )
            digest.update(chunk)
            handle.write(chunk)

    if total == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    return {
        "original_filename": original,
        "stored_filename": str(target),
        "stored_name": stored_name,
        "file_format": fmt,
        "file_size": total,
        "checksum": digest.hexdigest(),
    }


def relative_storage_path(path: str | Path) -> str:
    try:
        return Path(path).resolve().relative_to(settings.storage_dir.resolve()).as_posix()
    except ValueError:
        return Path(path).name
