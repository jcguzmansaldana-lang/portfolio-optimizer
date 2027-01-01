from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app

CSV = (Path(__file__).parents[1] / "data" / "returns.csv").read_bytes()
client = TestClient(app)


def post(content=CSV, **form):
    data = {"risk_level": "1.0", "max_weight": "0.15"} | form
    return client.post("/optimize-portfolio", files={"file": ("returns.csv", content)}, data=data)


def test_example_from_the_brief():
    response = post()
    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["optimal_portfolio"]
    assert len(body["optimal_portfolio"]) == 12
    assert sum(body["optimal_portfolio"].values()) == pytest.approx(1)


def test_metrics_are_opt_in():
    metrics = post(include_metrics="true").json()["metrics"]
    assert metrics["cvar_vs_equal_weight"] <= 1.0001


@pytest.mark.parametrize(
    "form",
    [
        {"risk_level": "0"},
        {"risk_level": "nan"},
        {"risk_level": "inf"},
        {"max_weight": "1.5"},
        {"max_weight": "0.05"},  # 12 activos x 5% no llega a 100%
        {"risk_level": "0.01"},
        {"risk_metric": "sharpe"},
    ],
)
def test_bad_parameters(form):
    assert post(**form).status_code == 422


def rows(line, n=70):
    return "".join(f"{d.date()},{line}\n" for d in pd.bdate_range("2024", periods=n))


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "ticker"),
        ("date,A,A\n" + rows("0.01,0.02"), "repetidos"),
        ("date,A,B\n" + rows("0.01,hola"), "numéricos"),
        ("date,A,B\n" + rows("0.01,"), "Faltan"),
        ("date,A,B\n" + rows("0.01,0.02", 10), "al menos 60"),
        ("date,A,B\n" + rows("-3.5,0.02"), "decimales"),
        ("date,A,B\n" + rows("inf,0.02"), "infinitos"),
        ("date,A,B\n" + rows("0.01,0.02").replace("2024-01-02", "2024-01-01"), "fechas repetidas"),
        ("date,A,B\n" + rows("0.01,0.02").replace("2024-01-02", "ayer"), "fechas"),
        ("date,A,B\n" + rows("0.01,0.02,0.03"), "columnas"),
        (b"\xff\xfe\x00\x01", "UTF-8"),
    ],
)
def test_bad_files(content, message):
    response = post(content if isinstance(content, bytes) else content.encode())
    assert response.status_code == 422
    assert message in response.json()["detail"]
