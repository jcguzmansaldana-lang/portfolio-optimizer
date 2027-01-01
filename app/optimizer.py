"""Maximiza retorno esperado, castigado por su incertidumbre, con un tope de CVaR.

    max   mu'w - k * se(w)
    s.a.  CVaR_95(w) <= limite,  sum(w) = 1,  0 <= w <= max_weight

El CVaR usa la formulación lineal de Rockafellar y Uryasev (2000).
"""

from dataclasses import dataclass
from enum import StrEnum

import cvxpy as cp
import numpy as np
import pandas as pd

from app.data import InvalidInputError

CONFIDENCE = 0.95
UNCERTAINTY_PENALTY = 1.0  # k: errores estándar que se descuentan del retorno
TRADING_DAYS = 252
SOLVER_TIME_LIMIT = 20.0  # segundos
WEIGHT_DECIMALS = 6


class RiskMetric(StrEnum):
    RELATIVE_CVAR = "relative_cvar"  # múltiplo del CVaR del portafolio equiponderado
    CVAR = "cvar"  # CVaR diario en decimales: 0.02 = 2%


class SolverError(RuntimeError):
    """El solver no llegó a una solución confiable."""


@dataclass(frozen=True)
class Result:
    weights: dict[str, float]
    daily_cvar: float
    daily_cvar_limit: float
    relative_cvar: float | None
    annual_volatility: float
    annual_return: float
    annual_return_std_error: float


def historical_cvar(returns: np.ndarray, confidence: float = CONFIDENCE) -> float:
    """Pérdida promedio en el peor (1 - confidence) de los días."""
    losses = np.sort(-returns)[::-1]
    tail = (1 - confidence) * len(losses)
    whole = int(tail + 1e-9)
    total = losses[:whole].sum()
    if whole < len(losses):
        total += (tail - whole) * losses[whole]
    return float(total / tail)


def optimize(
    returns: pd.DataFrame,
    risk_level: float,
    max_weight: float,
    risk_metric: RiskMetric = RiskMetric.RELATIVE_CVAR,
    penalty: float = UNCERTAINTY_PENALTY,
) -> Result:
    matrix = returns.to_numpy()
    days, assets = matrix.shape
    if max_weight * assets < 1 - 1e-9:
        raise InvalidInputError(
            f"Con {assets} activos, max_weight debe ser al menos {1 / assets:.4f} "
            "para invertir el 100%."
        )

    benchmark_cvar = historical_cvar(matrix.mean(axis=1))
    if risk_metric is RiskMetric.RELATIVE_CVAR:
        if benchmark_cvar <= 0:
            raise InvalidInputError(
                "El portafolio equiponderado no tiene pérdidas de cola; usa risk_metric=cvar."
            )
        unit = benchmark_cvar
    else:
        unit = 1.0
    limit = risk_level * unit

    weights = cp.Variable(assets, nonneg=True)
    var = cp.Variable()
    excess = cp.Variable(days, nonneg=True)
    cvar = var + cp.sum(excess) / ((1 - CONFIDENCE) * days)
    constraints = [
        cp.sum(weights) == 1,
        weights <= max_weight,
        excess >= -matrix @ weights - var,
    ]

    mean = matrix.mean(axis=0)
    centered = (matrix - mean) / np.sqrt(days * (days - 1))
    std_error = cp.norm(centered @ weights, 2)
    objective = cp.Maximize(TRADING_DAYS * (mean @ weights - penalty * std_error))

    status = _solve(cp.Problem(objective, [*constraints, cvar <= limit]))
    if status == cp.INFEASIBLE:
        _solve(cp.Problem(cp.Minimize(100 * cvar), constraints))
        minimum = float(cvar.value) / unit
        raise InvalidInputError(
            f"Ningún portafolio cumple risk_level={risk_level:g} con max_weight={max_weight:g}. "
            f"El mínimo alcanzable es {minimum:.4f} (risk_metric={risk_metric.value})."
        )
    if status != cp.OPTIMAL:
        raise SolverError(f"El solver terminó con estado {status}.")

    final = _round_weights(weights.value, max_weight)
    daily = matrix @ final
    daily_cvar = historical_cvar(daily)
    return Result(
        weights=dict(zip(returns.columns, final.tolist(), strict=True)),
        daily_cvar=daily_cvar,
        daily_cvar_limit=limit,
        relative_cvar=daily_cvar / benchmark_cvar if benchmark_cvar > 0 else None,
        annual_volatility=float(daily.std(ddof=1) * np.sqrt(TRADING_DAYS)),
        annual_return=float(daily.mean() * TRADING_DAYS),
        annual_return_std_error=float(daily.std(ddof=1) / np.sqrt(days) * TRADING_DAYS),
    )


def _solve(problem: cp.Problem) -> str:
    try:
        problem.solve(solver=cp.CLARABEL, time_limit=SOLVER_TIME_LIMIT)
    except cp.error.SolverError as exc:
        raise SolverError("El solver falló.") from exc
    return problem.status


def _round_weights(raw: np.ndarray, max_weight: float) -> np.ndarray:
    """Redondea sin romper la suma de 1 ni el tope por activo."""
    weights = np.round(np.clip(raw, 0, max_weight), WEIGHT_DECIMALS)
    weights = np.minimum(weights, max_weight)
    gap = 1 - weights.sum()
    room = max_weight - weights if gap > 0 else weights
    for i in np.argsort(-room):
        step = np.sign(gap) * min(abs(gap), room[i])
        weights[i] += step
        gap -= step
        if abs(gap) < 1e-12:
            break
    return np.clip(np.round(weights, 12), 0, max_weight)
