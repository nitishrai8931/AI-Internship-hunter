"""Encrypted outbox envelopes and explicit local-only delivery."""
import base64
import hashlib
import json
import os
import secrets
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class DeliverySettings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, frozen=True)
    verification_outbox_password: SecretStr = Field(min_length=32)


@lru_cache
def cipher():
    secret = DeliverySettings().verification_outbox_password.get_secret_value()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def envelope(email):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).digest()
    payload = cipher().encrypt(json.dumps({"email": email, "token": token}).encode())
    return digest, payload


class LocalTransport:
    """Encrypted local capture. Never sends mail or logs message content."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def send(self, message_id, payload):
        # Persist the original encrypted envelope, not a plaintext message.
        path = self.directory / (str(message_id) + ".enc")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return  # Idempotent local delivery.
        with os.fdopen(fd, "wb") as output:
            output.write(payload)


def deliver_one(connection, transport):
    """Lease in a short transaction, deliver outside it, then acknowledge."""
    from sqlalchemy import text

    with connection.begin() as conn:
        row = conn.execute(text("SELECT * FROM app.claim_email()")).first()
    if row is None:
        return False
    sent = False
    try:
        decoded = json.loads(cipher().decrypt(row.encrypted))
        # A real provider must use message_id as its idempotency key.
        transport.send(row.message_id, row.encrypted, decoded)
        sent = True
    except Exception:  # noqa: BLE001 - isolate untrusted transport failures
        # Provider exceptions may contain recipient addresses or token material.
        sent = False
    with connection.begin() as conn:
        conn.execute(text("SELECT app.finish_email(:id,:lease,:sent)"),
                     {"id": row.message_id, "lease": row.lease, "sent": sent})
    return True


class LocalCapture:
    def __init__(self, directory):
        self.local = LocalTransport(directory)

    def send(self, message_id, encrypted, decoded):
        self.local.send(message_id, encrypted)
