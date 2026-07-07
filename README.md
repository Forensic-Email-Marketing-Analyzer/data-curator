# eti-data-curator — Pipeline ETL forense de correos

Módulo de curación y anonimización de correos para el proyecto ETI (Email Trust Index).

## Instalación

```bash
source $HOME/.local/bin/env
uv sync --extra dev
```

## Configuración

```bash
# Copiar y configurar el salt de anonimización
cp .env.example .env
# Editar .env y cambiar ETI_SALT por un valor seguro
```

## Uso — CLI

```bash
# Ingestar directorio de .eml con filtro de keywords
ETI_SALT=mi_secreto uv run curate ingest \
  --input /ruta/a/correos/ \
  --keywords "banco,cuenta,clave,transferencia" \
  --out data/out.jsonl

# Enron corpus
ETI_SALT=mi_secreto uv run curate ingest \
  --source enron \
  --input /ruta/enron_mail_20150507/ \
  --out data/enron.jsonl

# Kaggle CSV
ETI_SALT=mi_secreto uv run curate ingest \
  --source kaggle \
  --input /ruta/spam_emails.csv \
  --out data/kaggle.jsonl

# Filtrar por dominio
ETI_SALT=mi_secreto uv run curate ingest \
  --input /ruta/correos/ \
  --domains "bancochile.cl,falabella.com" \
  --label legitimate \
  --out data/banca.jsonl

# Ver estadísticas del dataset
uv run curate stats data/out.jsonl

# Inspeccionar muestras
uv run curate sample data/out.jsonl --n 5
```

## Estructura del output (JSONL)

```json
{
  "message_id_hash": "sha256...",
  "message_id_raw": "<abc@example.com>",
  "from_hash": "sha256...",
  "to_hash": "sha256...",
  "sender_domain": "example.com",
  "received_hops": [...],
  "authentication_results_raw": "mx.google.com; dkim=pass...",
  "source_dataset": "enron",
  "label": "legitimate",
  "keyword_matches": ["banco"]
}
```

## Privacidad y Ley 19.628

- El **body del correo se descarta inmediatamente** al leer el archivo.
- **PII hasheada**: from, to, subject con SHA-256 + salt (ETI_SALT).
- **IPs de infraestructura no se hashean** (son servidores de correo, no de personas).
- **El salt NUNCA se guarda en el repo** — solo en variables de entorno.
- El directorio `data/` está en `.gitignore` — **nunca hacer commit de datos reales**.
