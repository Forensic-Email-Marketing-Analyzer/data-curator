"""
curator/anonymize.py — Hashing de PII para cumplimiento de Ley 19.628.

Estrategia:
  - Salt fijo por corrida, leído desde variable de entorno ETI_SALT.
  - Si ETI_SALT no está definida, se genera un salt aleatorio y se advierte.
  - Hash: SHA-256(salt + valor) → hex string.
  - Determinístico dentro de una corrida para correlacionar mismo remitente.
  - No reversible sin el salt.

Qué se hashea:
  - Dirección de email completa (from, to)
  - Asunto del correo
  - IPs de usuario final (si aplica en headers intermedios)

Qué NO se hashea (es info pública / de infraestructura):
  - Dominio del remitente (solo el @dominio)
  - IPs de servidores de correo (infraestructura, no de persona)
  - Message-ID (para análisis de firma)
  - Timestamps
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import warnings
from functools import lru_cache


@lru_cache(maxsize=1)
def _get_salt() -> bytes:
    """
    Lee el salt desde la variable de entorno ETI_SALT.
    Si no existe, genera uno aleatorio y advierte al usuario.
    El salt se cachea para ser consistente durante toda la ejecución.
    """
    salt_env = os.environ.get("ETI_SALT", "")
    if not salt_env:
        generated = secrets.token_hex(32)
        warnings.warn(
            "ETI_SALT no está definida. Se generó un salt aleatorio para esta corrida. "
            "Los hashes NO serán consistentes entre corridas. "
            "Define ETI_SALT en tu entorno para tener hashes reproducibles.",
            stacklevel=3,
        )
        return generated.encode()
    return salt_env.encode()


def hash_pii(value: str) -> str:
    """
    Hashea un valor de PII usando SHA-256 + salt.

    Args:
        value: String a hashear (email, nombre, etc.).

    Returns:
        SHA-256 hex string (64 chars).
    """
    if not value or not value.strip():
        return hash_pii("__empty__")

    salt = _get_salt()
    h = hashlib.sha256(salt + value.strip().lower().encode("utf-8"))
    return h.hexdigest()


def extract_domain(email_or_header: str) -> str | None:
    """
    Extrae el dominio de una dirección de email o header From:.
    El dominio NO se hashea — es información pública.

    Args:
        email_or_header: String como "Nombre <user@domain.com>" o "user@domain.com"

    Returns:
        Dominio en minúsculas o None.
    """
    m = re.search(r"@([\w.\-]+)", email_or_header)
    if m:
        return m.group(1).lower()
    return None


def hash_subject(subject: str | None) -> str | None:
    """Hashea el asunto del correo."""
    if not subject:
        return None
    return hash_pii(subject)


def should_hash_ip(ip: str) -> bool:
    """
    Determina si una IP debe ser hasheada.
    Las IPs de servidores de correo (infraestructura) NO se hashean.
    Solo hashear si es una IP que identifica a un usuario/cliente.

    Política conservadora: no hasheamos ninguna IP por defecto
    (son todas de infraestructura en los headers Received:).
    El curator puede sobrescribir esto según el dataset.
    """
    return False  # Por defecto: IPs son de infraestructura, no PII


def reset_salt_cache() -> None:
    """Limpia el cache del salt (útil para tests)."""
    _get_salt.cache_clear()


def set_salt(salt: str) -> None:
    """
    Establece un salt específico en memoria y en os.environ para la corrida actual.
    Limpia la caché para garantizar consistencia inmediata en las funciones de hashing.
    """
    os.environ["ETI_SALT"] = salt.strip()
    reset_salt_cache()


def generate_secure_salt(prefix: str = "eti-salt-", num_bytes: int = 16) -> str:
    """
    Genera una clave / salt criptográfica aleatoria de alta entropía.
    Formato: eti-salt-<32 chars hexadecimales>.
    """
    return f"{prefix}{secrets.token_hex(num_bytes)}"


def generate_custom_key(
    length: int = 24,
    use_upper: bool = True,
    use_lower: bool = True,
    use_digits: bool = True,
    use_symbols: bool = True,
) -> str:
    """
    Genera una clave criptográfica personalizable con opciones de caracteres.
    Garantiza al menos un carácter de cada conjunto habilitado y mezcla de forma aleatoria segura.
    """
    import string

    pools: list[tuple[str, str]] = []
    if use_lower:
        pools.append(("lower", string.ascii_lowercase))
    if use_upper:
        pools.append(("upper", string.ascii_uppercase))
    if use_digits:
        pools.append(("digits", string.digits))
    if use_symbols:
        pools.append(("symbols", "!@#$%^&*()-_=+[]{}<>?"))

    if not pools:
        pools.append(("default", string.ascii_letters + string.digits))

    # Asegurar al menos uno de cada categoría
    result_chars: list[str] = [secrets.choice(charset) for _, charset in pools]
    combined_charset = "".join(charset for _, charset in pools)

    remaining = max(0, length - len(result_chars))
    result_chars.extend(secrets.choice(combined_charset) for _ in range(remaining))

    # Barajar criptográficamente con algoritmo Fisher-Yates
    for i in range(len(result_chars) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        result_chars[i], result_chars[j] = result_chars[j], result_chars[i]

    return "".join(result_chars[:length])


def redact_pii_from_text(text: str | None) -> str | None:
    """
    Busca patrones de correo electrónico en un texto libre y los reemplaza por [REDACTED].
    Útil para limpiar cabeceras Received: o rutas de archivo.
    También captura correos codificados en formato VERP (ej: usuario=gmail.com@bounces...)
    """
    if not text:
        return text
    # Regex para emails y VERP emails (usuario@dominio.com o usuario=dominio.com)
    email_pattern = r'[a-zA-Z0-9_.+-]+[=@][a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    return re.sub(email_pattern, '[REDACTED]', text)

