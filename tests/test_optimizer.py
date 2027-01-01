from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.data import InvalidInputError, parse_returns
from app.optimizer import RiskMetric, historical_cvar, optimize

CSV = Path(__file__).parents[1] / "data" / "returns.csv"


@pytest.fixture(scope="module")
def returns() -> pd.DataFrame:
    return parse_returns(CSV.read_bytes())


def test_cvar_by_hand():
    # 40 días: la cola de 5% son los 2 peores, -10% y -6%.
    sample = np.array([-0.10, -0.06] + [0.01] * 38)
    assert historical_cvar(sample) == pytest.approx(0.08)


@pytest.mark.parametrize("risk_level", [0.7, 1.0, 1.5])
@pytest.mark.parametrize("max_weight", [0.15, 0.4, 1.0])
def test_respects_every_constraint(returns, risk_level, max_weight):
    result = optimize(returns, risk_level, max_weight)
    weights = np.array(list(result.weights.values()))
    assert weights.sum() == pytest.approx(1, abs=1e-9)
    assert weights.min() >= 0
    assert weights.max() <= max_weight
    assert result.daily_cvar <= result.daily_cvar_limit * (1 + 1e-4)


def test_beats_random_feasible_portfolios(returns):
    """Revisión independiente del solver: nadie factible debería ganarle."""
    matrix = returns.to_numpy()

    def score(w):
        daily = matrix @ w
        return daily.mean() - daily.std(ddof=1) / np.sqrt(len(daily))

    result = optimize(returns, 1.0, 0.4)
    best = score(np.array(list(result.weights.values())))
    candidates = np.random.default_rng(0).dirichlet(np.ones(matrix.shape[1]) * 0.5, 5000)
    feasible = [
        w
        for w in candidates
        if w.max() <= 0.4 and historical_cvar(matrix @ w) <= result.daily_cvar_limit
    ]
    assert len(feasible) > 100
    assert best >= max(score(w) for w in feasible)


def test_equal_weight_is_always_feasible_at_one(returns):
    result = optimize(returns, 1.0, 1 / returns.shape[1])
    assert list(result.weights.values()) == pytest.approx([1 / 12] * 12, abs=1e-5)


def test_absolute_and_relative_cvar_agree(returns):
    relative = optimize(returns, 1.0, 0.15)
    absolute = optimize(returns, relative.daily_cvar_limit, 0.15, RiskMetric.CVAR)
    assert absolute.weights == pytest.approx(relative.weights, abs=1e-3)


def test_infeasible_risk_reports_the_minimum(returns):
    with pytest.raises(InvalidInputError, match="mínimo alcanzable"):
        optimize(returns, 0.01, 0.15)


def test_more_assets_than_days():
    noise = np.random.default_rng(1).normal(0.0005, 0.01, (80, 150))
    result = optimize(pd.DataFrame(noise, columns=[f"A{i}" for i in range(150)]), 1.0, 0.1)
    assert sum(result.weights.values()) == pytest.approx(1)
