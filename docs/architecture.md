# Arquitectura

Vocabulario en [`GLOSSARY.md`](../GLOSSARY.md). Esquemas de tablas en [`sql/ddl`](../sql/ddl): son el contrato entre módulos.

```
FIRMS ──────► bronze.firms_detections ──► silver.fire_detections ──┐
              bronze.firms_ingestion_log   silver.static_sources   ├─► gold.* ─► dashboard
Open-Meteo ─► bronze.open_meteo_responses ► silver.weather_daily ──┤
data/latam_divisions.geojson ─► silver.divisions, weather_points ──┘
```

## Reglas

- **Catálogos:** `latam_wildfire` es el completo; `latam_wildfire_chile`, el reducido para pruebas. Los elige `config/prod.yml` o `config/dev.yml`.
- **Día:** siempre UTC, para fuego y clima.
- **Producto vigente:** para cada `acq_date`, SP si existe; si no, NRT. Dentro del producto gana el lote más reciente. El reemplazo es por día completo.
- **Bronze** guarda todo sin modificar. **Silver** descarta confianza baja, duplicados y lo que queda fuera de LATAM.
- **Fuentes estáticas:** celda `floor(lat/0.01), floor(lon/0.01)` con alguna detección SP de `type` 1 o 2. La máscara se aplica igual a SP y NRT; filtrar por `type` directamente sesgaría la comparación, porque NRT no lo trae. Silver las marca y gold las excluye.
- **Clima:** ERA5, unos 5 días de retraso. Los puntos son fijos: uno por división y uno más por cada 100.000 km².
- **Cálculo:** pandas lee las APIs y asigna divisiones; Spark transforma y escribe en Delta.
- **Secretos:** la clave de FIRMS vive en el secreto `wildfire/firms_map_key`. Nunca en código, logs ni mensajes de error.
