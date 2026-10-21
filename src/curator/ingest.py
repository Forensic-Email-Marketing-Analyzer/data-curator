"""
curator/ingest.py — Ingesta de correos .eml/.mbox con filtrado por keywords.

Proceso:
  1. Lee .eml o .mbox
  2. Extrae SOLO headers (descarta el body inmediatamente — Ley 19.628)
  3. Aplica filtros opcionales:
     - por keywords en Subject/From/To
     - por dominio del remitente
     - por fecha (rango)
  4. Hashea PII y construye CuratedEmail
  5. Exporta como JSONL

Uso desde CLI:
  curate ingest --source enron --input /data/enron.mbox --out data/out.jsonl
  curate ingest --input /data/correos/ --keywords "banco,cuenta,clave" --out data/out.jsonl
"""

from __future__ import annotations

import mailbox
import re
from datetime import datetime
from email import policy
from email.parser import BytesParser, Parser
from pathlib import Path
from typing import Callable, Iterator, Optional

from curator.anonymize import extract_domain, hash_pii, hash_subject, redact_pii_from_text
from curator.schema import CuratedEmail, ReceivedHopRaw


# ---------------------------------------------------------------------------
# Tipos internos
# ---------------------------------------------------------------------------

FilterFn = Callable[[dict], bool]  # Función que recibe headers dict y devuelve True si pasa


# ---------------------------------------------------------------------------
# Parsing de Received: headers (versión liviana, sin enriquecimiento)
# ---------------------------------------------------------------------------

_RE_FROM = re.compile(r"\bfrom\s+(\S+)", re.IGNORECASE)
_RE_BY = re.compile(r"\bby\s+(\S+)", re.IGNORECASE)
_RE_WITH = re.compile(r"\bwith\s+(\S+)", re.IGNORECASE)
_RE_IPV4 = re.compile(r"\[(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\]")
_RE_TIMESTAMP = re.compile(r";\s*(.+)$", re.DOTALL)


def _parse_received_raw(raw: str, index: int) -> ReceivedHopRaw:
    """Parser mínimo de Received: para el curator (sin enriquecimiento ASN)."""
    from_m = _RE_FROM.search(raw)
    by_m = _RE_BY.search(raw)
    with_m = _RE_WITH.search(raw)
    ip_m = _RE_IPV4.search(raw)
    ts_m = _RE_TIMESTAMP.search(raw)

    return ReceivedHopRaw(
        index=index,
        raw=redact_pii_from_text(raw),
        from_host=from_m.group(1).rstrip(";") if from_m else None,
        by_host=by_m.group(1).rstrip(";") if by_m else None,
        with_protocol=with_m.group(1).rstrip(";") if with_m else None,
        ip=ip_m.group(1) if ip_m else None,
        timestamp_str=ts_m.group(1).strip() if ts_m else None,
    )


def _parse_headers_dict(msg) -> dict:
    """Convierte un email.Message a dict de headers (lowercase keys)."""
    headers = {}
    for key in set(msg.keys()):
        values = msg.get_all(key) or []
        clean_values = []
        for v in values:
            if isinstance(v, str):
                clean_values.append(v)
            else:
                try:
                    clean_values.append(str(v))
                except Exception:
                    pass
        headers[key.lower()] = clean_values if len(clean_values) > 1 else (clean_values[0] if clean_values else "")
    return headers


# ---------------------------------------------------------------------------
# Filtros
# ---------------------------------------------------------------------------

def keyword_filter(keywords: list[str], fields: list[str] = None) -> FilterFn:
    """
    Crea un filtro que pasa correos que contengan alguna de las keywords.

    Args:
        keywords: Lista de palabras clave (case-insensitive).
        fields: Headers donde buscar (default: subject, from, to).

    Returns:
        Función de filtro.
    """
    if not keywords:
        return lambda _: True  # Sin keywords → pasa todo

    fields = fields or ["subject", "from", "to"]
    patterns = [re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords]

    def _filter(headers: dict) -> bool:
        for field in fields:
            value = headers.get(field, "")
            if isinstance(value, list):
                value = " ".join(value)
            for pattern in patterns:
                if pattern.search(value):
                    return True
        return False

    return _filter


def domain_filter(domains: list[str]) -> FilterFn:
    """Filtra correos que vienen de dominios específicos."""
    if not domains:
        return lambda _: True
    domains_lower = [d.lower() for d in domains]

    def _filter(headers: dict) -> bool:
        from_header = headers.get("from", "")
        if isinstance(from_header, list):
            from_header = " ".join(from_header)
        domain = extract_domain(from_header)
        return domain in domains_lower if domain else False

    return _filter


def date_range_filter(start: Optional[datetime], end: Optional[datetime]) -> FilterFn:
    """Filtra correos por rango de fecha (header Date:)."""
    if not start and not end:
        return lambda _: True

    from email.utils import parsedate_to_datetime

    def _filter(headers: dict) -> bool:
        date_str = headers.get("date", "")
        if isinstance(date_str, list):
            date_str = date_str[0]
        if not date_str:
            return True  # Sin fecha → pasa (no penalizar)
        try:
            dt = parsedate_to_datetime(date_str)
            if start and dt < start:
                return False
            if end and dt > end:
                return False
            return True
        except Exception:
            return True  # Error de parseo → pasa

    return _filter


def combine_filters(*filters: FilterFn) -> FilterFn:
    """Combina múltiples filtros (AND lógico)."""
    return lambda headers: all(f(headers) for f in filters)


# ---------------------------------------------------------------------------
# Constructores de CuratedEmail
# ---------------------------------------------------------------------------

def _headers_to_curated(
    headers: dict,
    source_dataset: str,
    source_file: str,
    label: Optional[str] = None,
    label_source: Optional[str] = None,
    keyword_matches: Optional[list[str]] = None,
) -> CuratedEmail:
    """Convierte headers dict a CuratedEmail con PII hasheada."""

    # Extraer campos crudos
    message_id = headers.get("message-id", "")
    if isinstance(message_id, list):
        message_id = message_id[0]
    message_id = (message_id or "").strip()

    from_header = headers.get("from", "unknown")
    if isinstance(from_header, list):
        from_header = from_header[0]

    to_header = headers.get("to", "unknown")
    if isinstance(to_header, list):
        to_header = to_header[0]

    subject = headers.get("subject", "")
    if isinstance(subject, list):
        subject = subject[0]

    date_str = headers.get("date", "")
    if isinstance(date_str, list):
        date_str = date_str[0]

    auth_results = headers.get("authentication-results", "")
    if isinstance(auth_results, list):
        auth_results = auth_results[0]

    # Parsear Received headers
    received = headers.get("received", [])
    if isinstance(received, str):
        received = [received]
    received_hops_reversed = [
        _parse_received_raw(raw, i)
        for i, raw in enumerate(received or [])
    ]
    received_hops = list(reversed(received_hops_reversed))
    for i, hop in enumerate(received_hops):
        hop.index = i

    # Hashear PII
    from_hash = hash_pii(from_header) if from_header and from_header != "unknown" else hash_pii("unknown")
    to_hash = hash_pii(to_header) if to_header and to_header != "unknown" else hash_pii("unknown")
    msgid_hash = hash_pii(message_id) if message_id else hash_pii("__no_msgid__")

    sender_domain = extract_domain(from_header)

    dkim_present = "dkim-signature" in headers

    return CuratedEmail(
        message_id_hash=msgid_hash,
        message_id_raw=message_id or None,
        from_hash=from_hash,
        to_hash=to_hash,
        subject_hash=hash_subject(subject),
        sender_domain=sender_domain,
        date_str=(date_str or None),
        received_hops=received_hops,
        authentication_results_raw=redact_pii_from_text(auth_results) or None,
        dkim_signature_present=dkim_present,
        source_dataset=source_dataset,
        source_file=redact_pii_from_text(source_file),
        label=label,
        label_source=label_source,
        keyword_matches=keyword_matches or [],
    )


# ---------------------------------------------------------------------------
# Iteradores de fuentes
# ---------------------------------------------------------------------------

def iter_eml_directory(
    directory: Path,
    filters: Optional[FilterFn] = None,
    keywords: Optional[list[str]] = None,
    source_dataset: str = "local",
    label: Optional[str] = None,
    label_source: Optional[str] = None,
    max_emails: Optional[int] = None,
) -> Iterator[CuratedEmail]:
    """
    Itera sobre todos los .eml en un directorio (recursivo).
    Aplica filtros y devuelve CuratedEmail.

    Args:
        directory: Ruta al directorio con archivos .eml
        filters: Función de filtro combinada
        keywords: Lista de keywords para tracking (no filtra, solo registra matches)
        source_dataset: Nombre del dataset de origen
        label: Etiqueta manual para todos los correos (si se conoce a priori)
        label_source: Fuente de la etiqueta
        max_emails: Límite de correos a procesar (None = sin límite)
    """
    count = 0
    keyword_patterns = (
        [re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords]
        if keywords else []
    )

    for eml_path in sorted(directory.rglob("*.eml")):
        if max_emails and count >= max_emails:
            break

        try:
            raw_bytes = eml_path.read_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw_bytes)
            headers = _parse_headers_dict(msg)

            # Aplicar filtro
            if filters and not filters(headers):
                continue

            # Detectar keyword matches
            kw_matches = []
            if keyword_patterns:
                subject = headers.get("subject", "")
                if isinstance(subject, list):
                    subject = " ".join(subject)
                for i, pattern in enumerate(keyword_patterns):
                    if pattern.search(subject or ""):
                        kw_matches.append(keywords[i])

            curated = _headers_to_curated(
                headers,
                source_dataset=source_dataset,
                source_file=str(eml_path),
                label=label,
                label_source=label_source,
                keyword_matches=kw_matches,
            )
            yield curated
            count += 1

        except Exception as e:
            # Archivo corrupto o no parseable — skip silencioso
            import warnings
            warnings.warn(f"No se pudo procesar {eml_path}: {e}")
            continue


def iter_mbox(
    mbox_path: Path,
    filters: Optional[FilterFn] = None,
    keywords: Optional[list[str]] = None,
    source_dataset: str = "mbox",
    label: Optional[str] = None,
    label_source: Optional[str] = None,
    max_emails: Optional[int] = None,
) -> Iterator[CuratedEmail]:
    """
    Itera sobre todos los mensajes en un archivo .mbox.

    Args:
        mbox_path: Ruta al archivo .mbox
        (resto igual que iter_eml_directory)
    """
    count = 0
    keyword_patterns = (
        [re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords]
        if keywords else []
    )

    try:
        mbox = mailbox.mbox(str(mbox_path))
    except Exception as e:
        raise ValueError(f"No se pudo abrir {mbox_path}: {e}")

    for msg in mbox:
        if max_emails and count >= max_emails:
            break
        try:
            headers = _parse_headers_dict(msg)

            if filters and not filters(headers):
                continue

            kw_matches = []
            if keyword_patterns:
                subject = headers.get("subject", "")
                if isinstance(subject, list):
                    subject = " ".join(subject)
                for i, pattern in enumerate(keyword_patterns):
                    if pattern.search(subject or ""):
                        kw_matches.append(keywords[i])

            curated = _headers_to_curated(
                headers,
                source_dataset=source_dataset,
                source_file=str(mbox_path),
                label=label,
                label_source=label_source,
                keyword_matches=kw_matches,
            )
            yield curated
            count += 1

        except Exception as e:
            import warnings
            warnings.warn(f"Error procesando mensaje en {mbox_path}: {e}")
            continue


# ---------------------------------------------------------------------------
# Exportación JSONL
# ---------------------------------------------------------------------------

def export_jsonl(
    emails: Iterator[CuratedEmail],
    output_path: Path,
    append: bool = False,
) -> int:
    """
    Exporta correos curados a JSONL (una línea por correo).

    Args:
        emails: Iterador de CuratedEmail
        output_path: Ruta al archivo de salida .jsonl
        append: Si True, agrega al archivo existente

    Returns:
        Número de correos exportados.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    count = 0

    with open(output_path, mode, encoding="utf-8") as f:
        for email in emails:
            f.write(email.model_dump_json() + "\n")
            count += 1

    return count


def export_json(
    emails: Iterator[CuratedEmail] | list[CuratedEmail],
    output_path: Path,
    indent: int = 2,
) -> int:
    """
    Exporta correos curados a formato JSON estándar (array estructurado de objetos).

    Args:
        emails: Iterador o lista de CuratedEmail
        output_path: Ruta al archivo de salida .json
        indent: Indentación estética del archivo JSON (default: 2)

    Returns:
        Número de correos exportados.
    """
    import json

    output_path.parent.mkdir(parents=True, exist_ok=True)
    records = [
        e.model_dump(mode="json") if hasattr(e, "model_dump") else e
        for e in emails
    ]

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=indent)

    return len(records)
