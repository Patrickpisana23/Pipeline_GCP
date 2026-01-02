import os
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import RunRealtimeReportRequest
from google.cloud import bigquery
import datetime

PROPERTY_ID = os.environ.get('GA4_PROPERTY_ID')
TABLE_ID = os.environ.get('BIGQUERY_TABLE_ID')

def extract_ga4_realtime(request):

    try:
        client_ga4 = BetaAnalyticsDataClient()
    except Exception as e:
        return f"Error inicializando cliente GA4: {e}", 500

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

    try:
        response = client_ga4.run_realtime_report(request_ga4)
    except Exception as e:
        return f"Error consultando GA4: {e}", 500

    rows_to_insert = []
    current_time = datetime.datetime.utcnow()
    today = current_time.date()

    for row in response.rows:
        item_data = {
            "event_timestamp": current_time.isoformat(),
            "item_id": row.dimension_values[0].value,       
            "date": row.dimension_values[1].value,          
            "items_viewed": int(row.metric_values[0].value),
            "items_added_to_cart": int(row.metric_values[1].value),
            "ingestion_date": today.isoformat()
        }
        rows_to_insert.append(item_data)

    # Insertar a BigQuery
    if rows_to_insert:
        try:
            client_bq = bigquery.Client()
            errors = client_bq.insert_rows_json(TABLE_ID, rows_to_insert)
            
            if errors:
                error_msg = f"Errores insertando en BQ: {errors}"
                print(error_msg)
                return error_msg, 500
            
            success_msg = f"Éxito: Se insertaron {len(rows_to_insert)} filas."
            print(success_msg)
            return success_msg, 200
        except Exception as e:
            return f"Error cliente BigQuery: {e}", 500
    
    print("No se encontraron datos en GA4 Realtime.")
    return "No hay datos realtime para insertar.", 200
