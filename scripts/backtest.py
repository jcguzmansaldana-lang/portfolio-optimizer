"""Walk-forward: optimiza con los últimos 252 días, mantiene 21 y repite.

Uso: python -m scripts.backtest
Simplificaciones: sin costos de transacción; pesos fijos dentro de cada ventana.
"""

from pathlib import Path

import numpy as np

from app.data import parse_returns
from app.optimizer import historical_cvar, optimize

LOOKBACK, HOLD = 252, 21


def main() -> None:
    returns = parse_returns(Path("data/returns.csv").read_bytes())
    matrix = returns.to_numpy()
    equal = np.full(matrix.shape[1], 1 / matrix.shape[1])
    strategies = {
        "Equiponderado": lambda window: equal,
        "CVaR sin castigo (k=0)": lambda window: solve(window, 0.0),
        "CVaR con castigo (k=1)": lambda window: solve(window, 1.0),
    }
    print(
        "| Estrategia | Retorno anual | Volatilidad | CVaR 95% diario | Rotación por rebalanceo |"
    )
    print("|---|---|---|---|---|")
    for name, strategy in strategies.items():
        daily, turnover, previous = [], [], None
        for start in range(LOOKBACK, len(matrix), HOLD):
            weights = strategy(returns.iloc[start - LOOKBACK : start])
            daily.append(matrix[start : start + HOLD] @ weights)
            if previous is not None:
                turnover.append(np.abs(weights - previous).sum() / 2)
            previous = weights
        out = np.concatenate(daily)
        print(
            f"| {name} | {out.mean() * 252:.1%} | {out.std(ddof=1) * 252**0.5:.1%} "
            f"| {historical_cvar(out):.2%} | {np.mean(turnover):.1%} |"
        )
    print(f"\n{len(out)} días fuera de muestra, risk_level=1.0, max_weight=0.15")


def solve(window, penalty: float) -> np.ndarray:
    return np.array(list(optimize(window, 1.0, 0.15, penalty=penalty).weights.values()))


if __name__ == "__main__":
    main()
