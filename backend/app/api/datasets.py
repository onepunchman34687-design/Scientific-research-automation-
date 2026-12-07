"""Dataset upload and analysis endpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_owned_project, rate_limit, get_current_user
from ..models import ResearchLog, ResearchProject, UploadedDataset, User
from ..schemas import DatasetOut
from ..services.storage import save_upload

router = APIRouter(prefix="/api/research", tags=["datasets"])


@router.post("/{research_id}/upload", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
def upload_dataset(
    file: UploadFile = File(...),
    project: ResearchProject = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetOut:
    rate_limit(f"upload:{user.id}", limit=30)
    if project.status in {"running", "queued", "awaiting_approval"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Datasets cannot be uploaded while a research workflow is running or awaiting approval",
        )
    stored = save_upload(project.id, file)
    dataset = UploadedDataset(
        research_id=project.id,
        original_filename=stored["original_filename"],
        stored_filename=stored["stored_filename"],
        file_format=stored["file_format"],
        file_size=stored["file_size"],
        checksum=stored["checksum"],
    )
    db.add(dataset)
    db.add(
        ResearchLog(
            research_id=project.id,
            event_type="dataset_uploaded",
            message=f"Uploaded {stored['original_filename']} ({stored['file_format']}, {stored['file_size']} bytes).",
        )
    )
    db.commit()
    db.refresh(dataset)
    return DatasetOut.model_validate(dataset)


@router.get("/{research_id}/datasets", response_model=list[DatasetOut])
def list_datasets(project: ResearchProject = Depends(get_owned_project)) -> list[DatasetOut]:
    return [DatasetOut.model_validate(dataset) for dataset in project.datasets]


@router.get("/{research_id}/analysis")
def analysis_results(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> dict[str, Any]:
    db.refresh(project)
    state = project.state_json or {}
    analysis = state.get("data_analysis_results") or {}
    if not analysis:
        return {
            "status": "unavailable",
            "message": "Data analysis has not run yet. Start the research workflow after uploading a dataset.",
            "datasets": [],
        }
    return {
        "status": "available" if analysis.get("datasets") else "no_dataset",
        "summary": analysis.get("summary"),
        "profile": analysis.get("profile") or {},
        "datasets": analysis.get("datasets") or [],
        "recommended_methods": analysis.get("recommended_methods") or [],
        "quality_report": analysis.get("quality_report") or {},
        "errors": analysis.get("errors") or [],
    }


@router.delete("/{research_id}/datasets/{dataset_id}", status_code=status.HTTP_200_OK)
def delete_dataset(
    dataset_id: int,
    project: ResearchProject = Depends(get_owned_project),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dataset = (
        db.query(UploadedDataset)
        .filter(UploadedDataset.id == dataset_id, UploadedDataset.research_id == project.id)
        .one_or_none()
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    if project.status in {"running", "awaiting_approval"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete data during an active run")
    stored = dataset.stored_filename
    cleaned = dataset.cleaned_filename
    db.delete(dataset)
    db.commit()
    # Remove the uploaded file and any cleaned copy from disk (best effort).
    for candidate in (stored, cleaned):
        if not candidate:
            continue
        try:
            path = Path(candidate)
            if path.is_file():
                path.unlink()
        except OSError:
            pass
    return {"deleted": True, "dataset_id": dataset_id}
