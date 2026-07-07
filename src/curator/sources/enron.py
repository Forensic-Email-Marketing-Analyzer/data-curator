"""
sources/enron.py — Loader específico para el Enron Corpus.

El Enron Corpus está disponible como:
  - Un directorio con subdirectorios por usuario, cada uno con carpetas de mailbox
  - Archivos individuales sin extensión .eml
  - En algunos formatos, como un .mbox grande

Descarga: https://www.cs.cmu.edu/~./enron/
  wget https://www.cs.cmu.edu/~enron/enron_mail_20150507.tar.gz
  tar -xzf enron_mail_20150507.tar.gz

Etiqueta: 'legitimate' (Enron son correos corporativos reales, no spam)
"""

from __future__ import annotations

import re
from email import policy
from email.parser import BytesParser, Parser
from pathlib import Path
from typing import Iterator, Optional

from curator.ingest import (
    FilterFn,
    _headers_to_curated,
    _parse_headers_dict,
    export_jsonl,
)
from curator.schema import CuratedEmail


def iter_enron_corpus(
    enron_root: Path,
    filters: Optional[FilterFn] = None,
    keywords: Optional[list[str]] = None,
    max_emails: Optional[int] = None,
) -> Iterator[CuratedEmail]:
    """
    Itera sobre el Enron Corpus descomprimido.

    El corpus tiene la estructura:
      enron_mail_20150507/
        maildir/
          user1/
            inbox/
              1.  (sin extensión, formato email)
              2.
            sent/
              ...

    Args:
        enron_root: Directorio raíz del corpus (donde está maildir/).
        filters: Filtro opcional.
        keywords: Keywords para tracking.
        max_emails: Límite de correos.
    """
    keyword_patterns = (
        [re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords]
        if keywords else []
    )

    count = 0
    # Buscar archivos en maildir/ sin extensión (formato Enron)
    maildir = enron_root / "maildir"
    if not maildir.exists():
        # Intentar directamente en el root
        maildir = enron_root

    # Archivos de correo en Enron: sin extensión, nombre numérico
    email_pattern = re.compile(r"^\d+\.?$")

    for email_file in sorted(maildir.rglob("*")):
        if max_emails and count >= max_emails:
            break

        # Skip directorios y archivos que no son correos
        if email_file.is_dir():
            continue
        if email_file.suffix.lower() not in ("", ".txt", ".eml"):
            continue

        try:
            raw_bytes = email_file.read_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw_bytes)
            headers = _parse_headers_dict(msg)

            # Verificar que es un correo real (tiene From: y To:)
            if not headers.get("from") or not headers.get("to"):
                continue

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
                source_dataset="enron",
                source_file=str(email_file),
                label="legitimate",
                label_source="enron_corpus",
                keyword_matches=kw_matches,
            )
            yield curated
            count += 1

        except Exception:
            continue
