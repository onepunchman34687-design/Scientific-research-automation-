"""Agent 3 - Data Analysis: validation, profiling and non-destructive cleaning."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..models import UploadedDataset
from ..services.dataio import (
    DatasetError,
    build_profile,
    clean_dataframe,
    coerce_types,
    load_dataframe,
)
from ..services.storage import dataset_dir

MAX_ANALYSED_DATASETS = 3


class DataAnalysisAgent(BaseAgent):
    name = "data_analysis"
    tools = ["pandas", "NumPy", "SciPy", "file validation"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        datasets = state.get("datasets") or []
        if not datasets:
            results = {
                "datasets": [],
                "profile": {},
                "summary": (
                    "No dataset was supplied. Data-dependent analysis is therefore unavailable; the workflow "
                    "continues as a literature-based study and no empirical results are inferred."
                ),
                "recommended_methods": [],
                "warnings": [],
                "reasoning_engine": "deterministic-rules",
                "completed_at": iso_now(),
            }
            ctx.log("No datasets to analyse", agent=self.name, event_type="data_skipped", level="warning")
            return AgentResult(
                updates={"data_analysis_results": results},
                summary="No uploaded dataset; profiling skipped.",
                tools_used=["file validation"],
            )

        analysed: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        warnings: list[str] = []

        for entry in datasets[:MAX_ANALYSED_DATASETS]:
            stored = entry.get("stored_filename") or ""
            path = Path(stored)
            if not path.exists():
                errors.append(
                    {
                        "agent": self.name,
                        "stage": "data_analysis",
                        "message": f"Stored file for '{entry.get('original_filename')}' is missing on disk.",
                        "severity": "error",
                    }
                )
                continue
            try:
                frame = load_dataframe(path, entry.get("file_format") or "csv")
                frame, type_changes = coerce_types(frame)
                profile = build_profile(frame)
                numeric = profile["columns"]["numeric"]
                categorical = profile["columns"]["categorical"]
                cleaned, cleaning = clean_dataframe(frame, numeric, categorical)
                for column in type_changes:
                    cleaning["actions"].append({"action": "coerce_type", **column})

                cleaned_path = dataset_dir(ctx.project.id) / (
                    f"cleaned-{entry.get('dataset_id') or entry.get('id') or 'dataset'}.csv"
                )
                cleaned.to_csv(cleaned_path, index=False)

                entry_result = {
                    "dataset_id": entry.get("dataset_id") or entry.get("id"),
                    "filename": entry.get("original_filename"),
                    "stored_filename": stored,
                    "cleaned_filename": str(cleaned_path),
                    "checksum": entry.get("checksum"),
                    "profile": profile,
                    "cleaning": cleaning,
                    "type_changes": type_changes,
                    "reasoning_engine": "deterministic-rules",
                }
                analysed.append(entry_result)

                # Update stored metadata for the dataset row.
                dataset_id = entry.get("dataset_id") or entry.get("id")
                if dataset_id:
                    row = ctx.db.get(UploadedDataset, int(dataset_id))
                    if row and row.research_id == ctx.project.id:
                        row.row_count = profile["record_count"]
                        row.column_count = profile["column_count"]
                        row.columns_json = profile["schema"]
                        row.cleaned_filename = str(cleaned_path)

                findings = self._dataset_narrative(profile)
                entry_result["quality_notes"] = findings
                if profile["completeness_pct"] < 85:
                    warnings.append(
                        f"{entry.get('original_filename')}: only {profile['completeness_pct']}% of cells are populated."
                    )
                if profile["record_count"] < 30:
                    warnings.append(
                        f"{entry.get('original_filename')}: {profile['record_count']} records is small for inferential testing."
                    )
            except DatasetError as exc:
                errors.append(
                    {
                        "agent": self.name,
                        "stage": "data_analysis",
                        "message": str(exc),
                        "severity": "error",
                        "dataset": entry.get("original_filename"),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "agent": self.name,
                        "stage": "data_analysis",
                        "message": f"Unexpected analysis failure ({exc.__class__.__name__}) for "
                        f"{entry.get('original_filename')}.",
                        "severity": "error",
                    }
                )

        primary = analysed[0] if analysed else {}
        profile = primary.get("profile") or {}
        results = {
            "datasets": analysed,
            "profile": profile,
            "missing_report": profile.get("missing_report") or [],
            "quality_report": profile.get("quality_report") or {},
            "descriptive_statistics": profile.get("descriptive_statistics") or [],
            "correlation": profile.get("correlation") or {},
            "recommended_methods": profile.get("recommended_methods") or [],
            "summary": (
                f"Analysed {len(analysed)} dataset(s). The primary dataset "
                f"'{primary.get('filename')}' has {profile.get('record_count', 0)} records, "
                f"{profile.get('column_count', 0)} variables and {profile.get('completeness_pct', 0)}% cell completeness. "
                f"Cleaning acted on a separate copy; the original upload is preserved unchanged."
                if analysed
                else "No dataset could be analysed; see the recorded errors."
            ),
            "errors": errors,
            "warnings": warnings,
            "reasoning_engine": "deterministic-rules",
            "completed_at": iso_now(),
        }
        if primary:
            results["primary_dataset"] = {
                "dataset_id": primary["dataset_id"],
                "stored_filename": primary["stored_filename"],
                "cleaned_filename": primary["cleaned_filename"],
                "filename": primary["filename"],
            }

        summary = results["summary"]
        ctx.log(summary, agent=self.name, event_type="data_analysis_complete", level="warning" if errors else "info")
        return AgentResult(
            updates={
                "data_analysis_results": results,
                "datasets": [
                    {**dataset, "row_count": (dataset.get("row_count") or 0)}
                    for dataset in (state.get("datasets") or [])
                ],
                "errors": errors,
                "engine": "deterministic-rules",
            },
            summary=summary,
            tools_used=list(self.tools),
            warnings=warnings,
        )

    @staticmethod
    def _dataset_narrative(profile: dict[str, Any]) -> list[str]:
        notes = [
            f"{profile.get('record_count')} records x {profile.get('column_count')} variables "
            f"({profile.get('completeness_pct')}% complete)."
        ]
        if profile.get("duplicate_pct"):
            notes.append(f"{profile['duplicate_pct']}% of rows are exact duplicates.")
        if profile.get("missing_report"):
            worst = profile["missing_report"][0]
            notes.append(
                f"Highest missingness: '{worst['column']}' at {worst['missing_pct']}%."
            )
        if profile.get("outliers"):
            notes.append(
                f"{len(profile['outliers'])} variable(s) contain IQR-flagged outliers; they were retained, not deleted."
            )
        if profile.get("constant_columns"):
            notes.append(
                f"Constant variables (no information): {', '.join(profile['constant_columns'][:5])}."
            )
        return notes
