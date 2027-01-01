"""Sensitive identifiers: encrypted for storage, keyed hash for matching, last 4 for display."""

import base64
import hashlib
import hmac

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _key(purpose: str) -> bytes:
    secret = get_settings().data_encryption_key.get_secret_value().encode()
    return hmac.new(secret, purpose.encode(), hashlib.sha256).digest()


def normalise(value: str) -> str:
    return "".join(c for c in value.upper() if c.isalnum())


def protect(value: str) -> tuple[str, str, str]:
    """Return (ciphertext, matching hash, last four characters)."""
    clean = normalise(value)
    cipher = Fernet(base64.urlsafe_b64encode(_key("encrypt"))).encrypt(clean.encode()).decode()
    digest = hmac.new(_key("match"), clean.encode(), hashlib.sha256).hexdigest()
    return cipher, digest, clean[-4:]
