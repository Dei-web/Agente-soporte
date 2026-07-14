# Agente Documentador

Servicio que audita tickets de Freshservice diariamente al cierre de jornada (16:30 hora Bogota), validando documentacion con IA (OpenAI) y notificando atrasos por email a los agentes.

Migracion completa de n8n (`agent_1` + `subworkflow`) a Python.

## Estado del proyecto

**Todas las fases completadas.** El sistema es funcional end-to-end:

| Fase | Descripcion | Estado |
|------|-------------|--------|
| 1 | Cimientos + auditor de estados (M1/M2/M3 vs Freshservice) | ✅ |
| 2 | Calendario laboral Colombia, horas habiles, storage Postgres | ✅ |
| 3 | Analizador IA (OpenAI gpt-5-mini con fallback gpt-4o-mini) | ✅ |
| 4 | Pipelines de procesamiento (conversacion, IA, agendado) + Strategy/Registry | ✅ |
| 5 | Reporte Excel + notificacion Outlook + scheduler cron | ✅ |

**Cobertura de tests:** 204/205 pasando (99.5%) · 89% cobertura total
**Calidad de codigo:** ruff ✅ · mypy strict ✅

## Estructura del proyecto

Arquitectura plana moderada — sin las capas hexagonales originales (ports/adapters/domain).

```
src/
├── models.py              # Tipos compartidos (entradas, errores, Score, validation)
├── work_calendar.py       # Calendario laboral Colombia + horas habiles + formatters
├── audit.py               # Auditoria de state maps (M1-M4) vs catalogo Freshservice
├── config.py              # Settings con pydantic-settings (fail-fast)
├── app_logging.py         # Logging estructurado con structlog + correlation IDs
├── http_client.py         # Factory httpx con retry, rate-limit y backoff
├── scheduler.py           # Scheduler cron (APScheduler) con graceful shutdown
├── cli.py                 # CLI principal: run-once, run (daemon), healthcheck
├── cli_audit.py           # CLI audit-states: compara maps vs Freshservice
├── clients/               # Implementaciones concretas de servicios externos
│   ├── freshservice.py    # API Freshservice (tickets, agentes, conversaciones)
│   ├── openai.py          # Analizador de documentacion IA
│   ├── postgres.py        # Repositorio tickets_doc (upsert/dedup)
│   ├── outlook.py         # Notificador email via MS Graph
│   ├── excel.py           # Generador de reportes Excel (openpyxl)
│   └── clock.py           # Reloj del sistema (Bogota)
└── core/                  # Logica de negocio
    ├── pipelines.py       # 3 pipelines: conversacion, IA, agendado + Registry
    ├── orchestrator.py    # Batch orchestrator + accumulator thread-safe
    └── dispatcher.py      # Dispatcher de reportes (Excel + email por agente)
```

## Configuracion

Copiar `.env.example` a `.env` y completar las variables:

```bash
# Freshservice
FRESH_SUBDOMAIN=tu_subdominio
FRESH_API_KEY=tu_api_key

# OpenAI
OPENAI_API_KEY=sk-...

# Postgres (Supabase o directo)
PG_DSN=postgresql://user:pass@host:5432/db

# Outlook (opcional — sin creds funciona en dry-run)
OUTLOOK_TENANT_ID=...
OUTLOOK_CLIENT_ID=...
OUTLOOK_CLIENT_SECRET=...
OUTLOOK_FROM=soporte@domotes.com
```

## Uso

```bash
# Instalacion
make install          # uv sync

# Ejecucion
make dry              # dry-run (sin writes ni emails)
make run-once         # ejecuta una vez
make run              # daemon cron (16:30 Bogota, solo dias habiles)

# Auditoria de estados
make audit            # tabla legible
make audit-json       # salida JSON

# Desarrollo
make test             # pytest completo
make lint             # ruff check
make typecheck        # mypy strict
make fix              # auto-fix imports + format
```

## Logica de negocio

El sistema procesa tickets Freshservice con `Documentacion:'False'` y los enruta por status:

| Status | Pipeline | Accion |
|--------|----------|--------|
| 2,3,7,8,10,11 | Conversacion | Si >16h sin respuesta agente → atrasado |
| 4,5,9 | IA (OpenAI) | Analiza documentacion: valida/incoherente/sin doc |
| 6 | Agendado | Si >8h desde fecha_inicial → atrasado agendado |

Resultados:
- **Documentado** → PATCH custom field + upsert DB (id_estado=1)
- **Incoherente** → PATCH + upsert DB (id_estado=2)
- **Sin doc / Atrasado** → upsert DB (id_estado=3) + entrada al reporte
- **Atrasado agendado** → upsert DB (id_estado=4) + entrada al reporte

Al final del batch, se genera un Excel por agente y se envia por email con los tickets en novedad.

## Stack

Python 3.12+ · httpx · psycopg v3 · OpenAI SDK · openpyxl · msal · pydantic-settings · structlog · APScheduler · typer · ruff · mypy · pytest
