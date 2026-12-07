"""Assumption-aware statistical experimentation with SciPy and Statsmodels."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.outliers_influence import variance_inflation_factor

ALPHA = 0.05


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if math.isnan(number) or math.isinf(number) else round(number, 6)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _p_text(p: float) -> str:
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.4f}"


def _effect_label(value: float) -> str:
    value = abs(value)
    if value >= 0.5:
        return "large"
    if value >= 0.3:
        return "medium"
    if value >= 0.1:
        return "small"
    return "negligible"


def _correlation_strength(r: float) -> str:
    value = abs(r)
    if value >= 0.7:
        return "strong"
    if value >= 0.4:
        return "moderate"
    if value >= 0.2:
        return "weak"
    return "negligible"


def fisher_ci(r: float, n: int, confidence: float = 0.95) -> list[float] | None:
    if n <= 3 or abs(r) >= 1:
        return None
    z = np.arctanh(r)
    se = 1 / math.sqrt(n - 3)
    zcrit = stats.norm.ppf(1 - (1 - confidence) / 2)
    return [round(float(np.tanh(z - zcrit * se)), 4), round(float(np.tanh(z + zcrit * se)), 4)]


def _numeric(df: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(df[column], errors="coerce")


def pearson_test(df: pd.DataFrame, x: str, y: str) -> dict[str, Any]:
    subset = pd.concat([_numeric(df, x), _numeric(df, y)], axis=1).dropna()
    n = len(subset)
    if n < 5:
        return {
            "method": "Pearson correlation",
            "status": "insufficient_data",
            "n": n,
            "interpretation": f"Only {n} complete observations; a correlation cannot be estimated reliably.",
        }
    r, p = stats.pearsonr(subset.iloc[:, 0], subset.iloc[:, 1])
    aberrant = None
    if n > 3 and abs(r) < 1:
        t_stat = r * math.sqrt((n - 2) / (1 - r**2))
        p = float(2 * stats.t.sf(abs(t_stat), df=n - 2))
    return {
        "method": "Pearson correlation",
        "status": "completed",
        "variables": [x, y],
        "n": n,
        "statistic_name": "r",
        "test_statistic": round(float(r), 4),
        "p_value": round(float(p), 6),
        "effect_size": {"name": "r", "value": round(float(r), 4), "magnitude": _correlation_strength(r)},
        "confidence_interval": fisher_ci(float(r), n),
        "significant": bool(p < ALPHA),
        "direction": "positive" if r > 0 else "negative",
        "assumptions": [
            {
                "name": "Bivariate normality",
                "passed": None,
                "detail": "Pearson assumes roughly linear, normally distributed pairs; inspect the scatter plot.",
            }
        ],
        "interpretation": (
            f"{'Positive' if r > 0 else 'Negative'} {_correlation_strength(r)} association between "
            f"{x} and {y} (r = {r:.3f}, {_p_text(p)}, n = {n}). Association does not establish causation."
        ),
        "aberrant": aberrant,
    }


def spearman_test(df: pd.DataFrame, x: str, y: str) -> dict[str, Any]:
    subset = pd.concat([_numeric(df, x), _numeric(df, y)], axis=1).dropna()
    n = len(subset)
    if n < 5:
        return {
            "method": "Spearman rank correlation",
            "status": "insufficient_data",
            "n": n,
            "interpretation": "Too few observations for a rank correlation.",
        }
    rho, p = stats.spearmanr(subset.iloc[:, 0], subset.iloc[:, 1])
    return {
        "method": "Spearman rank correlation",
        "status": "completed",
        "variables": [x, y],
        "n": n,
        "statistic_name": "rho",
        "test_statistic": round(float(rho), 4),
        "p_value": round(float(p), 6),
        "effect_size": {"name": "rho", "value": round(float(rho), 4), "magnitude": _correlation_strength(rho)},
        "confidence_interval": None,
        "significant": bool(p < ALPHA),
        "near_zero_variance": bool(subset.iloc[:, 0].nunique() <= 1 or subset.iloc[:, 1].nunique() <= 1),
        "assumptions": [
            {
                "name": "Monotonic relationship",
                "passed": None,
                "detail": "Spearman detects monotonic but not necessarily linear relations.",
            }
        ],
        "interpretation": (
            f"Spearman rho = {rho:.3f} ({_p_text(p)}, n = {n}); a "
            f"{_correlation_strength(rho)} monotonic association was observed."
        ),
    }


def regression(df: pd.DataFrame, dependent: str, independents: list[str]) -> dict[str, Any]:
    independents = [c for c in independents if c in df.columns and c != dependent]
    if not independents:
        return {"status": "not_applicable", "reason": "No numeric independent variables available."}
    frame = df[[dependent] + independents].apply(pd.to_numeric, errors="coerce").dropna()
    n = len(frame)
    if n <= len(independents) + 2:
        return {
            "status": "insufficient_data",
            "reason": f"n = {n} is too small for {len(independents)} predictor(s).",
        }
    y = frame[dependent].astype(float)
    X = sm.add_constant(frame[independents].astype(float), has_constant="add")
    model = sm.OLS(y, X).fit()

    conf = model.conf_int()
    coefficients = []
    for name in X.columns:
        if name == "const":
            continue
        coefficients.append(
            {
                "variable": name,
                "coefficient": round(float(model.params[name]), 4),
                "std_error": round(float(model.bse[name]), 4),
                "p_value": round(float(model.pvalues[name]), 6),
                "ci_low": round(float(conf.loc[name, 0]), 4),
                "ci_high": round(float(conf.loc[name, 1]), 4),
                "significant": bool(model.pvalues[name] < ALPHA),
            }
        )

    assumptions = []
    try:
        bp_stat, bp_p, _, _ = het_breuschpagan(model.resid, model.model.exog)
        assumptions.append(
            {
                "name": "Homoscedasticity (Breusch-Pagan)",
                "passed": bool(bp_p > ALPHA),
                "detail": f"LM = {bp_stat:.3f}, {_p_text(float(bp_p))}",
            }
        )
    except Exception:  # noqa: BLE001
        assumptions.append({"name": "Homoscedasticity (Breusch-Pagan)", "passed": None, "detail": "Not computable."})

    if 3 <= n <= 5000:
        try:
            shapiro = stats.shapiro(model.resid)
            assumptions.append(
                {
                    "name": "Residual normality (Shapiro-Wilk)",
                    "passed": bool(shapiro.pvalue > ALPHA),
                    "detail": f"W = {shapiro.statistic:.3f}, {_p_text(float(shapiro.pvalue))}",
                }
            )
        except Exception:  # noqa: BLE001
            pass
    else:
        assumptions.append(
            {
                "name": "Residual normality",
                "passed": None,
                "detail": "Sample size outside Shapiro-Wilk range; assume approximate normality.",
            }
        )

    if len(independents) > 1:
        try:
            vif = [variance_inflation_factor(model.model.exog, i) for i in range(1, len(X.columns))]
            max_vif = max(vif) if vif else None
            assumptions.append(
                {
                    "name": "Multicollinearity (VIF)",
                    "passed": bool(max_vif is not None and max_vif < 10),
                    "detail": f"Maximum VIF = {max_vif:.2f} (values above 10 indicate multicollinearity)."
                    if max_vif is not None
                    else "Not computable.",
                }
            )
        except Exception:  # noqa: BLE001
            pass

    return {
        "status": "completed",
        "method": "Ordinary least squares regression",
        "dependent_variable": dependent,
        "predictors": independents,
        "n": n,
        "r_squared": round(float(model.rsquared), 4),
        "adjusted_r_squared": round(float(model.rsquared_adj), 4),
        "f_statistic": round(float(model.fvalue), 4) if model.fvalue is not None else None,
        "f_p_value": round(float(model.f_pvalue), 6) if model.f_pvalue is not None else None,
        "coefficients": coefficients,
        "intercept": round(float(model.params["const"]), 4),
        "aic": round(float(model.aic), 2),
        "assumptions": assumptions,
        "equation": f"{dependent} = "
        + " + ".join(f"{c['coefficient']}*{c['variable']}" for c in coefficients)
        + f" + {round(float(model.params['const']), 4)}",
        "interpretation": (
            f"The model explains {model.rsquared * 100:.1f}% of variance in {dependent} "
            f"(F = {model.fvalue:.2f}, {_p_text(float(model.f_pvalue))}, n = {n})."
            if model.fvalue is not None and model.f_pvalue is not None
            else f"Model fitted on n = {n}."
        ),
        "model": model,  # stripped before serialisation
    }


def group_comparison(df: pd.DataFrame, dependent: str, grouping: str) -> dict[str, Any]:
    frame = df[[dependent, grouping]].copy()
    frame[dependent] = pd.to_numeric(frame[dependent], errors="coerce")
    frame[grouping] = frame[grouping].astype(str)
    frame = frame.dropna()
    groups = [(label, subset[dependent].astype(float)) for label, subset in frame.groupby(grouping)]
    groups = [(label, values) for label, values in groups if len(values) >= 2]
    if len(groups) < 2:
        return {"status": "insufficient_data", "reason": "Fewer than two usable groups."}

    n = int(sum(len(values) for _, values in groups))
    assumptions = []
    try:
        lev = stats.levene(*[values for _, values in groups])
        assumptions.append(
            {
                "name": "Homogeneity of variance (Levene)",
                "passed": bool(lev.pvalue > ALPHA),
                "detail": f"W = {lev.statistic:.3f}, {_p_text(float(lev.pvalue))}",
            }
        )
    except Exception:  # noqa: BLE001
        pass

    normality = []
    for label, values in groups:
        if 3 <= len(values) <= 5000:
            try:
                shapiro = stats.shapiro(values)
                normality.append(bool(shapiro.pvalue > ALPHA))
            except Exception:  # noqa: BLE001
                pass
    if normality:
        assumptions.append(
            {
                "name": "Within-group normality (Shapiro-Wilk)",
                "passed": all(normality),
                "detail": f"{sum(normality)}/{len(normality)} groups consistent with normality.",
            }
        )

    if len(groups) == 2:
        (label_a, values_a), (label_b, values_b) = groups
        result = stats.ttest_ind(values_a, values_b, equal_var=False)
        mean_a, mean_b = float(values_a.mean()), float(values_b.mean())
        pooled_sd = math.sqrt((values_a.var(ddof=1) + values_b.var(ddof=1)) / 2) or 1e-9
        d = (mean_a - mean_b) / pooled_sd
        se = math.sqrt(values_a.var(ddof=1) / len(values_a) + values_b.var(ddof=1) / len(values_b))
        dof = len(values_a) + len(values_b) - 2
        tcrit = stats.t.ppf(0.975, dof)
        diff = mean_a - mean_b
        return {
            "status": "completed",
            "method": "Welch independent-samples t-test",
            "dependent_variable": dependent,
            "grouping_variable": grouping,
            "groups": {
                label_a: {"n": len(values_a), "mean": round(mean_a, 4), "std": round(float(values_a.std()), 4)},
                label_b: {"n": len(values_b), "mean": round(mean_b, 4), "std": round(float(values_b.std()), 4)},
            },
            "n": n,
            "statistic_name": "t",
            "test_statistic": round(float(result.statistic), 4),
            "p_value": round(float(result.pvalue), 6),
            "effect_size": {"name": "Cohen's d", "value": round(float(d), 4), "magnitude": _effect_label(d)},
            "confidence_interval": [round(float(diff - tcrit * se), 4), round(float(diff + tcrit * se), 4)],
            "confidence_interval_meaning": f"95% CI for the mean difference ({label_a} - {label_b})",
            "significant": bool(result.pvalue < ALPHA),
            "assumptions": assumptions,
            "interpretation": (
                f"{label_a} (M = {mean_a:.3f}) vs {label_b} (M = {mean_b:.3f}): "
                f"t = {float(result.statistic):.3f}, {_p_text(float(result.pvalue))}, "
                f"Cohen's d = {d:.2f} ({_effect_label(d)}). "
                f"The difference is {'statistically significant' if result.pvalue < ALPHA else 'not statistically significant'} "
                "at alpha = 0.05."
            ),
        }

    samples = [values for _, values in groups]
    result = stats.f_oneway(*samples)
    grand_mean = float(np.concatenate([s.to_numpy() for s in samples]).mean())
    ss_between = sum(len(s) * (float(s.mean()) - grand_mean) ** 2 for s in samples)
    ss_total = sum(((s - grand_mean) ** 2).sum() for s in samples)
    eta_sq = float(ss_between / ss_total) if ss_total else 0.0
    return {
        "status": "completed",
        "method": "One-way ANOVA",
        "dependent_variable": dependent,
        "grouping_variable": grouping,
        "groups": {
            label: {"n": len(values), "mean": round(float(values.mean()), 4), "std": round(float(values.std()), 4)}
            for label, values in groups
        },
        "n": n,
        "statistic_name": "F",
        "test_statistic": round(float(result.statistic), 4),
        "p_value": round(float(result.pvalue), 6),
        "effect_size": {"name": "eta squared", "value": round(eta_sq, 4), "magnitude": _effect_label(math.sqrt(eta_sq))},
        "confidence_interval": None,
        "significant": bool(result.pvalue < ALPHA),
        "assumptions": assumptions,
        "interpretation": (
            f"One-way ANOVA across {len(groups)} groups: F = {float(result.statistic):.3f}, "
            f"{_p_text(float(result.pvalue))}, eta squared = {eta_sq:.3f}. "
            f"{'Significant' if result.pvalue < ALPHA else 'No significant'} differences in {dependent} between groups."
        ),
    }


def chi_square_test(df: pd.DataFrame, first: str, second: str) -> dict[str, Any]:
    frame = df[[first, second]].dropna().astype(str)
    if len(frame) < 10:
        return {"status": "insufficient_data", "reason": "Fewer than 10 complete rows."}
    table = pd.crosstab(frame[first], frame[second])
    if table.size < 4 or table.shape[0] < 2 or table.shape[1] < 2:
        return {"status": "insufficient_data", "reason": "Crosstab needs at least a 2x2 table."}
    chi2, p, dof, expected = stats.chi2_contingency(table)
    n = int(table.to_numpy().sum())
    v = math.sqrt((chi2 / n) / (min(table.shape) - 1)) if n else 0.0
    low_expected = int((expected < 5).sum())
    return {
        "status": "completed",
        "method": "Chi-square test of independence",
        "variables": [first, second],
        "n": n,
        "statistic_name": "chi2",
        "test_statistic": round(float(chi2), 4),
        "degrees_of_freedom": int(dof),
        "p_value": round(float(p), 6),
        "effect_size": {"name": "Cramer's V", "value": round(float(v), 4), "magnitude": _effect_label(v)},
        "confidence_interval": None,
        "significant": bool(p < ALPHA),
        "assumptions": [
            {
                "name": "Expected cell counts >= 5",
                "passed": low_expected == 0,
                "detail": f"{low_expected} cell(s) have expected counts below 5.",
            }
        ],
        "interpretation": (
            f"chi2 = {chi2:.3f} (df = {dof}, {_p_text(float(p))}); Cramer's V = {v:.3f}. "
            f"{'Evidence of' if p < ALPHA else 'No evidence of'} an association between {first} and {second}."
        ),
    }


def holm_adjust(p_values: list[tuple[str, float]]) -> list[dict[str, Any]]:
    """Holm-Bonferroni correction across the executed test family."""
    if not p_values:
        return []
    ordered = sorted(p_values, key=lambda item: item[1])
    m = len(ordered)
    adjusted = []
    running = 0.0
    for rank, (name, p) in enumerate(ordered):
        value = min(1.0, (m - rank) * p)
        running = max(running, value)
        adjusted.append({"test": name, "p_value": round(p, 6), "p_adjusted": round(running, 6)})
    return adjusted


def run_experiment(
    df: pd.DataFrame,
    dependent: str | None,
    independents: list[str],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select and execute statistical methods based on variable roles and data shape."""
    profile = profile or {}
    numeric_columns = (profile.get("columns") or {}).get("numeric", [])
    categorical_columns = (profile.get("columns") or {}).get("categorical", [])
    methodology: list[str] = []
    tests: list[dict[str, Any]] = []
    assumptions_notes: list[str] = []

    if not dependent or dependent not in df.columns:
        return {
            "status": "not_executed",
            "reason": "No testable dependent variable was identified from the hypothesis and dataset.",
            "tests": [],
            "regression": None,
            "conclusion": "inconclusive",
            "limitations": ["Experiment not executed: no valid outcome variable."],
            "charts": [],
        }

    dep_is_numeric = dependent in numeric_columns
    for predictor in independents:
        if predictor not in df.columns or predictor == dependent:
            continue
        if dep_is_numeric and predictor in numeric_columns:
            tests.append(pearson_test(df, predictor, dependent))
            tests.append(spearman_test(df, predictor, dependent))
            methodology.append("Pearson and Spearman correlation")
        elif dep_is_numeric and predictor in categorical_columns:
            tests.append(group_comparison(df, dependent, predictor))
            methodology.append("Group comparison (Welch t-test or one-way ANOVA)")
        elif predictor in categorical_columns and dependent in categorical_columns:
            tests.append(chi_square_test(df, predictor, dependent))
            methodology.append("Chi-square test of independence")

    tests = [t for t in tests if t.get("status") in {"completed", "insufficient_data"}]

    numeric_predictors = [p for p in independents if p in numeric_columns and p != dependent]
    regression_result = None
    if dep_is_numeric and numeric_predictors:
        regression_result = regression(df, dependent, numeric_predictors)
        methodology.append("Ordinary least squares regression with confidence intervals")

    usable = [t for t in tests if t.get("status") == "completed" and t.get("p_value") is not None]
    holm = holm_adjust([(t.get("method", "test"), float(t["p_value"])) for t in usable])
    for entry in holm:
        for test in usable:
            if test.get("method") == entry["test"]:
                test["p_adjusted_holm"] = entry["p_adjusted"]

    significant = [t for t in usable if t.get("significant")]
    if not usable:
        conclusion = "inconclusive"
    elif significant:
        conclusion = "association_supported"
    else:
        conclusion = "no_significant_association"

    limitations = [
        "Statistical association is not evidence of causation.",
        "Observational data cannot rule out unmeasured confounding.",
    ]
    if len(usable) > 1:
        limitations.append(
            f"{len(usable)} tests were executed; Holm-adjusted p-values are reported to control family-wise error."
        )
    for test in usable:
        for assumption in test.get("assumptions") or []:
            if assumption.get("passed") is False:
                assumptions_notes.append(f"{test.get('method')}: {assumption.get('name')} may be violated.")
    if assumptions_notes:
        limitations.extend(assumptions_notes)

    if profile and profile.get("record_count", 0) < 30:
        limitations.append(
            f"Sample size is {profile.get('record_count')}; statistical power is low and estimates are unstable."
        )

    return {
        "status": "completed" if usable else "inconclusive",
        "methodology": methodology,
        "method_selection": (
            "Methods were selected from variable roles: two numeric variables -> correlation and OLS; "
            "numeric outcome with categorical predictor -> group comparison; two categorical variables -> chi-square."
        ),
        "dependent_variable": dependent,
        "independent_variables": independents,
        "tests": usable,
        "insufficient_tests": [t for t in tests if t.get("status") == "insufficient_data"],
        "regression": _strip_model(regression_result),
        "multiple_comparisons": holm,
        "conclusion": conclusion,
        "limitations": limitations,
        "alpha": ALPHA,
    }


def _strip_model(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if not result:
        return None
    return {k: v for k, v in result.items() if k != "model"}
