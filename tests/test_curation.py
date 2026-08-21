"""
tests/test_curation.py — Tests para anonimización, filtros y esquemas de data-curator.
"""

import os
import pytest
from curator.anonymize import (
    hash_pii,
    extract_domain,
    hash_subject,
    reset_salt_cache,
)
from curator.schema import CuratedEmail, ReceivedHopRaw
from curator.ingest import keyword_filter, domain_filter


def test_hash_pii_deterministic():
    os.environ["ETI_SALT"] = "test_salt_123"
    reset_salt_cache()

    h1 = hash_pii("usuario@bancochile.cl")
    h2 = hash_pii("USUARIO@bancochile.cl")
    assert h1 == h2
    assert len(h1) == 64  # SHA-256


def test_hash_pii_different_salt():
    os.environ["ETI_SALT"] = "salt_alpha"
    reset_salt_cache()
    h1 = hash_pii("contacto@bancoestado.cl")

    os.environ["ETI_SALT"] = "salt_beta"
    reset_salt_cache()
    h2 = hash_pii("contacto@bancoestado.cl")

    assert h1 != h2


def test_extract_domain():
    assert extract_domain("Notificaciones <notifica@santander.cl>") == "santander.cl"
    assert extract_domain("alerta@bancochile.cl") == "bancochile.cl"
    assert extract_domain("invalid-email") is None


def test_hash_subject():
    os.environ["ETI_SALT"] = "test_salt"
    reset_salt_cache()
    assert hash_subject(None) is None
    h = hash_subject("Transferencia exitosa")
    assert h is not None
    assert len(h) == 64


def test_curated_email_schema_jsonl():
    hop = ReceivedHopRaw(
        index=0,
        raw="from mail.google.com by mx.google.com",
        ip="209.85.128.1",
        timestamp_str="Wed, 21 Aug 2024 10:00:00 +0000",
    )
    curated = CuratedEmail(
        message_id_hash="abc123hash",
        from_hash="def456hash",
        to_hash="ghi789hash",
        sender_domain="google.com",
        message_id_raw="<sample@google.com>",
        received_hops=[hop],
        source_dataset="unit_test",
        label="legitimate",
    )
    json_str = curated.to_jsonl_line()
    assert "google.com" in json_str
    assert "209.85.128.1" in json_str

    loaded = CuratedEmail.from_jsonl_line(json_str)
    assert loaded.sender_domain == "google.com"
    assert len(loaded.received_hops) == 1
    assert loaded.received_hops[0].ip == "209.85.128.1"


def test_filters():
    kw_fn = keyword_filter(["comprobante", "transferencia"])
    assert kw_fn({"subject": "Su comprobante de transferencia", "from": "banco@cl"}) is True
    assert kw_fn({"subject": "Oferta de zapatos", "from": "tienda@cl"}) is False

    dom_fn = domain_filter(["bancochile.cl", "santander.cl"])
    assert dom_fn({"from": "notificaciones@bancochile.cl"}) is True
    assert dom_fn({"from": "promo@falabella.cl"}) is False
