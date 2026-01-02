# Pipeline de Extracción GA4 Realtime a BigQuery

Este proyecto documenta la arquitectura e implementación de un pipeline de datos Serverless en Google Cloud Platform (GCP) para extraer métricas en tiempo real (productos añadidos al carrito y mas vistas) desde Google Analytics 4 (GA4) y almacenarlas en BigQuery para análisis histórico y visualización en Power BI.

## Arquitectura

La solución está diseñada para ser **Serverless**, escalable y eficiente en costos. Se ejecuta cada **15 minutos** para capturar la actividad reciente y consolidarla en BigQuery.

![Arquitectura del Pipeline GA4 a BigQuery](img/arquitectura_04.png)

### Componentes

1.  **Cloud Scheduler**: Cron job gestionado que dispara un evento HTTP cada 15 minutos.
2.  **Cloud Functions (Gen 2 - Python)**:
    *   Recibe el disparo del Scheduler.
    *   Se autentica usando una Service Account.
    *   Consulta la API `runRealtimeReport` de GA4.
    *   Procesa y limpia los datos.
    *   Inserta los registros en BigQuery.
3.  **BigQuery**:
    *   Almacén de datos (Data Warehouse).
    *   Usa **Particionamiento por Fecha** (`Day Partitioning`) en la columna de fecha de inserción.
    *   Esto permite que los datos históricos (2024 en adelante) se mantengan estáticos y optimizados, mientras que solo la partición del día actual ("hoy") recibe nuevas inserciones cada 15 minutos.

---

## ¿Por qué BigQuery y no Cloud SQL?

Para este caso de uso analítico, **BigQuery es superior**:

*   **Modelo de Datos**: GA4 genera eventos, no transacciones. BigQuery es columnar y está diseñado para agregar millones de filas en milisegundos (ej. `SUM(vistas) GROUP BY producto`). Cloud SQL (PostgreSQL/MySQL) es para sistemas transaccionales (OLTP).
*   **Gestión del Historial**: BigQuery maneja nativamente particiones. Puedes tener 2 años de historia y consultar solo "hoy" sin costo extra ni pérdida de rendimiento.
*   **Inserción**: BigQuery soporta inserción por streaming o cargas batch masivas sin bloquear la base de datos, ideal para logs de analítica.
*   **Costo**: El almacenamiento en BigQuery es muy barato y el cómputo es bajo demanda (solo pagas por consulta).

---

## Guía de Implementación

### 1. Requisitos Previos

*   Proyecto en Google Cloud Platform.
*   API de **Google Analytics Data API** habilitada.
*   Service Account con permisos:
    *   `BigQuery Data Editor`
    *   `Cloud Functions Invoker`
*   Acceso a la propiedad de GA4 (ID de propiedad) y email de la Service Account añadido como usuario en GA4.

### 2. Configuración de BigQuery

Ejecuta este SQL en la consola de BigQuery para crear la tabla particionada:

```sql
CREATE TABLE `tu_proyecto.tu_dataset.ga4_realtime_products`
(
    event_timestamp TIMESTAMP,
    item_id STRING,
    date STRING,
    items_viewed INT64,
    items_added_to_cart INT64,
    ingestion_date DATE
)
PARTITION BY ingestion_date
OPTIONS(
  description="Almacena métricas de productos GA4 cada 15 mins"
);
```

### 3. Código de la Cloud Function (Python)

Archivo `main.py`:

```python
import os
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import RunRealtimeReportRequest
from google.cloud import bigquery
import datetime

# Configuración
PROPERTY_ID = os.environ.get('GA4_PROPERTY_ID')
TABLE_ID = os.environ.get('BIGQUERY_TABLE_ID')

def extract_ga4_realtime(request):
    # 1. Cliente GA4
    client_ga4 = BetaAnalyticsDataClient()

    # 2. Consulta Realtime
    request_ga4 = RunRealtimeReportRequest(
        property=f"properties/{PROPERTY_ID}",
        dimensions=[
            {"name": "itemId"},
            {"name": "date"}
        ],
        metrics=[
            {"name": "itemsViewed"},
            {"name": "itemsAddedToCart"}
        ]
    )
    response = client_ga4.run_realtime_report(request_ga4)

    # 3. Procesar datos para BigQuery
    rows_to_insert = []
    current_time = datetime.datetime.utcnow()
    today = current_time.date()

    for row in response.rows:
        rows_to_insert.append({
            "event_timestamp": current_time.isoformat(),
            "item_id": row.dimension_values[0].value,      # itemId
            "date": row.dimension_values[1].value,         # date
            "items_viewed": int(row.metric_values[0].value), # itemsViewed
            "items_added_to_cart": int(row.metric_values[1].value), # itemsAddedToCart
            "ingestion_date": today.isoformat()
        })

    # 4. Insertar en BigQuery
    if rows_to_insert:
        client_bq = bigquery.Client()
        errors = client_bq.insert_rows_json(TABLE_ID, rows_to_insert)
        if errors:
            return f"Errores insertando: {errors}", 500
        return f"Insertadas {len(rows_to_insert)} filas.", 200
    
    return "No hay datos realtime.", 200
```

Archivo `requirements.txt`:
```text
google-analytics-data
google-cloud-bigquery
```

### 4. Configuración de Cloud Scheduler

*   **Nombre**: `trigger-ga4-extraction`
*   **Frecuencia (Cron)**: `*/15 * * * *` (Cada 15 minutos)
*   **Target**: HTTP
*   **URL**: La URL de tu Cloud Function.
*   **Auth**: OIDC Token (selecciona la Service Account creada).

---

## Estimación de Costos

Para un volumen moderado:

*   **Cloud Scheduler**: $0.10 / mes (3 jobs gratis).
*   **Cloud Functions**: Probablemente dentro de la capa gratuita (2M invocaciones/mes).
*   **BigQuery**:
    *   Almacenamiento: $0.02 por GB/mes (10GB gratis).
    *   Inserción (Streaming): $0.01 por 200MB.
    
**Costo Total Estimado**: < $1 USD/mes para cargas de trabajo típicas.
