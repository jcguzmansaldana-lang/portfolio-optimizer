"""Qué tan confiables son los pesos: remuestreo de la historia y efecto de los dividendos.

Uso: python -m scripts.robustness
El remuestreo une bloques de 21 días para conservar parte de la dependencia entre días.
No crea crisis que no estén en la muestra.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from app.data import parse_returns
from app.optimizer import historical_cvar, optimize

SAMPLES, BLOCK = 400, 21
BIL = "BIL US Equity"
EX_DIVIDEND_DROP = -0.002  # BIL casi no se mueve: una caída mayor es el descuento del dividendo


def main() -> None:
    returns = parse_returns(Path("data/returns.csv").read_bytes())
    resample(returns)
    dividends(returns)


def resample(returns: pd.DataFrame) -> None:
    days = len(returns)
    histories = [returns.iloc[block_sample(days, seed)] for seed in range(SAMPLES)]
    limit = historical_cvar(returns.mean(axis=1).to_numpy())
    presence = {}
    for penalty in (0.0, 1.0):
        base = solve(returns, penalty)
        weights = np.array([solve(history, penalty) for history in histories])
        changed = np.abs(weights - base).sum(axis=1).mean() / 2
        cvars = np.array([historical_cvar(returns.to_numpy() @ w) for w in weights])
        above = (cvars > limit * 1.0001).mean()
        print(f"k={penalty:.0f}: cambia {changed:.0%} de la cartera; supera el tope {above:.0%}")
        presence[f"k={penalty:.0f}"] = (weights > 0.01).mean(axis=0)
    print("\nFrecuencia con que cada activo pesa más de 1%:")
    print(pd.DataFrame(presence, index=returns.columns).map("{:.0%}".format), "\n")


def dividends(returns: pd.DataFrame) -> None:
    drops = returns[BIL] < EX_DIVIDEND_DROP
    normal = returns.loc[~drops, BIL].mean()
    adjusted = returns.assign(**{BIL: returns[BIL].where(~drops, normal)})
    print(f"BIL: {drops.sum()} caídas; sin ellas rinde {normal * 252:.1%} anual")
    table = {"original": solve(returns, 1.0), "BIL corregido": solve(adjusted, 1.0)}
    print(pd.DataFrame(table, index=returns.columns).map("{:.1%}".format))


def block_sample(days: int, seed: int) -> np.ndarray:
    starts = np.random.default_rng(seed).integers(0, days, int(np.ceil(days / BLOCK)))
    return ((starts[:, None] + np.arange(BLOCK)) % days).ravel()[:days]


def solve(returns: pd.DataFrame, penalty: float) -> np.ndarray:
    return np.array(list(optimize(returns, 1.0, 0.15, penalty=penalty).weights.values()))


if __name__ == "__main__":
    main()
