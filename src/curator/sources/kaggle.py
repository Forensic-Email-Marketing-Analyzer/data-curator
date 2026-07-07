"""
sources/kaggle.py — Loader para datasets de phishing de Kaggle.

Datasets soportados:
  1. "Email Spam Dataset" — CSV con columnas Category (ham/spam) y Message.
     https://www.kaggle.com/datasets/balaka18/email-spam-dataset
     Nota: Este dataset no tiene headers reales, solo el body de texto.

  2. "Phishing Email Dataset" — CSV con columnas Email Type y Email Text.
     https://www.kaggle.com/datasets/subhajournal/phishingemails
     Similar: solo body, sin headers SMTP reales.

  3. "Nazario Phishing Corpus" — .eml reales con headers (preferido).
     Si tienes archivos .eml de phishing, usa iter_eml_directory de ingest.py.

Limitación importante: Los datasets de Kaggle típicamente NO tienen
headers Received: ni Authentication-Results — solo el cuerpo del correo.
Para el análisis ETI necesitamos headers, así que estos datasets se usan
principalmente para:
  a) Obtener patrones de Message-ID de phishing
  b) Complementar con etiquetas de ground truth
  c) Pruebas de pipeline (aunque sin headers SMTP completos)
"""

from __future__ import annotations

import csv
import re
from datetime import datetime
from email.parser import Parser
from email import policy as email_policy
from pathlib import Path
from typing import Iterator, Optional

from curator.anonymize import extract_domain, hash_pii, hash_subject
from curator.ingest import FilterFn, _headers_to_curated
from curator.schema import CuratedEmail, ReceivedHopRaw


def _label_from_category(category: str) -> tuple[str, str]:
    """Normaliza etiqueta de Kaggle a nuestro schema."""
    cat = category.lower().strip()
    if cat in ("ham", "legitimate", "safe"):
        return "legitimate", "kaggle_metadata"
    elif cat in ("spam", "phishing", "phish", "malicious"):
        return "phishing", "kaggle_metadata"
    return "unknown", "kaggle_metadata"


def iter_kaggle_csv(
    csv_path: Path,
    text_column: str = "Message",
    label_column: str = "Category",
    filters: Optional[FilterFn] = None,
    keywords: Optional[list[str]] = None,
    max_emails: Optional[int] = None,
) -> Iterator[CuratedEmail]:
    """
    Itera sobre un CSV de Kaggle con correos.

    Para correos sin headers SMTP reales, intentamos parsear el texto como
    correo y extraer los campos disponibles.

    Args:
        csv_path: Ruta al archivo CSV.
        text_column: Nombre de la columna con el texto del correo.
        label_column: Nombre de la columna con la etiqueta (ham/spam/etc.).
        filters: Filtro opcional (se aplica sobre headers extraídos).
        keywords: Keywords para tracking.
        max_emails: Límite de correos.
    """
    keyword_patterns = (
        [re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords]
        if keywords else []
    )

    count = 0

    with open(csv_path, encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)

        for row in reader:
            if max_emails and count >= max_emails:
                break

            text = row.get(text_column, "")
            raw_label = row.get(label_column, "unknown")
            label, label_source = _label_from_category(raw_label)

            if not text.strip():
                continue

            # Intentar parsear el texto como correo (puede tener headers o no)
            try:
                msg = Parser(policy=email_policy.default).parsestr(text, headersonly=False)
                from_header = msg.get("from", "") or ""
                to_header = msg.get("to", "") or ""
                subject = msg.get("subject", "") or ""
                message_id = msg.get("message-id", "") or ""
                date_str = msg.get("date", "") or ""
                auth_results = msg.get("authentication-results", "") or ""
                received = msg.get_all("received") or []

            except Exception:
                from_header = ""
                to_header = ""
                subject = ""
                message_id = ""
                date_str = ""
                auth_results = ""
                received = []

            headers_dict = {
                "from": from_header,
                "to": to_header,
                "subject": subject,
                "message-id": message_id,
                "date": date_str,
                "authentication-results": auth_results,
                "received": received,
            }

            if filters and not filters(headers_dict):
                continue

            kw_matches = []
            if keyword_patterns:
                for i, pattern in enumerate(keyword_patterns):
                    if pattern.search(subject) or pattern.search(text[:500]):
                        kw_matches.append(keywords[i])

            # Construir CuratedEmail manualmente (sin wrappers de _headers_to_curated
            # para manejar el caso de headers vacíos)
            from_hash = hash_pii(from_header) if from_header else hash_pii("unknown")
            to_hash = hash_pii(to_header) if to_header else hash_pii("unknown")
            msgid_hash = hash_pii(message_id) if message_id else hash_pii(f"kaggle_row_{count}")
            sender_domain = extract_domain(from_header) if from_header else None

            received_hops = []
            for i, raw in enumerate(reversed(received)):
                from curator.ingest import _parse_received_raw
                received_hops.append(_parse_received_raw(raw, i))

            curated = CuratedEmail(
                message_id_hash=msgid_hash,
                message_id_raw=message_id or None,
                from_hash=from_hash,
                to_hash=to_hash,
                subject_hash=hash_subject(subject),
                sender_domain=sender_domain,
                date_str=date_str or None,
                received_hops=received_hops,
                authentication_results_raw=auth_results or None,
                dkim_signature_present=False,
                source_dataset="kaggle",
                source_file=str(csv_path),
                label=label,
                label_source=label_source,
                keyword_matches=kw_matches,
            )

            yield curated
            count += 1
