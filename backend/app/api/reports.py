"""Report retrieval, downloads and chart serving."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_owned_project
from ..models import ResearchProject, ResearchReport
from ..schemas import ReportOut
from ..services.storage import chart_dir, resolve_within

router = APIRouter(prefix="/api/research", tags=["reports"])

_SAFE_CHART = re.compile(r"^[A-Za-z0-9._-]{1,160}\.(png|svg|jpg)$")


def _report(db: Session, project: ResearchProject) -> ResearchReport:
    report = (
        db.query(ResearchReport)
        .filter(ResearchReport.research_id == project.id)
        .one_or_none()
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No report has been generated for this research yet",
        )
    return report


@router.get("/{research_id}/report", response_model=ReportOut)
def get_report(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> ReportOut:
    return ReportOut.model_validate(_report(db, project))


@router.get("/{research_id}/report/pdf")
def download_pdf(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
) -> FileResponse:
    report = _report(db, project)
    if not report.pdf_path or not Path(report.pdf_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PDF report file is missing")
    return FileResponse(
        report.pdf_path,
        media_type="application/pdf",
        filename=f"research-{project.id}-report.pdf",
    )


@router.get("/{research_id}/report/markdown")
def download_markdown(
    project: ResearchProject = Depends(get_owned_project), db: Session = Depends(get_db)
):
    report = _report(db, project)
    path = Path(report.markdown_path) if report.markdown_path else None
    if path and path.exists():
        return FileResponse(
            path,
            media_type="text/markdown; charset=utf-8",
            filename=f"research-{project.id}-report.md",
        )
    return FileResponse(
        _write_temp(project.id, report.report_content),
        media_type="text/markdown; charset=utf-8",
        filename=f"research-{project.id}-report.md",
    )


def _write_temp(research_id: int, content: str) -> Path:
    from ..services.storage import report_dir

    path = report_dir(research_id) / "research_report.md"
    if not path.exists():
        path.write_text(content, encoding="utf-8")
    return path


@router.get("/{research_id}/charts/{filename}")
def get_chart(
    filename: str,
    project: ResearchProject = Depends(get_owned_project),
):
    if not _SAFE_CHART.match(filename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid chart filename")
    path = resolve_within(chart_dir(project.id), filename)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chart not found")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
