"""Lectura y validación del CSV de retornos."""

import csv
import io

import numpy as np
import pandas as pd

MIN_OBSERVATIONS = 60  # con 95% de confianza son apenas 3 días de cola
MAX_CELLS = 130_000  # días x activos: 100 activos por 5 años tardan unos 3 s


class InvalidInputError(ValueError):
    """El usuario mandó algo que no se puede optimizar."""


def parse_returns(content: bytes) -> pd.DataFrame:
    """Devuelve una matriz días x activos sin datos faltantes.

    Formato esperado: primera columna la fecha, header con los tickers, y
    retornos diarios en decimales (0.01 = 1%).
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidInputError("El archivo debe ser un CSV en UTF-8.") from exc

    header = next(csv.reader(io.StringIO(text)), [])
    tickers = [name.strip() for name in header[1:]]
    if not tickers:
        raise InvalidInputError("El CSV necesita una columna de fecha y al menos un ticker.")
    if "" in tickers:
        raise InvalidInputError("Hay columnas sin ticker en el header.")
    # pandas renombra los duplicados en silencio (A, A.1), por eso se revisan antes.
    duplicated = sorted({t for t in tickers if tickers.count(t) > 1})
    if duplicated:
        raise InvalidInputError(f"Tickers repetidos: {', '.join(duplicated)}.")

    try:
        frame = pd.read_csv(io.StringIO(text), index_col=0)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise InvalidInputError("No se pudo leer el CSV.") from exc
    if frame.shape[1] != len(tickers):
        raise InvalidInputError("Las filas no tienen la misma cantidad de columnas que el header.")
    if frame.size > MAX_CELLS:
        raise InvalidInputError(f"El archivo supera el máximo de {MAX_CELLS:,} retornos.")
    frame.columns = tickers

    dates = pd.to_datetime(pd.Series(frame.index), errors="coerce", format="ISO8601")
    if dates.isna().any():
        raise InvalidInputError("La primera columna debe tener fechas YYYY-MM-DD.")
    if dates.duplicated().any():
        raise InvalidInputError("Hay fechas repetidas.")

    try:
        frame = frame.astype(float)
    except (ValueError, TypeError) as exc:
        raise InvalidInputError("Hay retornos que no son numéricos.") from exc

    # La primera fila suele venir vacía: no hay precio anterior con que calcular.
    frame = frame.dropna(how="all")
    # No se rellenan huecos: un cero inventado baja artificialmente el riesgo.
    missing = frame.columns[frame.isna().any()].tolist()
    if missing:
        raise InvalidInputError(f"Faltan retornos en: {', '.join(missing)}.")
    if len(frame) < MIN_OBSERVATIONS:
        raise InvalidInputError(
            f"Se necesitan al menos {MIN_OBSERVATIONS} días de retornos; llegaron {len(frame)}."
        )
    if not np.isfinite(frame.to_numpy()).all():
        raise InvalidInputError("Hay retornos infinitos.")
    if (frame.to_numpy() < -1).any():
        raise InvalidInputError(
            "Hay retornos menores a -100%. Deben venir en decimales (0.01 = 1%)."
        )
    return frame
