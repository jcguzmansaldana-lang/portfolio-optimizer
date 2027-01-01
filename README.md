# Portfolio Optimizer

API que recibe retornos diarios y devuelve el portafolio con mejor retorno esperado, ajustado por su incertidumbre, sin pasar un tope de riesgo de cola (CVaR).

- **Servicio:** <https://portfolio-optimizer-86765777124.southamerica-west1.run.app> ([documentación interactiva](https://portfolio-optimizer-86765777124.southamerica-west1.run.app/docs))
- **Pregunta 2, arquitectura para producción:** [docs/arquitectura.md](docs/arquitectura.md)

## Probarlo

```bash
curl -X POST https://portfolio-optimizer-86765777124.southamerica-west1.run.app/optimize-portfolio \
  -F "file=@data/returns.csv" \
  -F "risk_level=1.0" \
  -F "max_weight=0.15"
```

| Parámetro | Qué es |
|---|---|
| `file` | CSV con la fecha en la primera columna y los tickers en el header. Retornos en decimales |
| `risk_level` | Tope de riesgo. Con la métrica por defecto, `1.0` = tan riesgoso como repartir en partes iguales |
| `max_weight` | Peso máximo por activo, entre 0 y 1 |
| `risk_metric` (opcional) | `relative_cvar` (por defecto) o `cvar`, el CVaR diario en decimales (`0.02` = 2%) |
| `include_metrics` (opcional) | `true` agrega CVaR, volatilidad y retorno histórico a la respuesta |

## Qué método usé

```math
\begin{aligned}
\max_{w} \quad & \mu^\top w - k \, \widehat{\mathrm{se}}(w) \\
\text{s.a.} \quad & \mathrm{CVaR}_{0.95}(w) \le \text{límite} \\
& \sum_i w_i = 1, \quad 0 \le w_i \le w_{\max}
\end{aligned}
```

**Riesgo: CVaR 95% histórico.** Es la pérdida promedio en el 5% de los peores días. Lo preferí a la volatilidad porque no castiga las subidas, y al VaR porque considera qué tan malas son las pérdidas más allá del umbral. Además se optimiza como problema convexo (Rockafellar y Uryasev, 2000), así que el óptimo encontrado es global.

**Objetivo: retorno menos un error estándar.** Dos años de datos estiman muy mal el retorno esperado: en la muestra, SOXX rindió 28% anual con un error estándar cercano a 26 puntos. Maximizar el promedio a secas premia al activo que tuvo suerte. Restar el error estándar del portafolio (`k = 1`) pide que el retorno se destaque de su propio ruido.

Evalué encoger todos los retornos hacia un promedio común, como en Bayes-Stein. Con inversión al 100% y sin castigo (`k = 0`) eso no cambia la solución: solo escala el objetivo y le suma una constante. Con castigo, equivale a usar un `k` más alto, así que no agrega nada que `k` no controle ya.

**Qué significa `risk_level`.** El enunciado deja libre la métrica y usa `risk_level=1.0` en el ejemplo. Lo definí como múltiplo del CVaR del portafolio equiponderado:

- `1.0` es factible siempre que `max_weight` permita equiponderar, y es una restricción activa en el ejemplo.
- Se interpreta igual con cualquier universo de activos.
- Leerlo como CVaR diario en porcentaje haría infactible el ejemplo: con `max_weight=0.15` el mínimo alcanzable es 1,26%.

Si ningún portafolio cumple, la API responde `422` e informa el mínimo alcanzable. Si entrega un portafolio, cumple el límite pedido, salvo una tolerancia numérica de 0,01% del límite por el solver y el redondeo de los pesos.

## Lo que encontré en los datos

**Los retornos no incluyen dividendos.** Lo noté por BIL: un ETF de T-Bills no puede rendir 0% anual con las tasas de 2023 a 2025. Cae cerca de 0,4% en 24 días que siguen su calendario ex-dividendo; sin esas caídas rinde 4,8% anual.

Importa para la decisión: si corrijo solo BIL, FTEC sube de 9% a 15% y XLY baja de 12% a 5%. No modifiqué los datos porque la API debe respetar el archivo que recibe. En producción usaría retornos totales para todos los activos.

## ¿Funciona fuera de muestra?

Optimizando con 252 días, manteniendo 21 y repitiendo (`python -m scripts.backtest`):

| Estrategia | Retorno anual | Volatilidad | CVaR 95% diario | Rotación por rebalanceo |
|---|---|---|---|---|
| Equiponderado | 13,4% | 18,0% | 2,59% | 0,0% |
| CVaR sin castigo (k=0) | 17,5% | 19,1% | 2,73% | 7,2% |
| CVaR con castigo (k=1) | 13,2% | 16,2% | 2,44% | 11,1% |

El castigo bajó el riesgo, pero también el retorno: por unidad de volatilidad, `k=0` salió mejor en este período. Son solo 249 días, sin costos de transacción, y la diferencia está dentro del ruido. Fijé `k=1` antes de ver este resultado y no lo ajusté después, para no sobreajustar al backtest.

## ¿Qué tan confiables son los pesos?

La historia es una sola trayectoria de las muchas que pudieron ocurrir. La remuestreé 400 veces en bloques de 21 días y optimicé cada versión (`python -m scripts.robustness`, unos 10 segundos):

| | Sin castigo (k=0) | Con castigo (k=1) |
|---|---|---|
| Parte de la cartera que cambia, en promedio | 21% | 23% |
| Veces que supera el tope de CVaR en la historia original | 64% | 46% |

- El castigo ayuda a respetar el riesgo, pero no hace más estables los pesos.
- Con k=1, VUG e IAUM aparecen en al menos 95% de los casos; FTEC y XLY, en menos de 60%. Sus pesos exactos dicen poco.
- El remuestreo mezcla los mismos dos años: no agrega crisis que no ocurrieron.

Es el problema que Fintual aborda con escenarios sintéticos condicionados al entorno económico ([Peña et al., 2024](https://arxiv.org/abs/2302.02269)), y sería mi siguiente paso con una historia más larga.

## Limitaciones

- Supone que el futuro se parece a la muestra. El CVaR se apoya en unos 25 días de cola.
- Solo posiciones largas, 100% invertido, sin costos ni impuestos.
- Máximo 130.000 retornos por archivo (unos 100 activos por 5 años) y mínimo 60 días.
- Si falta un retorno, rechaza el archivo. Rellenar con ceros bajaría artificialmente el riesgo.

## Desarrollo

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload
```

Desplegar en Cloud Run: `./scripts/deploy.sh <GCP_PROJECT_ID>`

```
app/data.py        lectura y validación del CSV
app/optimizer.py   modelo de optimización
app/main.py        API
```

Desarrollado con apoyo de Claude.
