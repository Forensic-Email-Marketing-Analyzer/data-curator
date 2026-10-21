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


def test_set_salt_and_generate():
    from curator.anonymize import set_salt, generate_secure_salt

    salt = generate_secure_salt()
    assert salt.startswith("eti-salt-")
    assert len(salt) >= 32

    set_salt("my_custom_salt_999")
    h1 = hash_pii("test@domain.com")

    set_salt("my_custom_salt_888")
    h2 = hash_pii("test@domain.com")

    assert h1 != h2

    set_salt("my_custom_salt_999")
    h3 = hash_pii("test@domain.com")
    assert h1 == h3


def test_export_json_and_auto_anonymize(tmp_path):
    from curator.ingest import export_json
    from curator.imap_downloader import prompt_and_anonymize_dataset

    hop = ReceivedHopRaw(index=0, raw="from mx by mx", ip="200.1.2.3")
    curated = CuratedEmail(
        message_id_hash="h1",
        from_hash="h2",
        to_hash="h3",
        sender_domain="bci.cl",
        message_id_raw="<test@bci.cl>",
        received_hops=[hop],
        source_dataset="test",
    )

    json_path = tmp_path / "test_out.json"
    count = export_json([curated], json_path)
    assert count == 1
    assert json_path.exists()

    import json
    with open(json_path) as f:
        data = json.load(f)
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["sender_domain"] == "bci.cl"

    # Test prompt_and_anonymize_dataset in non-interactive/auto_hash mode
    mock_user_dir = tmp_path / "user_dir"
    mock_user_dir.mkdir()
    # Create a dummy .eml
    eml_file = mock_user_dir / "sample.eml"
    eml_file.write_text(
        "From: Banco BCI <notificaciones@bci.cl>\n"
        "To: user@gmail.com\n"
        "Subject: Comprobante BCI\n"
        "Message-ID: <12345@bci.cl>\n\n"
        "Cuerpo de prueba que debe ser descartado.\n"
    )

    out_file = prompt_and_anonymize_dataset(
        user="test_user@gmail.com",
        user_dir=mock_user_dir,
        total_downloaded=1,
        default_out_dir=tmp_path / "out_data",
        auto_hash=True,
        custom_salt="eti-salt-test-fixed-1234",
    )
    assert out_file is not None
    assert out_file.exists()
    assert (tmp_path / "out_data" / "curated_test_user_gmail_com.jsonl").exists()

