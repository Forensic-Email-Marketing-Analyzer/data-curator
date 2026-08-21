"""
curator/schema.py — Esquema JSON de salida del data-curator.

Sincronizado con eti_core.models.EmailHeaders para que core-framework
no dependa del formato de cada dataset de origen.

El output es JSONL (una línea por correo) exportado a disco.
Los campos de PII (from_address, to_address, IPs de cliente) vienen hasheados.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


class ReceivedHopRaw(BaseModel):
    """Un hop SMTP crudo — solo los strings, sin enriquecimiento."""
    index: int
    raw: str
    from_host: Optional[str] = None
    by_host: Optional[str] = None
    with_protocol: Optional[str] = None
    ip: Optional[str] = None            # IP sin hashear (es IP de infraestructura, no de usuario)
    timestamp_str: Optional[str] = None  # String sin parsear (el parser lo hace en core-framework)


class CuratedEmail(BaseModel):
    """
    Correo curado listo para ser consumido por core-framework.
    PII hasheada. Body descartado. Solo headers relevantes para análisis forense.
    """

    # Identificadores hasheados (SHA-256 + salt desde ETI_SALT env)
    message_id_hash: str = Field(description="Hash del Message-ID completo")
    from_hash: str = Field(description="Hash de la dirección del remitente")
    to_hash: str = Field(description="Hash de la dirección del destinatario")
    subject_hash: Optional[str] = Field(None, description="Hash del asunto")

    # Dominio del remitente SIN hashear (es información pública, no PII)
    sender_domain: Optional[str] = None
    # Message-ID SIN hashear (para análisis de firma — no contiene PII usualmente)
    message_id_raw: Optional[str] = None

    # Fecha del correo (no es PII)
    date_str: Optional[str] = None

    # Headers Received: en orden cronológico
    received_hops: list[ReceivedHopRaw] = Field(default_factory=list)

    # Headers de autenticación crudos (no PII)
    authentication_results_raw: Optional[str] = None
    dkim_signature_present: bool = False
    spf_result_raw: Optional[str] = None

    # Metadata de curación
    source_dataset: str = Field(description="Dataset de origen: enron, kaggle, local, etc.")
    curator_version: str = "0.1.0"
    curated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # Etiqueta manual (si existe Ground Truth)
    label: Optional[str] = Field(
        None,
        description="Etiqueta manual: legitimate, phishing, spam, unknown"
    )
    label_source: Optional[str] = Field(
        None,
        description="Origen de la etiqueta: manual, kaggle_metadata, enron_ham, etc."
    )

    # Keywords encontradas en subject/from (sin exponer contenido)
    # Útil para filtrado posterior
    keyword_matches: list[str] = Field(
        default_factory=list,
        description="Keywords de filtrado que matchearon (sin el texto completo)"
    )

    def to_jsonl_line(self) -> str:
        """Serializa a string JSON de una sola línea."""
        return self.model_dump_json()

    @classmethod
    def from_jsonl_line(cls, line: str) -> "CuratedEmail":
        """Deserializa desde una línea JSONL."""
        return cls.model_validate_json(line.strip())

