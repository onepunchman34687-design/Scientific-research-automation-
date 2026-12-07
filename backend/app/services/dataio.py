"""Dataset loading, profiling and cleaning. Original uploads are never modified."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

MAX_PROFILE_COLUMNS = 40
MAX_CORRELATION_COLUMNS = 12


class DatasetError(Exception):
    """Raised when an uploaded dataset cannot be read safely."""


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.datetime64, pd.Timestamp)):
        return str(value)
    return value


def load_dataframe(path: str | Path, fmt: str) -> pd.DataFrame:
    path = Path(path)
    try:
        if fmt == "csv":
            try:
                df = pd.read_csv(path)
            except UnicodeDecodeError:
                df = pd.read_csv(path, encoding="latin-1")
        elif fmt == "xlsx":
            df = pd.read_excel(path, sheet_name=0)
        elif fmt == "json":
            df = _read_json(path)
        else:
            raise DatasetError(f"Unsupported format: {fmt}")
    except DatasetError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface a user-safe message
        raise DatasetError(f"Could not parse the uploaded {fmt.upper()} file: {exc}") from exc

    if df is None or df.empty:
        raise DatasetError("The uploaded file contains no data rows")
    if df.shape[1] == 0:
        raise DatasetError("The uploaded file contains no columns")
    if df.shape[0] > 500_000:
        raise DatasetError("Dataset exceeds the 500,000 row limit for analysis")
    # Defensive: duplicate column names break analysis.
    if df.columns.duplicated().any():
        df = df.loc[:, ~df.columns.duplicated()]
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _read_json(path: Path) -> pd.DataFrame:
    raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if isinstance(raw, list):
        return pd.json_normalize(raw, max_level=1)
    if isinstance(raw, dict):
        for key in ("data", "records", "rows", "items", "results"):
            if isinstance(raw.get(key), list):
                return pd.json_normalize(raw[key], max_level=1)
        # A mapping of column -> list of values
        if all(isinstance(v, list) for v in raw.values()) and raw:
            return pd.DataFrame(raw)
        return pd.json_normalize(raw)
    raise DatasetError("JSON dataset must be an object or array of objects")


def coerce_types(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Best-effort type inference with an audit trail of coerced columns."""
    df = df.copy()
    changes: list[dict[str, Any]] = []
    for column in df.columns:
        series = df[column]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
            continue
        non_null = series.dropna()
        if non_null.empty:
            continue
        if series.dtype == object:
            stripped = non_null.astype(str).str.strip()
            numeric = pd.to_numeric(stripped, errors="coerce")
            if numeric.notna().mean() >= 0.85:
                df[column] = pd.to_numeric(series.astype(str).str.strip(), errors="coerce")
                changes.append(
                    {
                        "column": column,
                        "from": "text",
                        "to": "numeric",
                        "reason": f"{numeric.notna().mean():.0%} of values parsed as numbers",
                        "failed_values": int(numeric.isna().sum()),
                    }
                )
                continue
            datetime_try = pd.to_datetime(stripped, errors="coerce", format="mixed")
            if datetime_try.notna().mean() >= 0.85 and not numeric.notna().mean() >= 0.85:
                df[column] = pd.to_datetime(series, errors="coerce", format="mixed")
                changes.append(
                    {
                        "column": column,
                        "from": "text",
                        "to": "datetime",
                        "reason": f"{datetime_try.notna().mean():.0%} of values parsed as dates",
                        "failed_values": int(datetime_try.isna().sum()),
                    }
                )
    return df, changes


_ID_NAME = re.compile(r"(^|[ _-])(id|uuid|guid|index|idx|code|key)$|^unnamed: ?0$", re.I)


def _is_identifier(column: str, series: pd.Series) -> bool:
    """Row identifiers must not be used as scientific predictors."""
    if not _ID_NAME.search(column.strip()):
        return False
    non_null = series.dropna()
    if non_null.empty:
        return False
    return non_null.nunique() / len(non_null) >= 0.9


def classify_columns(df: pd.DataFrame) -> dict[str, list[str]]:
    numeric, categorical, datetime_cols, text, identifiers = [], [], [], [], []
    for column in df.columns:
        series = df[column]
        if pd.api.types.is_numeric_dtype(series):
            unique = series.nunique(dropna=True)
            # Low-cardinality integers are plausible group labels but are kept numeric for stats.
            numeric.append(column)
        elif pd.api.types.is_datetime64_any_dtype(series):
            datetime_cols.append(column)
        elif series.nunique(dropna=True) <= max(20, int(len(series) * 0.05)):
            categorical.append(column)
        else:
            text.append(column)
    for column in list(numeric):
        if _is_identifier(column, df[column]):
            identifiers.append(column)
            numeric.remove(column)
    for column in list(categorical):
        if _is_identifier(column, df[column].astype(str)):
            identifiers.append(column)
            categorical.remove(column)
    return {
        "numeric": numeric,
        "categorical": categorical,
        "datetime": datetime_cols,
        "free_text": text,
        "identifiers": identifiers,
    }


def missing_report(df: pd.DataFrame) -> list[dict[str, Any]]:
    report = []
    for column in df.columns:
        missing = int(df[column].isna().sum())
        if missing:
            report.append(
                {
                    "column": column,
                    "missing": missing,
                    "missing_pct": round(missing / max(len(df), 1) * 100, 2),
                }
            )
    report.sort(key=lambda r: r["missing_pct"], reverse=True)
    return report


def outlier_report(df: pd.DataFrame, numeric_columns: list[str]) -> list[dict[str, Any]]:
    outliers = []
    for column in numeric_columns[:MAX_PROFILE_COLUMNS]:
        series = pd.to_numeric(df[column], errors="coerce").dropna()
        if len(series) < 8:
            continue
        q1, q3 = series.quantile([0.25, 0.75])
        iqr = q3 - q1
        if iqr == 0:
            continue
        low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (series < low) | (series > high)
        count = int(mask.sum())
        if count:
            outliers.append(
                {
                    "column": column,
                    "count": count,
                    "pct": round(count / len(series) * 100, 2),
                    "bounds": [round(float(low), 4), round(float(high), 4)],
                    "method": "IQR 1.5x",
                }
            )
    return outliers


def descriptive_stats(df: pd.DataFrame, numeric_columns: list[str]) -> list[dict[str, Any]]:
    rows = []
    for column in numeric_columns[:MAX_PROFILE_COLUMNS]:
        series = pd.to_numeric(df[column], errors="coerce").dropna()
        if series.empty:
            continue
        rows.append(
            {
                "column": column,
                "count": int(series.count()),
                "mean": round(float(series.mean()), 4),
                "std": round(float(series.std()), 4) if len(series) > 1 else 0.0,
                "min": round(float(series.min()), 4),
                "q1": round(float(series.quantile(0.25)), 4),
                "median": round(float(series.median()), 4),
                "q3": round(float(series.quantile(0.75)), 4),
                "max": round(float(series.max()), 4),
                "skew": round(float(series.skew()), 4) if len(series) > 2 else 0.0,
                "kurtosis": round(float(series.kurtosis()), 4) if len(series) > 3 else 0.0,
                "missing": int(df[column].isna().sum()),
            }
        )
    return rows


def correlation_matrix(
    df: pd.DataFrame, numeric_columns: list[str]
) -> tuple[list[str], list[list[float | None]], list[dict[str, Any]]]:
    columns = []
    for column in numeric_columns:
        series = pd.to_numeric(df[column], errors="coerce")
        if series.nunique(dropna=True) > 1:
            columns.append(column)
    columns = columns[:MAX_CORRELATION_COLUMNS]
    if len(columns) < 2:
        return [], [], []

    frame = df[columns].apply(pd.to_numeric, errors="coerce")
    matrix = frame.corr(numeric_only=True, method="pearson")
    labels = list(matrix.columns)
    values: list[list[float | None]] = []
    for row in matrix.itertuples(index=False):
        values.append([None if pd.isna(v) else round(float(v), 4) for v in row])

    pairs = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            subset = frame[[labels[i], labels[j]]].dropna()
            if len(subset) < 3:
                continue
            r, p = stats.pearsonr(subset.iloc[:, 0], subset.iloc[:, 1])
            if pd.isna(r):
                continue
            pairs.append(
                {
                    "x": labels[i],
                    "y": labels[j],
                    "pearson_r": round(float(r), 4),
                    "p_value": round(float(p), 6),
                    "n": int(len(subset)),
                    "strength": _strength(abs(float(r))),
                }
            )
    pairs.sort(key=lambda p: abs(p["pearson_r"]), reverse=True)
    return labels, values, pairs[:12]


def _strength(value: float) -> str:
    if value >= 0.7:
        return "strong"
    if value >= 0.4:
        return "moderate"
    if value >= 0.2:
        return "weak"
    return "negligible"


def clean_dataframe(df: pd.DataFrame, numeric_columns: list[str], categorical_columns: list[str]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Produce a cleaned copy with a full audit trail. The original frame is untouched."""
    cleaned = df.copy()
    actions: list[dict[str, Any]] = []

    for column in cleaned.columns:
        if cleaned[column].dtype == object:
            stripped = cleaned[column].astype(str).str.strip()
            cleaned[column] = cleaned[column].where(cleaned[column].isna(), stripped)
            blank = cleaned[column].astype(str).str.strip().eq("") & cleaned[column].notna()
            if blank.any():
                cleaned.loc[blank, column] = np.nan
                actions.append(
                    {
                        "action": "blank_text_to_null",
                        "column": column,
                        "rows": int(blank.sum()),
                    }
                )

    duplicates_before = int(cleaned.duplicated().sum())
    if duplicates_before:
        cleaned = cleaned.drop_duplicates().reset_index(drop=True)
        actions.append(
            {
                "action": "remove_exact_duplicates",
                "rows": duplicates_before,
                "note": "Original dataset retained separately.",
            }
        )

    for column in cleaned.columns:
        series = cleaned[column]
        missing = int(series.isna().sum())
        if not missing:
            continue
        if column in numeric_columns:
            median = series.median()
            if pd.notna(median):
                cleaned[column] = series.fillna(median)
                actions.append(
                    {
                        "action": "impute_median",
                        "column": column,
                        "rows": missing,
                        "value": round(float(median), 4),
                    }
                )
        elif column in categorical_columns:
            mode = series.mode(dropna=True)
            fill = mode.iloc[0] if not mode.empty else "unknown"
            cleaned[column] = series.fillna(fill)
            actions.append(
                {
                    "action": "impute_mode",
                    "column": column,
                    "rows": missing,
                    "value": str(fill),
                }
            )

    report = {
        "actions": actions,
        "duplicates_removed": duplicates_before,
        "rows_before": int(len(df)),
        "rows_after": int(len(cleaned)),
        "columns_before": int(df.shape[1]),
        "columns_after": int(cleaned.shape[1]),
        "original_preserved": True,
        "note": "Cleaning is applied to a separate copy; the original upload is unchanged.",
    }
    return cleaned, report


def recommended_methods(profile: dict[str, Any]) -> list[dict[str, str]]:
    numeric = profile["columns"]["numeric"]
    categorical = profile["columns"]["categorical"]
    rows = profile["record_count"]
    methods: list[dict[str, str]] = []
    if rows < 30:
        methods.append(
            {
                "method": "Descriptive statistics only",
                "reason": f"Only {rows} rows are available; inferential tests would be underpowered.",
            }
        )
    if len(numeric) >= 2:
        methods.append({"method": "Pearson correlation", "reason": "Two or more numeric variables detected."})
        methods.append({"method": "Spearman correlation", "reason": "Robust to non-normality and monotonic relations."})
        methods.append({"method": "Linear regression", "reason": "Enables effect estimation with confidence intervals."})
    if numeric and categorical:
        methods.append(
            {
                "method": "Welch t-test / ANOVA",
                "reason": "Numeric outcome with categorical grouping variable detected.",
            }
        )
    if len(categorical) >= 2:
        methods.append({"method": "Chi-square test of independence", "reason": "Two categorical variables detected."})
    if not methods:
        methods.append(
            {
                "method": "Descriptive statistics only",
                "reason": "No suitable numeric or categorical variable pairs were found.",
            }
        )
    return methods


def build_profile(df: pd.DataFrame) -> dict[str, Any]:
    classified = classify_columns(df)
    numeric = classified["numeric"]
    missing = missing_report(df)
    duplicates = int(df.duplicated().sum())
    outliers = outlier_report(df, numeric)
    descriptive = descriptive_stats(df, numeric)
    labels, matrix, pairs = correlation_matrix(df, numeric)
    constant_columns = [c for c in df.columns if df[c].nunique(dropna=True) <= 1]
    total_cells = max(len(df) * max(df.shape[1], 1), 1)
    missing_cells = int(df.isna().sum().sum())

    profile: dict[str, Any] = {
        "record_count": int(len(df)),
        "column_count": int(df.shape[1]),
        "columns": classified,
        "schema": [
            {
                "name": str(column),
                "dtype": str(df[column].dtype),
                "non_null": int(df[column].notna().sum()),
                "unique": int(df[column].nunique(dropna=True)),
                "sample": [str(v) for v in df[column].dropna().head(3).tolist()],
            }
            for column in df.columns[:MAX_PROFILE_COLUMNS]
        ],
        "missing_report": missing,
        "missing_cells": missing_cells,
        "completeness_pct": round((1 - missing_cells / total_cells) * 100, 2),
        "duplicate_rows": duplicates,
        "duplicate_pct": round(duplicates / max(len(df), 1) * 100, 2),
        "outliers": outliers,
        "constant_columns": constant_columns,
        "descriptive_statistics": descriptive,
        "correlation": {"labels": labels, "matrix": matrix, "top_pairs": pairs},
        "correlation_top_pairs": pairs,
    }
    profile["recommended_methods"] = recommended_methods(profile)
    profile["quality_report"] = {
        "completeness_pct": profile["completeness_pct"],
        "duplicate_pct": profile["duplicate_pct"],
        "columns_with_missing": len(missing),
        "outlier_columns": len(outliers),
        "constant_columns": len(constant_columns),
    }
    return _json_safe(profile)
