"""Scientific chart generation with Matplotlib (Agg backend, no display needed)."""
from __future__ import annotations

import logging
import uuid
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import rcParams  # noqa: E402

from .storage import chart_dir  # noqa: E402

logger = logging.getLogger(__name__)

rcParams.update(
    {
        "figure.facecolor": "white",
        "axes.facecolor": "#fbfbfd",
        "axes.edgecolor": "#c9cbd6",
        "axes.labelcolor": "#2b2d3a",
        "text.color": "#2b2d3a",
        "xtick.color": "#5a5d6b",
        "ytick.color": "#5a5d6b",
        "axes.grid": True,
        "grid.color": "#e6e8ef",
        "grid.linewidth": 0.7,
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
    }
)

PALETTE = ["#3d5afe", "#00b8a9", "#f6a821", "#e05d5d", "#8a63d2", "#2f9e44"]


def _save(fig, research_id: int, slug: str, title: str, description: str, chart_type: str) -> dict[str, Any]:
    filename = f"{slug}-{uuid.uuid4().hex[:8]}.png"
    path = chart_dir(research_id) / filename
    fig.tight_layout()
    fig.savefig(path, dpi=130, format="png", bbox_inches="tight")
    plt.close(fig)
    return {
        "id": slug,
        "title": title,
        "type": chart_type,
        "filename": filename,
        "path": str(path),
        "url": f"/api/research/{research_id}/charts/{filename}",
        "description": description,
        "alt_text": f"{title}. {description}",
    }


def _numeric_series(df: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(df[column], errors="coerce").dropna()


def distribution_chart(df: pd.DataFrame, column: str, research_id: int) -> dict[str, Any] | None:
    series = _numeric_series(df, column)
    if len(series) < 3 or series.nunique() < 2:
        return None
    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    ax.hist(series, bins=min(30, max(8, int(np.sqrt(len(series))))), color=PALETTE[0], alpha=0.78, edgecolor="white")
    ax.axvline(series.mean(), color=PALETTE[3], linestyle="--", linewidth=1.4, label=f"Mean {series.mean():.2f}")
    ax.axvline(series.median(), color=PALETTE[1], linestyle=":", linewidth=1.4, label=f"Median {series.median():.2f}")
    ax.set_title(f"Distribution of {column} (n = {len(series)})")
    ax.set_xlabel(column)
    ax.set_ylabel("Frequency")
    ax.legend(frameon=False, fontsize=8)
    return _save(
        fig,
        research_id,
        "distribution",
        f"Distribution of {column}",
        f"Histogram of {column} with mean and median markers; n = {len(series)}.",
        "histogram",
    )


def correlation_heatmap(labels: list[str], matrix: list[list[float | None]], research_id: int) -> dict[str, Any] | None:
    if len(labels) < 2 or not matrix:
        return None
    data = np.array([[np.nan if v is None else v for v in row] for row in matrix], dtype=float)
    size = max(3.4, min(6.4, 0.62 * len(labels) + 2.2))
    fig, ax = plt.subplots(figsize=(size + 1.2, size))
    image = ax.imshow(data, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=7.5)
    ax.set_yticklabels(labels, fontsize=7.5)
    ax.grid(False)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if not np.isnan(data[i, j]):
                ax.text(
                    j, i, f"{data[i, j]:.2f}", ha="center", va="center",
                    fontsize=6.5, color="white" if abs(data[i, j]) > 0.55 else "#33353f",
                )
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04, label="Pearson r")
    ax.set_title("Correlation matrix (Pearson)")
    return _save(
        fig,
        research_id,
        "correlation-heatmap",
        "Correlation matrix",
        "Pairwise Pearson correlation coefficients between numeric variables.",
        "heatmap",
    )


def scatter_with_fit(df: pd.DataFrame, x: str, y: str, regression: dict[str, Any] | None, research_id: int) -> dict[str, Any] | None:
    frame = pd.concat([_numeric_series(df, x), _numeric_series(df, y)], axis=1).dropna()
    frame.columns = ["x", "y"]
    if len(frame) < 5 or frame["x"].nunique() < 2:
        return None
    fig, ax = plt.subplots(figsize=(7.0, 4.1))
    ax.scatter(frame["x"], frame["y"], s=22, alpha=0.65, color=PALETTE[0], edgecolor="white", linewidth=0.4)
    slope = intercept = None
    if regression and regression.get("coefficients"):
        for coefficient in regression["coefficients"]:
            if coefficient["variable"] == x:
                slope = coefficient["coefficient"]
                intercept = regression.get("intercept")
    if slope is None:
        slope, intercept = np.polyfit(frame["x"], frame["y"], 1)
    grid = np.linspace(frame["x"].min(), frame["x"].max(), 100)
    ax.plot(grid, slope * grid + (intercept or 0), color=PALETTE[3], linewidth=1.8, label=f"Fit: y = {slope:.3f}x")
    r = frame["x"].corr(frame["y"])
    ax.set_title(f"{y} vs {x} (Pearson r = {r:.3f})")
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.legend(frameon=False, fontsize=8)
    return _save(
        fig,
        research_id,
        "scatter-fit",
        f"{y} versus {x}",
        f"Scatter plot of {y} against {x} with a fitted linear trend (r = {r:.3f}).",
        "scatter",
    )


def group_means_chart(df: pd.DataFrame, dependent: str, grouping: str, research_id: int) -> dict[str, Any] | None:
    frame = df[[dependent, grouping]].copy()
    frame[dependent] = pd.to_numeric(frame[dependent], errors="coerce")
    frame[grouping] = frame[grouping].astype(str)
    frame = frame.dropna()
    if frame.empty or frame[grouping].nunique() > 12:
        return None
    grouped = frame.groupby(grouping)[dependent]
    means = grouped.mean().sort_values(ascending=False)
    errors = grouped.std().reindex(means.index).fillna(0)
    fig, ax = plt.subplots(figsize=(7.0, 3.9))
    positions = np.arange(len(means))
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(means))]
    ax.bar(positions, means.values, color=colors, alpha=0.85, width=0.62)
    ax.errorbar(positions, means.values, yerr=errors.values, fmt="none", ecolor="#33353f", capsize=3, linewidth=1)
    ax.set_xticks(positions)
    ax.set_xticklabels([str(label) for label in means.index], rotation=25 if len(means) > 4 else 0, ha="right" if len(means) > 4 else "center", fontsize=8)
    ax.set_title(f"Mean {dependent} by {grouping}")
    ax.set_ylabel(f"Mean {dependent}")
    ax.set_xlabel(grouping)
    return _save(
        fig,
        research_id,
        "group-means",
        f"Mean {dependent} by {grouping}",
        f"Bar chart of mean {dependent} per {grouping} level with one standard deviation error bars.",
        "bar",
    )


def build_charts(
    df: pd.DataFrame | None,
    profile: dict[str, Any] | None,
    experiment: dict[str, Any] | None,
    research_id: int,
) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    charts: list[dict[str, Any]] = []
    profile = profile or {}
    experiment = experiment or {}
    numeric = (profile.get("columns") or {}).get("numeric", [])

    dependent = experiment.get("dependent_variable")
    try:
        if dependent and dependent in df.columns:
            chart = distribution_chart(df, dependent, research_id)
            if chart:
                charts.append(chart)
        correlation = profile.get("correlation") or {}
        if correlation.get("labels") and correlation.get("matrix"):
            chart = correlation_heatmap(correlation["labels"], correlation["matrix"], research_id)
            if chart:
                charts.append(chart)
        pairs = correlation.get("top_pairs") or []
        regression = experiment.get("regression")
        regression_target = None
        if pairs and dependent:
            for pair in pairs:
                if dependent in (pair["x"], pair["y"]):
                    other = pair["x"] if pair["y"] == dependent else pair["y"]
                    regression_target = (other, dependent)
                    break
            if regression_target is None:
                pair = pairs[0]
                regression_target = (pair["x"], pair["y"])
            chart = scatter_with_fit(df, regression_target[0], regression_target[1], regression, research_id)
            if chart:
                charts.append(chart)
        # Group comparison chart when a categorical predictor was used
        if dependent and experiment.get("independent_variables"):
            categorical = (profile.get("columns") or {}).get("categorical", [])
            for predictor in experiment["independent_variables"]:
                if predictor in categorical:
                    chart = group_means_chart(df, dependent, predictor, research_id)
                    if chart:
                        charts.append(chart)
                    break
    except Exception as exc:  # noqa: BLE001 - charts must never break a research run
        logger.warning("Chart generation issue: %s", exc)
    return charts
