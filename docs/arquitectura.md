# Pregunta 2: arquitectura para producción

La idea central: **separar la API del cálculo**. Recibir una solicitud toma milisegundos; optimizar toma desde milisegundos hasta minutos y usa toda la CPU. Juntos, unos pocos universos grandes dejan sin servicio a todos los clientes.

```mermaid
flowchart LR
    C[Cliente o frontend React] --> LB[Load Balancer + Cloud Armor]
    LB --> API[API FastAPI<br/>Cloud Run]
    API -->|caso chico: responde directo| C
    API -->|caso grande| Q[Cloud Tasks]
    Q --> W[Worker de optimización<br/>Cloud Run]
    API --> DB[(PostgreSQL)]
    W --> DB
    API --> S[(Cloud Storage<br/>archivos de entrada)]
    W --> S
    API -.-> M[Logs, métricas y alertas]
    W -.-> M
```

## Flujo

1. **Caso chico:** la API optimiza y responde en la misma llamada, igual que hoy.
2. **Caso grande:** guarda el archivo, crea un trabajo y responde `202` con un `job_id`. El worker resuelve y el cliente consulta `GET /jobs/{id}` o recibe un webhook.
3. **Solicitud repetida:** el resultado se identifica con un hash de archivo, parámetros y versión del modelo. Si ya existe, se devuelve sin recalcular. Esto también hace seguros los reintentos de la cola.

## Componentes y por qué

| Componente | Elección | Razón |
|---|---|---|
| API y worker | Docker en Cloud Run | Escala según demanda y baja a cero. Misma imagen, dos servicios que escalan por separado |
| Cola | Cloud Tasks | Reintentos y control de velocidad por cola, sin administrar infraestructura |
| Resultados | PostgreSQL | Datos relacionales y auditables: quién pidió qué, con qué modelo y qué se entregó |
| Archivos | Cloud Storage | Barato, con borrado automático por antigüedad |
| Acceso | Autenticación por cliente, límites de uso, Cloud Armor | La demo es pública; con clientes no puede serlo |
| Frontend | React | Subir archivo, mover el nivel de riesgo y comparar con el portafolio actual |
| Infraestructura | Terraform | Ambientes reproducibles y cambios revisables |

**Por qué no Kubernetes:** son dos servicios sin estado. Kubernetes agrega trabajo de operación que aún no se justifica. Lo reconsideraría con muchos servicios, cargas largas y constantes o si el equipo ya opera un clúster. Como todo está en Docker, el cambio es acotado.

## CI/CD

- **Pull request:** lint, tests y build de la imagen. Ya está en `.github/workflows/ci.yml`.
- **Merge a main:** publica la imagen, despliega a staging y corre el ejemplo del enunciado como prueba.
- **Producción:** 10% del tráfico a la versión nueva; se completa si errores y latencia se mantienen, o se vuelve atrás.
- GitHub se autentica con Workload Identity Federation, sin llaves guardadas.
- **Cambios de modelo:** además de los tests, se comparan los pesos nuevos con los anteriores sobre universos fijos. Un cambio de librería puede mover portafolios sin romper ningún test.

## Monitoreo

| Qué miro | Por qué |
|---|---|
| Latencia p95, errores 5xx, largo de la cola | Salud del servicio |
| Porcentaje de solicitudes infactibles | Si sube, los clientes no entienden `risk_level` o cambiaron los datos |
| Tiempo y estado del solver | Detecta universos problemáticos antes de que fallen |
| Rotación entre portafolios consecutivos | Un salto suele ser un dato malo, no una oportunidad |

## Lo que es propio de manejar plata

- **Datos:** en producción los retornos vendrían de una fuente interna validada, como retornos totales, y no de un CSV del cliente.
- **Trazabilidad:** cada resultado guarda los datos de entrada, los parámetros y la versión del modelo, para reproducirlo después.
- **Control humano:** el servicio propone; una persona aprueba antes de operar. Con límites duros fuera del optimizador, para que un error del modelo no llegue a una orden.

## Orden en que lo haría

1. **Hoy:** un servicio en Cloud Run, con tests y CI.
2. **Primeros clientes:** autenticación, PostgreSQL, alertas, staging y despliegue gradual.
3. **Cuando los universos grandes lo pidan:** cola, worker y caché.

No partiría por el paso 3: primero mediría si los clientes mandan casos que lo justifiquen.
