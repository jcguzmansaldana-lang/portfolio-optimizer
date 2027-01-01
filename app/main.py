"""API REST de optimización de portafolios."""

import logging
import time
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse

from app.data import InvalidInputError, parse_returns
from app.optimizer import RiskMetric, SolverError, optimize

MAX_FILE_BYTES = 10 * 1024 * 1024

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("portfolio")

app = FastAPI(
    title="Portfolio Optimizer",
    version="1.0.0",
    description="Retorno esperado ajustado por incertidumbre, con tope de CVaR.",
)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Función sync a propósito: el solver usa CPU y bloquearía el event loop.
@app.post("/optimize-portfolio")
def optimize_portfolio(
    file: Annotated[
        UploadFile, File(description="CSV: fecha en la 1ra columna, tickers en header")
    ],
    risk_level: Annotated[
        float,
        Form(gt=0, allow_inf_nan=False, description="1.0 = tan riesgoso como equiponderar"),
    ],
    max_weight: Annotated[float, Form(gt=0, le=1, allow_inf_nan=False)],
    risk_metric: Annotated[RiskMetric, Form()] = RiskMetric.RELATIVE_CVAR,
    include_metrics: Annotated[bool, Form()] = False,
) -> dict:
    content = file.file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(413, "El archivo supera los 10 MB.")

    started = time.perf_counter()
    try:
        returns = parse_returns(content)
        result = optimize(returns, risk_level, max_weight, risk_metric)
    except InvalidInputError as exc:
        raise HTTPException(422, str(exc)) from exc
    except SolverError as exc:
        logger.exception("solver_error")
        raise HTTPException(503, "No se pudo resolver la optimización.") from exc

    logger.info(
        "optimized days=%d assets=%d seconds=%.3f",
        *returns.shape,
        time.perf_counter() - started,
    )
    response: dict = {"optimal_portfolio": result.weights}
    if include_metrics:
        response["metrics"] = {
            "daily_cvar_95": result.daily_cvar,
            "daily_cvar_95_limit": result.daily_cvar_limit,
            "cvar_vs_equal_weight": result.relative_cvar,
            "annual_volatility": result.annual_volatility,
            "annual_return": result.annual_return,
            "annual_return_std_error": result.annual_return_std_error,
        }
    return response
