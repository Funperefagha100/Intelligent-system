"""Encryption of stored original files and password hashing.

PROTOTYPE NOTE: the key is read from the INVESTIGATOR_KEY environment variable, or created
in storage/.secret.key (git-ignored). A real deployment would keep keys in a managed vault.
The database itself is not encrypted; only the preserved original files are.
"""
import os

import bcrypt
from cryptography.fernet import Fernet

from . import config


def get_key() -> bytes:
    env = os.environ.get("INVESTIGATOR_KEY")
    if env:
        return env.encode()
    if not config.KEY_PATH.exists():
        config.KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
        config.KEY_PATH.write_bytes(Fernet.generate_key())
        os.chmod(config.KEY_PATH, 0o600)
    return config.KEY_PATH.read_bytes()


def encrypt_bytes(data: bytes) -> bytes:
    return Fernet(get_key()).encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return Fernet(get_key()).decrypt(token)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False
