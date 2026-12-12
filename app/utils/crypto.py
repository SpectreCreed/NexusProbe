"""
AES-256-GCM Envelope Encryption, API Key Generation, and Webhook Signing (Phase D).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from typing import Optional, Tuple

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


class VaultDecryptionError(Exception):
    """Raised when ciphertext is malformed, tampered, or AAD mismatches."""


_WARNED_DEV_KEY = False


def _get_vault_key() -> bytes:
    global _WARNED_DEV_KEY
    raw = (settings.nexus_vault_key or "").strip()
    if raw:
        if len(raw) == 64:
            try:
                b = bytes.fromhex(raw)
                if len(b) == 32:
                    return b
            except ValueError:
                pass
        try:
            b = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            if len(b) == 32:
                return b
        except Exception:
            pass
        return hashlib.sha256(raw.encode("utf-8")).digest()

    if not _WARNED_DEV_KEY:
        print("[Vault] NEXUS_VAULT_KEY not configured; deriving key from APP_SECRET_KEY.")
        _WARNED_DEV_KEY = True

    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"nexusprobe-vault-v1",
        info=b"byok-and-alerts",
    )
    return hkdf.derive(settings.app_secret_key.encode("utf-8"))


def encrypt_secret(plaintext: str, *, aad: str) -> str:
    key = _get_vault_key()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
    return f"v1:{base64.urlsafe_b64encode(nonce + ct).decode('ascii')}"


def decrypt_secret(token: str, *, aad: str) -> str:
    if not token or not token.startswith("v1:"):
        raise VaultDecryptionError("Unsupported or missing vault token version.")
    try:
        blob = base64.urlsafe_b64decode(token[3:].encode("ascii"))
        if len(blob) < 28:
            raise VaultDecryptionError("Ciphertext too short.")
        nonce, ct = blob[:12], blob[12:]
        pt = AESGCM(_get_vault_key()).decrypt(nonce, ct, aad.encode("utf-8"))
        return pt.decode("utf-8")
    except VaultDecryptionError:
        raise
    except Exception as exc:
        raise VaultDecryptionError("Vault decryption failed.") from exc


def build_byok_aad(user_id: str, provider: str) -> str:
    return f"{user_id}:{provider}"


def build_channel_aad(user_id: str, channel_type: str) -> str:
    return f"{user_id}:alert_channel:{channel_type}"


def mask_secret(secret: str, visible: int = 4) -> str:
    s = (secret or "").strip()
    if len(s) <= visible:
        return "****"
    return f"...{s[-visible:]}"


def generate_api_key(prefix: Optional[str] = None) -> Tuple[str, str, str]:
    pfx = (prefix or settings.api_key_env_prefix or "nxp_live_").strip()
    raw = f"{pfx}{secrets.token_urlsafe(32)}"
    return raw, raw[:16], hash_api_key(raw)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def generate_webhook_secret() -> str:
    return f"whsec_{secrets.token_urlsafe(24)}"


def sign_webhook_payload(secret: str, timestamp: str, body: bytes) -> str:
    msg = f"{timestamp}.".encode("utf-8") + body
    digest = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"sha256={digest}"
