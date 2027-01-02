# Arquitectura

```
FIRMS ───────┐
Open-Meteo ──┼─Python→ landing (JSON) ─COPY INTO→ bronze ─MERGE→ silver ─CTAS→ gold.wildfire_daily → dashboard
Divisiones ──┘
```

| Capa | Qué contiene | Cómo se carga |
|---|---|---|
| Landing | Lo que entregó cada API, en JSON, por año y mes (`<tabla>/<AAAA>/<MM>/`); `divisions` queda plano | Python, un archivo por descarga |
| Bronze | Lo mismo, más `ingested_at` y `source_file` | `COPY INTO` |
| Silver | Detecciones y clima diario, limpios y con división | `MERGE` |
| Gold | Una fila por día y división | `CREATE OR REPLACE TABLE ... AS SELECT` |

Reglas y motivos en el [spec](specs/wildfire-pipeline.md), vocabulario en el [glosario](../GLOSSARY.md), decisiones en [`adr`](adr) y el proyecto explicado paso a paso en [`como-funciona`](como-funciona.md).
